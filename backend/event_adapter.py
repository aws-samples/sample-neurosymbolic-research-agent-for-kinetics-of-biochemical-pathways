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
                adapter._emit_event("stage_complete", stage="choose_model",
                                    message="Model selected",
                                    result_summary=str(result)[:200] if result else "")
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
                                    message="Generating COPASI simulation code...")
                result = super()._write_copasi_code(biomodels_id, analysis_type)
                adapter._emit_event("stage_complete", stage="write_copasi_code",
                                    message="Code generated",
                                    result_summary=str(result)[:200] if result else "")
                return result

            def _run_python_code(self, code: str) -> Tuple[str, str, str]:
                adapter._emit_event("stage_start", stage="run_code",
                                    message="Executing Python code...")
                stdout, stderr, error_mesg, duration = run_python_code(code)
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

            def _fix_code(self, code: str, stdout: str, stderr: str,
                          error_mesg: str) -> str:
                adapter._emit_event("stage_start", stage="fix_code",
                                    message="Fixing code...")
                result = super()._fix_code(code, stdout, stderr, error_mesg)
                adapter._emit_event("stage_complete", stage="fix_code",
                                    message="Code fix generated",
                                    result_summary=str(result)[:200] if result else "")
                return result

            def _run_and_maybe_fix_code(self, code: str,
                                        max_fix_attempts: int = 10,
                                        this_fix_attempt: int = 0):
                if this_fix_attempt > 0:
                    adapter._emit_event("code_fix", stage="fix_code",
                                        attempt_number=this_fix_attempt,
                                        max_attempts=max_fix_attempts,
                                        message=f"Fix attempt {this_fix_attempt}/{max_fix_attempts}")
                return super()._run_and_maybe_fix_code(
                    code, max_fix_attempts=max_fix_attempts,
                    this_fix_attempt=this_fix_attempt)

            def _generate_code_critique(self, code: str, biomodel_id: str,
                                        analysis_type: str, stdout: str) -> str:
                adapter._emit_event("stage_start", stage="code_critique",
                                    message="Generating code critique...")
                result = super()._generate_code_critique(
                    code, biomodel_id, analysis_type, stdout)
                adapter._emit_event("stage_complete", stage="code_critique",
                                    message="Code critique generated",
                                    result_summary=str(result) if result else "")
                return result

            def _evaluate_code_critique(self, code: str, critique: str) -> bool:
                adapter._emit_event("stage_start", stage="evaluate_code_critique",
                                    message="Evaluating code critique...")
                result = super()._evaluate_code_critique(code, critique)
                adapter._emit_event("stage_complete", stage="evaluate_code_critique",
                                    message="Code critique evaluated",
                                    result_summary=f"needs_changes={result}")
                return result

            def _implement_code_critique(self, code: str, critique: str) -> str:
                adapter._emit_event("stage_start", stage="implement_code_critique",
                                    message="Implementing code critique...")
                result = super()._implement_code_critique(code, critique)
                adapter._emit_event("stage_complete", stage="implement_code_critique",
                                    message="Code critique implemented",
                                    result_summary=str(result) if result else "")
                return result

            def _generate_final_code(self, code: str, biomodel_id: str,
                                     analysis_type: str):
                adapter._emit_event("stage_start", stage="generate_final_code",
                                    message="Generating final code...")
                result = super()._generate_final_code(
                    code, biomodel_id, analysis_type)
                adapter._emit_event("stage_complete", stage="generate_final_code",
                                    message="Final code generated")
                return result

            def _summarize_result(self, biomodel_id: str, analysis_type: str,
                                  code: str, stdout: str, stderr: str,
                                  plot_files):
                adapter._emit_event("stage_start", stage="summarize_result",
                                    message="Summarizing results...")
                result = super()._summarize_result(
                    biomodel_id, analysis_type, code, stdout, stderr, plot_files)
                adapter._emit_event("stage_complete", stage="summarize_result",
                                    message="Results summarized",
                                    result_summary=str(result)[:200] if result else "")
                return result

            def _generate_summary_critique(self, code: str, stdout: str,
                                           analysis_type: str, report_md: str) -> str:
                adapter._emit_event("stage_start", stage="summary_critique",
                                    message="Generating summary critique...")
                result = super()._generate_summary_critique(
                    code, stdout, analysis_type, report_md)
                adapter._emit_event("stage_complete", stage="summary_critique",
                                    message="Summary critique generated",
                                    result_summary=str(result) if result else "")
                return result

            def _evaluate_summary_critique(self, report_md: str, critique: str) -> bool:
                adapter._emit_event("stage_start", stage="evaluate_summary_critique",
                                    message="Evaluating summary critique...")
                result = super()._evaluate_summary_critique(report_md, critique)
                adapter._emit_event("stage_complete", stage="evaluate_summary_critique",
                                    message="Summary critique evaluated",
                                    result_summary=f"needs_changes={result}")
                return result

            def _implement_summary_critique(self, report_md: str, critique: str) -> str:
                adapter._emit_event("stage_start", stage="implement_summary_critique",
                                    message="Implementing summary critique...")
                result = super()._implement_summary_critique(report_md, critique)
                adapter._emit_event("stage_complete", stage="implement_summary_critique",
                                    message="Summary critique implemented",
                                    result_summary=str(result) if result else "")
                return result

            def _generate_final_summary(self, biomodel_id: str, analysis_type: str,
                                        code: str, stdout: str, stderr: str,
                                        plot_files):
                adapter._emit_event("stage_start", stage="generate_final_summary",
                                    message="Generating final summary...")
                result = super()._generate_final_summary(
                    biomodel_id, analysis_type, code, stdout, stderr, plot_files)
                adapter._emit_event("stage_complete", stage="generate_final_summary",
                                    message="Final summary generated")
                return result

        self._generator = _Instrumented(question)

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
