import os, json, shutil, subprocess, sys, re, uuid
import urllib.request
from pathlib import Path
from typing import List, Tuple, Optional
from utils import (
    load_prompt, load_yaml, extract_result_block,
    load_example_code, run_python_code, yaml_dump,
    markdown_2_html, load_image,
    save_image_to_s3, extract_markdown_images,
    remove_image
)

from strands import Agent
from strands.handlers.callback_handler import PrintingCallbackHandler

model_id = "global.anthropic.claude-opus-4-6-v1"


def env_flag(name: str) -> bool:
    """True if the environment variable is set to 1, true, yes or on (any case)."""
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


RUNS_DIR: Path = Path(__file__).resolve().parent / "runs"
# Optional S3 bucket for report plots, uploaded as plots/<file>.png. When unset,
# plots are not uploaded and are served by the FastAPI backend from runs/.
PLOTS_BUCKET = os.environ.get("PLOTS_BUCKET") or None
# Base URL for plot links in the report; "{run_id}" is filled in per run. The
# default serves plots from the FastAPI backend. To serve them from a CloudFront
# distribution in front of PLOTS_BUCKET, set e.g.
# PLOTS_BASE_URL=https://<distribution>.cloudfront.net/plots/
PLOTS_BASE_URL_TEMPLATE = os.environ.get("PLOTS_BASE_URL", "http://localhost:8000/runs/{run_id}/plots/")
# kiro-cli now writes, runs, fixes and critiques the simulation in one session,
# so it needs far longer than a single code-writing call.
KIRO_TIMEOUT_SECS = int(os.environ.get("KIRO_TIMEOUT_SECS", "1800"))
MAX_FIX_ATTEMPTS = 10
MAX_CODE_CRITIQUE_ITERATIONS = 5
# The independent report check is driven by the engine, so this limit is
# enforced: at most this many kiro-cli calls to fix a report the check flagged.
# If the check still flags the report after that, the run fails, unless
# DELIVER_UNRESOLVED_REPORT is set.
MAX_REPORT_FIX_ROUNDS = 2
# What happens when the check still flags the report after the fix rounds. By
# default the run fails (ReportCheckFailed). With DELIVER_UNRESOLVED_REPORT=1 the
# report is delivered anyway: the final event says the check still flags issues
# and carries the critique, which is also kept as an artifact. The check is an
# LLM and can be wrong, so this trades a possible false alarm for a possible
# unreliable report.
DELIVER_UNRESOLVED_REPORT = env_flag("DELIVER_UNRESOLVED_REPORT")
# Written into the report task as guidance for kiro-cli's own review passes.
MAX_REPORT_SELF_REVIEW_ROUNDS = 3
APPENDICES_HEADING = "## Appendices"
# The line the simulation prints for each reported species (see the simulation
# task): "Settling check: <species> settled=<yes|no> change_over_last_10pct=<n>".
SETTLING_LINE = re.compile(
    r"^[ \t]*Settling check:[ \t]*(\S+)[ \t]+settled=(yes|no)\b"
    r"(?:[ \t]+change_over_last_10pct=(\S+))?", re.MULTILINE)

curated_models = load_yaml(Path.cwd() / "curated-models.yaml")
print(f"curated_models: {curated_models.keys()}")
analysis_types = load_yaml(Path.cwd() / "analysis-types.yaml")
print(f"analysis_types: {analysis_types.keys()}")


class ReportCheckFailed(RuntimeError):
    """The independent check still flagged the report after the allowed fix
    rounds, so the run failed. The last draft and the critique are saved in the
    run folder, and `report_path` and `critique` hold them."""

    def __init__(self, critique: str, fix_rounds: int, report_path: Path):
        self.critique = critique
        self.fix_rounds = fix_rounds
        self.report_path = report_path
        super().__init__(
            f"The independent check still flags issues with the report after "
            f"{fix_rounds} fix round{'s' if fix_rounds != 1 else ''}, so the run "
            f"failed. The last draft is saved at {report_path}. The last "
            f"critique was:\n\n{critique}")


def extract_plot_files(stdout: str) -> List[Path]:
    """ Return a list of local file paths. """
    pattern = r"Plot generated: (.+?)$"
    return [
        Path(match.group(1))
        for match in re.finditer(pattern, stdout, re.MULTILINE)
        if match
    ]


