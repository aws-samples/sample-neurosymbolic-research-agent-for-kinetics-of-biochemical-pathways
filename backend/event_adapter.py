"""Engine event adapter that wraps ReportGenerator with structured event emission.

Provides InstrumentedReportGenerator (subclass of ReportGenerator) and
EngineEventAdapter (async bridge) for streaming pipeline events to the frontend.
"""

import asyncio
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncGenerator, Optional, Tuple

# Add parent directory to sys.path so we can import engine.py
_parent_dir = str(Path(__file__).resolve().parent.parent)
if _parent_dir not in sys.path:
    sys.path.insert(0, _parent_dir)

from backend.models import Event  # noqa: E402
from utils import run_python_code, yaml_dump  # noqa: E402


class InstrumentedReportGenerator:
    """Subclass-like wrapper around ReportGenerator that emits structured events.

    We use a factory approach: the actual ReportGenerator is imported and
    subclassed at instantiation time to avoid import-time side effects from
    engine.py's module-level code.
    """

    def __init__(self, question: str, queue: asyncio.Queue, run_id: str):
        self._queue = queue
        self._run_id = run_id
        self._seq = 0

        # Lazy import to avoid engine.py module-level side effects at import time
        from engine import ReportGenerator  # noqa: E402

        # Build the instrumented subclass dynamically
        adapter = self

        class _Instrumented(ReportGenerator):
            """Inner subclass that intercepts every pipeline method."""

            def _choose_model(self, description: str) -> str:
                adapter._emit_event("stage_start", stage="choose_model",
                                    message="Selecting biological model...")
                result = super()._choose_model(description)
                if result is None or str(result).strip().lower() == "none":
                    # No curated model contains what the question asks about
                    adapter._emit_event("stage_complete", stage="choose_model",
                                        message="No applicable model",
                                        result_summary=self._model_choice_reason[:900])
                else:
                    adapter._emit_event("stage_complete", stage="choose_model",
                                        message="Model selected",
                                        result_summary=str(result)[:200])
                return result

            def _choose_analysis_type(self) -> str:
                adapter._emit_event("stage_start", stage="choose_analysis_type",
                                    message="Selecting analysis type...")
                result = super()._choose_analysis_type()
                adapter._emit_event("stage_complete", stage="choose_analysis_type",
                                    message="Analysis type selected",
                                    result_summary=str(result)[:200] if result else "")
                return result

            def _write_copasi_code(self, biomodels_id: str, analysis_type: str):
                adapter._emit_event("stage_start", stage="write_copasi_code",
                                    message="kiro-cli is writing, running and refining "
                                            "the COPASI simulation...")
                code, notes = super()._write_copasi_code(biomodels_id, analysis_type)
                adapter._emit_event("stage_complete", stage="write_copasi_code",
                                    message="Simulation written and refined by kiro-cli",
                                    result_summary=notes)
                return code, notes

            def _run_python_code(self, code: str) -> Tuple[str, str, str]:
                adapter._emit_event("stage_start", stage="run_code",
                                    message="Executing Python code...")
                stdout, stderr, error_mesg, duration = run_python_code(
                    code, extra_env=self._plots_env())
                # Persist artifact like the parent does
                self._persist_artifact("run-python-code", yaml_dump({
                    "stdout": stdout,
                    "stderr": stderr,
                    "duration": duration,
                    "error_mesg": error_mesg,
                    "code": code}), suffix=".yaml")
                adapter._emit_event("code_execution", stage="run_code",
                                    code=code,
                                    stdout=stdout or "",
                                    stderr=stderr or "",
                                    error_message=error_mesg or "",
                                    duration_secs=duration)
                adapter._emit_event("stage_complete", stage="run_code",
                                    message="Code execution finished",
                                    result_summary=f"duration={duration:.2f}s"
                                    + (f" error={error_mesg[:100]}" if error_mesg and error_mesg.strip() else ""))
                return stdout, stderr, error_mesg

            def _write_report(self, biomodel_id: str, analysis_type: str,
                              code: str, stdout: str, stderr: str, plot_files):
                adapter._emit_event("stage_start", stage="write_report",
                                    message="kiro-cli is writing and reviewing the report...")
                result = super()._write_report(
                    biomodel_id, analysis_type, code, stdout, stderr, plot_files)
                adapter._emit_event("stage_complete", stage="write_report",
                                    message="Report written and reviewed by kiro-cli",
                                    result_summary=str(result)[:200] if result else "")
                return result

            def _generate_summary_critique(self, code: str, stdout: str,
                                           analysis_type: str, report_md: str) -> str:
                adapter._emit_event("stage_start", stage="summary_critique",
                                    message="Independent check: generating report critique...")
                result = super()._generate_summary_critique(
                    code, stdout, analysis_type, report_md)
                adapter._emit_event("stage_complete", stage="summary_critique",
                                    message="Report critique generated",
                                    result_summary=str(result) if result else "")
                return result

            def _evaluate_summary_critique(self, report_md: str, critique: str) -> bool:
                adapter._emit_event("stage_start", stage="evaluate_summary_critique",
                                    message="Evaluating report critique...")
                result = super()._evaluate_summary_critique(report_md, critique)
                adapter._emit_event("stage_complete", stage="evaluate_summary_critique",
                                    message="Report critique evaluated",
                                    result_summary=f"needs_changes={result}")
                return result

            def _fix_report(self, biomodel_id: str, analysis_type: str, code: str,
                            stdout: str, stderr: str, plot_files,
                            report_body: str, critique: str) -> str:
                adapter._emit_event("stage_start", stage="fix_report",
                                    message="kiro-cli is fixing the report...")
                result = super()._fix_report(
                    biomodel_id, analysis_type, code, stdout, stderr, plot_files,
                    report_body, critique)
                adapter._emit_event("stage_complete", stage="fix_report",
                                    message="Report fixed by kiro-cli",
                                    result_summary=str(result)[:200] if result else "")
                return result

            def _generate_final_summary(self, biomodel_id: str, analysis_type: str,
                                        code: str, stdout: str, stderr: str,
                                        plot_files):
                adapter._emit_event("stage_start", stage="generate_final_summary",
                                    message="Writing the report and checking it independently...")
                result = super()._generate_final_summary(
                    biomodel_id, analysis_type, code, stdout, stderr, plot_files)
                # Without DELIVER_UNRESOLVED_REPORT an unresolved independent check
                # never gets here: it raises ReportCheckFailed, which the run
                # reports as a run_error event.
                unresolved = self._unresolved_critique
                unsettled = self._unsettled_species
                if unresolved or unsettled:
                    problems, details = [], []
                    if unsettled:
                        names = ", ".join(s for s, _ in unsettled)
                        problems.append(f"{len(unsettled)} species had not settled "
                                        f"in the final run ({names})")
                        details.append(
                            "Not settled at the end of the final run (change over the "
                            "last 10% of the run): "
                            + ", ".join(f"{s} ({c})" for s, c in unsettled))
                    if unresolved:
                        problems.append("the independent check still flags issues")
                        details.append(str(unresolved))
                    adapter._emit_event(
                        "stage_complete", stage="generate_final_summary",
                        message="Final report ready, but " + " and ".join(problems),
                        result_summary="\n\n".join(details))
                else:
                    adapter._emit_event("stage_complete", stage="generate_final_summary",
                                        message="Final report ready")
                return result

        # Share the adapter's run ID so SSE events, the run folder and the
        # report's plot URLs all use the same ID.
        self._generator = _Instrumented(question, run_id=run_id)

    def _emit_event(self, event_type: str, **kwargs) -> None:
        """Create an Event and put it on the async queue (thread-safe)."""
        event = Event(
            seq=self._seq,
            timestamp=datetime.now(timezone.utc),
            run_id=self._run_id,
            event_type=event_type,
            **kwargs,
        )
        self._seq += 1
        self._queue.put_nowait(event)

    def generate(self):
        """Delegate to the instrumented generator."""
        return self._generator.generate()