def make_images_self_contained(markdown_text: str, run_id: str) -> str:
    plots_base = PLOTS_BASE_URL_TEMPLATE.format(run_id=run_id)
    print(f"make_images_self_contained cwd: {Path.cwd()} run_id: {run_id}")
    pattern = r'!\[([^\]]*)\]\((.+)\.png\)'
    matches = list(re.finditer(pattern, markdown_text, re.IGNORECASE))
    print(f"Found {len(matches)} internal images")
    for m in sorted(matches, key=lambda m: m.span()[0], reverse=True):
        start, finish = m.span()
        alt_text, URL = m.groups()
        print(f"alt_text: {alt_text} URL: {URL}")
        try:
            rel_path = f"plots/{URL}.png" if not URL.startswith("plots/") else f"{URL}.png"
            cloudfront_key = rel_path.split("/")[-1]
            print(f"rel path: {rel_path} cloudfront_key {cloudfront_key}")
            new_link = f"![{alt_text}]({plots_base}{cloudfront_key})"
            markdown_text = (markdown_text[:start] +
                             new_link +
                             markdown_text[finish:])
        except Exception as ex:
            print(f"Caught: {ex}")
    return markdown_text

markdown_text = """
Some text here
![Sensitivity Bar Chart](plots/4dfa74d9-88e2-4fa9-9dcb-e8ef4e584cd6.png)
More text
![Another Chart](plots/45d5dbb2-6669-424a-a530-6ab419b9ec08.png)
Even more content
"""
run_id = "6de943b6-b8aa-4f1f-8dd8-42b2ecbc7d15"
print(make_images_self_contained(markdown_text, run_id))