class EngineEventAdapter:
    """Async bridge between the sync ReportGenerator and SSE streaming.

    Creates an InstrumentedReportGenerator, runs generate() in a thread,
    and yields Event objects from an asyncio.Queue.
    """

    def __init__(self, question: str):
        self._run_id = str(uuid.uuid4())
        self._queue: asyncio.Queue = asyncio.Queue()
        self._question = question
        self._generator: Optional[InstrumentedReportGenerator] = None

    @property
    def run_id(self) -> str:
        return self._run_id

    def _run_sync(self) -> None:
        """Run the engine synchronously (called from a background thread)."""
        try:
            self._generator = InstrumentedReportGenerator(
                self._question, self._queue, self._run_id
            )
            result = self._generator.generate()

            if result is None:
                self._generator._emit_event(
                    "run_error",
                    error_type="engine_failure",
                    error_message="Engine returned None",
                )
            elif isinstance(result, tuple) and len(result) == 2 and result[1] is None:
                # Engine returned failure string like ("I don't have...", None)
                self._generator._emit_event(
                    "run_error",
                    error_type="engine_failure",
                    error_message=str(result[0]),
                )
            else:
                # Success: result is ((md_path, report_md), (html_path, report_html))
                (md_path, report_md), (html_path, report_html) = result
                # report_html is an IPython HTML object — use .data for the string
                html_str = report_html.data if hasattr(report_html, 'data') else str(report_html)
                self._generator._emit_event(
                    "run_complete",
                    report_html=html_str,
                    report_markdown=str(report_md),
                )
        except Exception as e:
            # If generator was created, use it to emit; otherwise create event directly
            if self._generator:
                self._generator._emit_event(
                    "run_error",
                    error_type=type(e).__name__,
                    error_message=str(e),
                )
            else:
                event = Event(
                    seq=0,
                    timestamp=datetime.now(timezone.utc),
                    run_id=self._run_id,
                    event_type="run_error",
                    error_type=type(e).__name__,
                    error_message=str(e),
                )
                self._queue.put_nowait(event)
        finally:
            # Sentinel to signal stream end
            self._queue.put_nowait(None)

    async def run(self) -> None:
        """Execute generate() in a background thread."""
        await asyncio.to_thread(self._run_sync)

    async def event_stream(self) -> AsyncGenerator[Event, None]:
        """Yield Event objects from the queue until sentinel (None)."""
        while True:
            event = await self._queue.get()
            if event is None:
                break
            yield event