class ReportGenerator:
    """
    Keeps context required to, for e.g., persist artifacts easily
    """

    def __init__(self, question: str, run_id: Optional[str] = None):
        """`run_id` lets a caller (the backend) use its own ID for this run, so
        the ID it reports matches the run folder and plot URLs. It must be a
        UUID, since it becomes a directory name; a new one is made if omitted."""
        self._question = question
        self._run_id = str(uuid.UUID(run_id)) if run_id else str(uuid.uuid4())
        self._run_dir: Path = RUNS_DIR / self._run_id
        self._run_dir.mkdir(parents=True, exist_ok=True)
        print(f"run dir: {str(self._run_dir)}")
        (self._run_dir / "plots").mkdir(parents=True, exist_ok=True)
        self._next_artifact_num: int = 0
        self._plots_base_url = PLOTS_BASE_URL_TEMPLATE.format(run_id=self._run_id)
        # Set by _generate_final_summary: the last independent critique, only if
        # the report is being delivered despite it (DELIVER_UNRESOLVED_REPORT).
        self._unresolved_critique: Optional[str] = None
        # Set by _generate_final_summary: the species the final run's own
        # Settling check lines mark settled=no, as (species, change) pairs.
        self._unsettled_species: List[Tuple[str, str]] = []

    def _persist_artifact(self, key: str, value: str,
                          suffix: str = ".txt") -> Path:
        path = self._run_dir / f"{self._next_artifact_num}_{key}{suffix}"
        path.write_text(value)
        self._next_artifact_num += 1
        return path

    def _create_sandbox(self, task_md: str, code: str = None) -> Path:
        """Create a numbered sandbox directory with TASK.md and optional code file.

        Returns the sandbox directory path.
        """
        sandbox_dir = self._run_dir / f"{self._next_artifact_num}-sandbox"
        sandbox_dir.mkdir(parents=True, exist_ok=True)
        self._next_artifact_num += 1

        # Write the task file
        (sandbox_dir / "TASK.md").write_text(task_md)

        # Write existing code if provided
        if code:
            (sandbox_dir / "simulation.py").write_text(code)

        return sandbox_dir

    def _plots_env(self) -> dict:
        """Environment the simulation reads to know where to save plots."""
        return {"PLOTS_DIR": str(self._run_dir / "plots")}

    def _run_kiro(self, sandbox_dir: Path,
                  allowed_files: str) -> Tuple[str, str, Optional[int]]:
        """Run one headless kiro-cli session in `sandbox_dir`.

        kiro-cli reads TASK.md there and follows it. `allowed_files` names the
        files it is told it may create or modify (an instruction, not a
        permission: the session runs with all tools trusted). Persists
        kiro-cli's stdout/stderr as artifacts. A timeout is not an error here:
        the caller decides whether what kiro-cli left behind is usable.

        Returns (stdout, stderr, exit code or None if it timed out).
        """
        prompt = (
            f"You are working in {sandbox_dir}. "
            f"Read TASK.md and follow its workflow to the end. "
            f"Only create or modify {allowed_files}."
        )

        try:
            # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
            result = subprocess.run(  # nosemgrep: dangerous-subprocess-use-audit
                ["kiro-cli", "chat", "--no-interactive", "--trust-all-tools", prompt],
                capture_output=True,
                text=True,
                cwd=str(sandbox_dir),
                timeout=KIRO_TIMEOUT_SECS,
                shell=False,
            )
            stdout, stderr, returncode = result.stdout, result.stderr, result.returncode
        except subprocess.TimeoutExpired as ex:
            stdout = ex.stdout.decode() if isinstance(ex.stdout, bytes) else (ex.stdout or "")
            stderr = ex.stderr.decode() if isinstance(ex.stderr, bytes) else (ex.stderr or "")
            stderr += f"\n[kiro-cli timed out after {KIRO_TIMEOUT_SECS}s]"
            returncode = None

        # Persist kiro-cli stdout and stderr as numbered artifacts
        self._persist_artifact("kiro-cli-stdout", stdout or "(empty)")
        self._persist_artifact("kiro-cli-stderr", stderr or "(empty)")

        # Also print for the event adapter to capture
        if stdout:
            print(f"kiro-cli stdout:\n{stdout}")
        if stderr:
            print(f"kiro-cli stderr:\n{stderr}")
        return stdout, stderr, returncode

    def _run_kiro_sandbox(self, sandbox_dir: Path) -> Tuple[str, str]:
        """Run the kiro-cli session that writes the simulation.

        kiro-cli is instructed to write, run, fix and critique simulation.py
        and to write its final critique to NOTES.md. If the session times out,
        the latest simulation.py is still used: the engine's own run of it
        decides whether it is usable.

        Returns (code, notes).
        """
        stdout, stderr, returncode = self._run_kiro(
            sandbox_dir, "simulation.py and NOTES.md")
        sim_path = sandbox_dir / "simulation.py"
        if not sim_path.exists():
            raise RuntimeError(
                f"kiro-cli (exit code {returncode}) did not produce simulation.py "
                f"in {sandbox_dir}. stdout: {stdout[-500:]}, stderr: {stderr[-500:]}"
            )
        notes_path = sandbox_dir / "NOTES.md"
        notes = notes_path.read_text() if notes_path.exists() else "(kiro-cli wrote no NOTES.md)"
        return sim_path.read_text(), notes

    def _choose_model(self, description: str) -> str:
        """
        The result is the biomodels ID
        """
        agent = Agent(
            system_prompt="You are an expert in biochemistry and biological pathways",
            callback_handler=None,
            model=model_id
        )
        prompt = load_prompt("choose_model",
                             description=description,
                             curated_models=json.dumps(curated_models))
        self._persist_artifact("choose-model-prompt", prompt)
        response = agent(prompt, model=model_id)
        response = str(response)
        self._persist_artifact("choose-model-resp", response)
        return extract_result_block(response)

    def _choose_analysis_type(self, ) -> str:
        print(f"analysis_types: {analysis_types.keys()}")
        agent = Agent(
            system_prompt="You are an expert in biochemistry, COPASI, and biological pathways",
            callback_handler=None,
            model=model_id
        )
        prompt = load_prompt("choose_analysis_type",
            question=self._question,
            analysis_types=json.dumps(analysis_types)
        )
        self._persist_artifact("choose-analysis-type-prompt", prompt)
        response = agent(prompt, model=model_id)
        response = str(response)
        self._persist_artifact("choose-analysis-type-resp", response)
        return extract_result_block(str(response))

    def _write_copasi_code(self, biomodels_id: str,
                           analysis_type: str) -> Tuple[str, str]:
        """One kiro-cli session writes, runs, fixes, critiques and refines the
        simulation. Returns (final_code, kiro_cli_notes)."""
        template_path = Path(__file__).resolve().parent / "task-templates" / "write-copasi-code.md"
        sandbox_dir = self._run_dir / f"{self._next_artifact_num}-sandbox"
        # kiro-cli's trial runs write plots here, so they never mix with the
        # plots from the engine's own final run in {run_dir}/plots.
        scratch_plots_dir = sandbox_dir / "plots"
        task_md = template_path.read_text().format(
            question=self._question,
            biomodels_id=biomodels_id,
            analysis_type=analysis_type,
            analysis_type_desc=analysis_types[analysis_type],
            example_code=load_example_code(analysis_type),
            scratch_plots_dir=scratch_plots_dir,
            python=sys.executable,
            max_fix_attempts=MAX_FIX_ATTEMPTS,
            max_critique_iterations=MAX_CODE_CRITIQUE_ITERATIONS,
        )
        sandbox_dir = self._create_sandbox(task_md)
        scratch_plots_dir.mkdir(parents=True, exist_ok=True)
        self._persist_artifact("write_copasi_code-task", task_md, suffix=".md")
        code, notes = self._run_kiro_sandbox(sandbox_dir)
        self._persist_artifact("write_copasi_code-result", code)
        self._persist_artifact("write_copasi_code-notes", notes, suffix=".md")
        return code, notes

    def _run_python_code(self, code: str) -> Tuple[str, str, str]:
        stdout, stderr, error_mesg, duration = run_python_code(
            code, extra_env=self._plots_env())
        self._persist_artifact("run-python-code", yaml_dump({
            "stdout": stdout,
            "stderr": stderr,
            "duration": duration,
            "error_mesg": error_mesg,
            "code": code}), suffix=".yaml")
        print(f"Python execution took {duration:.2f} secs")
        return stdout, stderr, error_mesg

    def _check_image_link(self, url: str) -> bool:
        """True if an inline image link in the report resolves to an image.

        Links under this run's plot base URL are checked against the plot
        files on disk (which also covers PLOTS_BUCKET uploads, keyed by the
        same file name); any other link is fetched over HTTP.
        """
        if url.startswith(self._plots_base_url):
            name = url[len(self._plots_base_url):]
            return "/" not in name and (self._run_dir / "plots" / name).is_file()
        try:
            with urllib.request.urlopen(url, timeout=10) as resp:  # nosec: report links only
                return resp.status == 200 and \
                    resp.headers.get_content_type().startswith("image/")
        except Exception:
            return False

    def _generate_summary_critique(
            self, code: str,
            stdout: str,
            analysis_type: str,
            report_md: str) -> str:
        """
        We ask an LMM to generate a critique of the markdown report that was
        just generated. The critic gets the plots as images, plus the result
        of the engine's own check of every inline image link in the report
        (the critic has no tools, so it cannot check links itself).
        """
        system_prompt = "You are an expert in Python, biochemistry, COPASI, "\
                        "and biological pathways"

        agent = Agent(
            system_prompt=system_prompt,
            callback_handler=PrintingCallbackHandler(),
            tools=[],
            model=model_id
        )

        md_images = extract_markdown_images(report_md)
        if md_images:
            link_check = "\n".join(
                f"- `{url}` (alt text '{alt_text}'): "
                + ("loads as an image" if self._check_image_link(url)
                   else "BROKEN: does not load as an image")
                for alt_text, url in md_images)
        else:
            link_check = "(The report contains no inline image links.)"

        prompt1 = load_prompt("generate_summary_critique_opening",
             question=self._question.strip(),
             analysis=analysis_types[analysis_type].strip(),
             code=code.strip(), stdout=stdout.strip(),
             link_check=link_check,
             report_md=report_md.strip())

        content: List[dict] = [{"text": prompt1}]
        plot_files: List[Path] = [p for p in extract_plot_files(stdout) if p.is_file()]
        print(f"plot files: {plot_files}")
        if plot_files:
            content.append({"text": f"The simulation generated {len(plot_files):,} "
                                    f"plot(s), shown below in order:"})
            for path in plot_files:
                content.append({"text": f"Plot file: {path.name}"})
                content.append({"image": {"format": "png",
                                          "source": {"bytes": load_image(path)}}})
        content.append({"text": load_prompt("generate_summary_critique_closing")})
        self._persist_artifact("gen_sum_critique-message",
                               yaml_dump(remove_image(content)),
                               suffix=".yaml")
        text_output = str(agent(content))
        self._persist_artifact("gen_sum_critique-resp", text_output)
        return text_output

    def _evaluate_summary_critique(self, report_md: str, critique: str) -> bool:
        """
        Given a critique from a previous inference, return True if
        the critique is suggesting changes.
        """
        agent = Agent(
            system_prompt="You are an expert in Python, biochemistry, COPASI,"\
                          " and biological pathways",
            callback_handler=None,
            model=model_id
        )
        prompt = load_prompt("evaluate_summary_critique", critique=critique)
        self._persist_artifact("eval_sum_critique-prompt", prompt)
        response = agent(prompt, model=model_id)
        response = str(response)
        self._persist_artifact("eval_sum_critique-resp", response)
        result = extract_result_block(response)
        rv = "true" in result.lower()
        print(f"Summary critique means more work is {'' if rv else 'NOT '}required")
        return rv

    def _create_report_sandbox(self, task_md: str, code: str, stdout: str,
                               stderr: str, plot_files: List[Path],
                               report_body: Optional[str] = None) -> Path:
        """A sandbox holding the evidence a report session works from:
        simulation.py, stdout.txt, stderr.txt (if any) and a copy of each plot,
        plus report.md when a report is being fixed."""
        sandbox_dir = self._create_sandbox(task_md, code=code)
        (sandbox_dir / "stdout.txt").write_text(stdout or "")
        if stderr is not None and stderr.strip():
            (sandbox_dir / "stderr.txt").write_text(stderr)
        plots_dir = sandbox_dir / "plots"
        plots_dir.mkdir(exist_ok=True)
        for path in plot_files:
            if path.is_file():
                shutil.copy2(path, plots_dir / path.name)
        if report_body is not None:
            (sandbox_dir / "report.md").write_text(report_body)
        return sandbox_dir

    def _plots_table(self, plot_files: List[Path]) -> str:
        """For the report tasks: each plot file and the URL its figure must use."""
        lines = [f"- `plots/{p.name}`: `{self._plots_base_url}{p.name}`"
                 for p in plot_files if p.is_file()]
        return "\n".join(lines) if lines else "- (the simulation generated no plots)"

    def _report_task_fields(self, biomodel_id: str, analysis_type: str,
                            plot_files: List[Path]) -> dict:
        return dict(
            question=self._question,
            biomodels_id=biomodel_id,
            model_desc=curated_models[biomodel_id],
            analysis_type=analysis_type,
            analysis_type_desc=analysis_types[analysis_type],
            plots_table=self._plots_table(plot_files),
        )

    def _read_report_body(self, sandbox_dir: Path, stdout: str, stderr: str,
                          returncode: Optional[int]) -> str:
        report_path = sandbox_dir / "report.md"
        body = report_path.read_text().strip() if report_path.exists() else ""
        if not body:
            raise RuntimeError(
                f"kiro-cli (exit code {returncode}) did not produce report.md "
                f"in {sandbox_dir}. stdout: {stdout[-500:]}, stderr: {stderr[-500:]}")
        return body

    def _write_report(self, biomodel_id: str, analysis_type: str, code: str,
                      stdout: str, stderr: str, plot_files: List[Path]) -> str:
        """One kiro-cli session writes the report body and reviews it against
        the evidence. The body has no Appendices: the engine adds those.
        If the session times out, the latest report.md is still used."""
        template = Path(__file__).resolve().parent / "task-templates" / "write-report.md"
        task_md = template.read_text().format(
            max_self_review_rounds=MAX_REPORT_SELF_REVIEW_ROUNDS,
            **self._report_task_fields(biomodel_id, analysis_type, plot_files))
        sandbox_dir = self._create_report_sandbox(
            task_md, code, stdout, stderr, plot_files)
        self._persist_artifact("write_report-task", task_md, suffix=".md")
        k_stdout, k_stderr, returncode = self._run_kiro(sandbox_dir, "report.md")
        body = self._read_report_body(sandbox_dir, k_stdout, k_stderr, returncode)
        self._persist_artifact("write_report-result", body, suffix=".md")
        return body

    def _fix_report(self, biomodel_id: str, analysis_type: str, code: str,
                    stdout: str, stderr: str, plot_files: List[Path],
                    report_body: str, critique: str) -> str:
        """A second kiro-cli call fixes the points of the independent critique
        that hold up against the evidence. It edits the report in place, so
        nothing the critique did not question is rewritten."""
        template = Path(__file__).resolve().parent / "task-templates" / "fix-report.md"
        task_md = template.read_text().format(
            critique=critique,
            **self._report_task_fields(biomodel_id, analysis_type, plot_files))
        sandbox_dir = self._create_report_sandbox(
            task_md, code, stdout, stderr, plot_files, report_body=report_body)
        self._persist_artifact("fix_report-task", task_md, suffix=".md")
        k_stdout, k_stderr, returncode = self._run_kiro(
            sandbox_dir, "report.md and RESPONSE.md")
        body = self._read_report_body(sandbox_dir, k_stdout, k_stderr, returncode)
        self._persist_artifact("fix_report-result", body, suffix=".md")
        response_path = sandbox_dir / "RESPONSE.md"
        if response_path.exists():
            self._persist_artifact("fix_report-response", response_path.read_text(),
                                   suffix=".md")
        return body

    def _upload_plots(self, plot_files: List[Path]) -> None:
        """Upload the plots to PLOTS_BUCKET, if one is configured."""
        if not PLOTS_BUCKET:
            return
        for path in plot_files:
            try:
                save_image_to_s3(load_image(path), PLOTS_BUCKET, "plots/" + path.name)
            except Exception as ex:
                print(f"WARNING: S3 upload to {PLOTS_BUCKET} failed; plot links "
                      f"under {self._plots_base_url} may not resolve: {ex}")

    def _assemble_report(self, body: str, appendices: str) -> str:
        """The report body, normalised, followed by the engine-built Appendices."""
        return self._attach_appendices(self._post_fix_result_md(body), appendices)

    def _warnings_banner(self, fix_rounds: int) -> str:
        """A visible warning for the top of a delivered report, or "" if there is
        nothing to warn about. It covers a report delivered although the
        independent check still flags it, and species that had not settled."""
        items = []
        if self._unresolved_critique:
            rounds = f"{fix_rounds} fix round{'s' if fix_rounds != 1 else ''}"
            items.append(
                f"The independent check still flags issues with this report after "
                f"{rounds}. Its last critique is in the Appendices below. Read the "
                f"report against the evidence before relying on it.")
        if self._unsettled_species:
            listing = ", ".join(f"{s} ({c})" for s, c in self._unsettled_species)
            count = len(self._unsettled_species)
            items.append(
                f"{count} species had not settled at the end of the final run: "
                f"{listing}. Their final values are not steady-state values.")
        if not items:
            return ""
        lines = ["> **Warning: this report did not pass every check.**", ">"]
        lines += [f"> - {item}" for item in items]
        return "\n".join(lines) + "\n"

    @staticmethod
    def _insert_warnings(report_md: str, banner: str) -> str:
        """Put `banner` at the top of the report, after the charset line that the
        markdown converter reads as metadata, so the HTML shows it first."""
        prefix = "charset: UTF-8\n\n"
        if report_md.startswith(prefix):
            return prefix + banner + "\n" + report_md[len(prefix):]
        return banner + "\n" + report_md

    def _persist_report(self, report_md: str) -> Tuple[Path, Tuple[Path, object]]:
        """Save the report as .md and .html. Returns (md_path, (html_path, html))."""
        md_path = self._persist_artifact("report", str(report_md), suffix=".md")
        report_html = markdown_2_html(report_md)
        html_path = self._persist_artifact("report", str(report_html.data),
                                           suffix=".html")
        self._most_recent_reports = (md_path, html_path)
        return md_path, (html_path, report_html)

    def _generate_final_summary(
            self, biomodel_id: str, analysis_type: str,
            code: str, stdout: str, stderr: str,
            plot_files: List[Path],
            max_fix_rounds: Optional[int] = None
            ) -> Tuple[Tuple[Path, str], Tuple[Path, str]]:
        """Write the report, then have it independently checked.

        One kiro-cli session writes and reviews the report body. The engine adds
        the Appendices. Then Opus critiques the whole report. If that critique
        calls for changes, a second kiro-cli call fixes them and the check runs
        again, at most `max_fix_rounds` times (MAX_REPORT_FIX_ROUNDS by default).
        If the check still flags issues after that, the run fails: the last
        critique is saved as an artifact and ReportCheckFailed is raised. The last
        draft is already saved as the latest report artifact. With
        DELIVER_UNRESOLVED_REPORT set, the report is returned instead and the
        critique is kept in self._unresolved_critique. Separately, any
        species that the final run's own Settling check lines mark settled=no are
        kept in self._unsettled_species and reported with a warning and an
        artifact. That does not fail the run.

        A report that goes out with either kind of open warning gets a visible
        warning at the top, and a critique it did not resolve goes first in the
        Appendices. These are added after the checks, so the critic and kiro-cli
        never see them, and the final version is saved as the latest report
        artifact.
        """
        if max_fix_rounds is None:
            max_fix_rounds = MAX_REPORT_FIX_ROUNDS
        self._unresolved_critique = None
        self._unsettled_species = self._find_unsettled(stdout)
        if self._unsettled_species:
            listing = ", ".join(f"{s} ({c})" for s, c in self._unsettled_species)
            print(f"WARNING: species not settled at the end of the final run: {listing}")
            self._persist_artifact(
                "unsettled-species",
                "\n".join(f"{s} change_over_last_10pct={c}"
                          for s, c in self._unsettled_species))
        self._upload_plots(plot_files)
        appendices = self._build_appendices(code, stdout, stderr, plot_files)
        body = self._write_report(biomodel_id, analysis_type, code, stdout,
                                  stderr, plot_files)
        report_md = self._assemble_report(body, appendices)
        md_path, (html_path, report_html) = self._persist_report(report_md)
        for fix_round in range(max_fix_rounds + 1):
            critique = self._generate_summary_critique(
                code, stdout, analysis_type, report_md)
            if not critique or not self._evaluate_summary_critique(report_md, critique):
                print("Finished: the independent check found no issues")
                break
            if fix_round == max_fix_rounds:
                self._persist_artifact("unresolved-report-critique", critique,
                                       suffix=".md")
                if not DELIVER_UNRESOLVED_REPORT:
                    print(f"Reached max report fix rounds ({max_fix_rounds}); the "
                          f"independent check still flags issues, so the run fails")
                    raise ReportCheckFailed(critique, max_fix_rounds, md_path)
                print(f"WARNING: reached max report fix rounds ({max_fix_rounds}) and "
                      f"the independent check still flags issues. Delivering the "
                      f"report anyway because DELIVER_UNRESOLVED_REPORT is set")
                self._unresolved_critique = critique
                break
            body = self._fix_report(biomodel_id, analysis_type, code, stdout,
                                    stderr, plot_files, body, critique)
            report_md = self._assemble_report(body, appendices)
            md_path, (html_path, report_html) = self._persist_report(report_md)
        # The checks above ran on the report as written. A report that goes out
        # with open warnings gets them at the top, and a critique it did not
        # resolve in the Appendices. That final version is saved as the latest
        # report artifact, so it is what the run folder and the frontend hold.
        banner = self._warnings_banner(max_fix_rounds)
        if banner:
            if self._unresolved_critique:
                appendices = self._build_appendices(
                    code, stdout, stderr, plot_files,
                    unresolved_critique=self._unresolved_critique)
            report_md = self._insert_warnings(
                self._assemble_report(body, appendices), banner)
            md_path, (html_path, report_html) = self._persist_report(report_md)
        return (md_path, report_md), (html_path, report_html)

    @staticmethod
    def _fence_for(text: str) -> str:
        """A backtick fence longer than any run of backticks inside `text`, so
        code or output that itself contains ``` cannot close its block early."""
        longest = max((len(run) for run in re.findall(r"`+", text or "")), default=0)
        return "`" * max(3, longest + 1)

    def _build_appendices(self, code: str, stdout: str, stderr: str,
                          plot_files: List[Path],
                          unresolved_critique: Optional[str] = None) -> str:
        """The report's Appendices: source code, stdout, stderr and plots, and,
        first, the critique the report did not resolve if it is delivered anyway.

        Built by the engine, never by an LLM, so the critique loop cannot
        drop or alter them.
        """
        appendices = APPENDICES_HEADING + "\n"
        if unresolved_critique:
            appendices += load_prompt("summarize_result_unresolved_critique",
                                      critique=unresolved_critique,
                                      fence=self._fence_for(unresolved_critique))
        appendices += load_prompt("summarize_result_source_code", code=code,
                                  fence=self._fence_for(code))
        appendices += load_prompt("summarize_result_stdout", stdout=stdout,
                                  fence=self._fence_for(stdout))
        if stderr is not None and stderr.strip() != "":
            appendices += load_prompt("summarize_result_stderr", stderr=stderr,
                                      fence=self._fence_for(stderr))
        for i, path in enumerate(plot_files):
            appendices += load_prompt("summarize_result_one_plot", i=i,
                                      src=f"{self._plots_base_url}{path.name}")
        return appendices

    @staticmethod
    def _find_unsettled(stdout: str) -> List[Tuple[str, str]]:
        """The species the simulation's own `Settling check` lines mark
        settled=no, as (species, change over the last 10% of the run). A species
        printed more than once (wild type and perturbed runs) is listed once,
        with its largest change. The lines come from the engine's own run of
        the final code, so kiro-cli's account of the run is not what is read."""
        worst: dict = {}
        for m in SETTLING_LINE.finditer(stdout or ""):
            species, settled, change = m.group(1), m.group(2), m.group(3) or "?"
            if settled != "no":
                continue

            def size(c):
                try:
                    return float(c)
                except ValueError:
                    return float("inf")
            if species not in worst or size(change) > size(worst[species]):
                worst[species] = change
        return list(worst.items())

    @staticmethod
    def _attach_appendices(report_md: str, appendices: str) -> str:
        """Replace whatever follows the Appendices heading with `appendices`."""
        body = re.split(rf"^{re.escape(APPENDICES_HEADING)}\s*$", report_md,
                        maxsplit=1, flags=re.MULTILINE)[0]
        return body.rstrip() + "\n\n" + appendices

    def _post_fix_result_md(self, report_md: str) -> str:
        """
        Go thru the report markdown and fix any issues.
        """
        if "charset: UTF-8" not in report_md:
            report_md = f"charset: UTF-8\n\n{report_md}"
        report_md = make_images_self_contained(report_md, self._run_id)
        return report_md

    def generate(self):
        biomodel_id = self._choose_model(self._question)
        print(f"Chose model: {biomodel_id}")
        if biomodel_id is None or biomodel_id.lower().strip() == "none":
            return "I don't have an applicable model; sorry", None
        analysis_type = self._choose_analysis_type()
        print(f"Analysis type: {analysis_type}")
        if analysis_type is None or analysis_type.lower().strip() == "none":
            return "I don't have an applicable analysis type; sorry", None
        code, kiro_notes = self._write_copasi_code(biomodel_id, analysis_type)
        # kiro-cli has already run and refined the code; the engine runs it once
        # more itself so the report rests on a run it observed directly.
        stdout, stderr, error_mesg = self._run_python_code(code)
        self._persist_artifact("final-code", yaml_dump({
            "code": code,
            "stdout": stdout,
            "stderr": stderr,
            "error_mesg": error_mesg,
            "kiro_notes": kiro_notes
        }), suffix=".yaml")
        if error_mesg.strip():
            raise RuntimeError(
                f"Final simulation from kiro-cli failed: {error_mesg}. "
                f"stderr: {(stderr or '')[-1000:]}")
        plot_files: List[Path] = extract_plot_files(stdout)
        print(f"plot files: {plot_files}")
        return self._generate_final_summary(
            biomodel_id, analysis_type,
            code, stdout, stderr, plot_files)

