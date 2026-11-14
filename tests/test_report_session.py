"""Tests for the report stage: one kiro-cli session writes and reviews the
report, the engine adds the Appendices, and an independent critique (Opus)
decides whether a second kiro-cli call must fix it.

kiro-cli is replaced by a fake that writes report.md into the sandbox, and the
Bedrock critique/verdict calls are stubbed, so these tests check the engine's
side of the contract: what each session is given, what is read back, and the
engine-enforced limit on fix rounds.

Run from the repo root:
    uv run --with pytest pytest tests
"""
import asyncio
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import engine  # noqa: E402
from backend.event_adapter import InstrumentedReportGenerator  # noqa: E402

REAL_RUN = subprocess.run
BIOMODEL, ANALYSIS = "MODEL1204280001", "Knock_out_analysis"
CODE = "print('MK_PP: 0')"


@pytest.fixture
def gen(tmp_path, monkeypatch):
    monkeypatch.chdir(REPO)
    monkeypatch.setattr(engine, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(engine, "PLOTS_BUCKET", None)
    g = engine.ReportGenerator("What is the effect of knocking out MK?")
    plot = g._run_dir / "plots" / "abc.png"
    plot.write_bytes(b"\x89PNG fake")
    g.plot = plot
    g.stdout = f"MK_PP: 0\nPlot generated: {plot}\n"
    return g


def fig(g):
    return f"![fig]({g._plots_base_url}abc.png)"


def install_fake_kiro(monkeypatch, g, handler=None, timeout_after_writing=False):
    """Replace kiro-cli. `handler(sandbox, task, call_number)` plays kiro-cli's
    part; the default writes a report on the first call and appends to it on
    each fix call."""
    calls = []

    def default_handler(sandbox, task, n):
        if "Write and Refine a Research Report" in task:
            (sandbox / "report.md").write_text(f"# Report\nBody v1.\n{fig(g)}\n")
        else:
            body = (sandbox / "report.md").read_text()
            (sandbox / "report.md").write_text(body + f"Fixed in call {n}.\n")

    def run(cmd, cwd=None, **kwargs):
        if cmd[0] != "kiro-cli":
            return REAL_RUN(cmd, cwd=cwd, **kwargs)
        sandbox = Path(cwd)
        task = (sandbox / "TASK.md").read_text()
        calls.append(dict(cmd=cmd, sandbox=sandbox, task=task, kwargs=kwargs))
        (handler or default_handler)(sandbox, task, len(calls))
        if timeout_after_writing:
            raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout"), output=b"partial")
        return subprocess.CompletedProcess(cmd, 0, stdout="done", stderr="")
    monkeypatch.setattr(engine.subprocess, "run", run)
    return calls


def stub_check(monkeypatch, g, verdicts):
    """Stub the Bedrock critique and verdict. `verdicts` lists, per check,
    whether the critique calls for changes."""
    seen = {"critiques": [], "reports": []}
    verdict_iter = iter(verdicts)

    def critique(code, stdout, analysis_type, report_md):
        seen["reports"].append(report_md)
        text = f"Critique #{len(seen['reports'])}: the MK claim is wrong."
        seen["critiques"].append(text)
        return text
    monkeypatch.setattr(g, "_generate_summary_critique", critique)
    monkeypatch.setattr(g, "_evaluate_summary_critique",
                        lambda report_md, c: next(verdict_iter))
    return seen


def run_summary(g):
    return g._generate_final_summary(BIOMODEL, ANALYSIS, CODE, g.stdout, "",
                                     [g.plot])


# ---- the report-writing session -------------------------------------------

def test_write_report_gives_kiro_the_evidence_and_the_plot_urls(gen, monkeypatch):
    calls = install_fake_kiro(monkeypatch, gen)
    gen._write_report(BIOMODEL, ANALYSIS, CODE, gen.stdout, "some warning", [gen.plot])

    assert len(calls) == 1
    sandbox, task = calls[0]["sandbox"], calls[0]["task"]
    assert (sandbox / "simulation.py").read_text() == CODE
    assert "MK_PP: 0" in (sandbox / "stdout.txt").read_text()
    assert (sandbox / "stderr.txt").read_text() == "some warning"
    assert "Species (" in (sandbox / "model-contents.txt").read_text()
    assert (sandbox / "plots" / "abc.png").read_bytes() == b"\x89PNG fake"
    # every placeholder was filled, and each plot has the URL its figure must use
    assert "{question}" not in task and "{plots_table}" not in task
    assert f"`plots/abc.png`: `{gen._plots_base_url}abc.png`" in task
    assert "What is the effect of knocking out MK?" in task
    assert calls[0]["cmd"][-1].endswith("Only create or modify report.md.")
    assert calls[0]["kwargs"]["timeout"] == engine.KIRO_TIMEOUT_SECS


def test_no_stderr_file_when_there_is_no_stderr(gen, monkeypatch):
    calls = install_fake_kiro(monkeypatch, gen)
    gen._write_report(BIOMODEL, ANALYSIS, CODE, gen.stdout, "  \n", [gen.plot])
    assert not (calls[0]["sandbox"] / "stderr.txt").exists()


def test_missing_report_raises(gen, monkeypatch):
    install_fake_kiro(monkeypatch, gen, handler=lambda *a: None)
    with pytest.raises(RuntimeError, match="did not produce report.md"):
        gen._write_report(BIOMODEL, ANALYSIS, CODE, gen.stdout, "", [gen.plot])


def test_timeout_keeps_the_latest_report(gen, monkeypatch):
    install_fake_kiro(monkeypatch, gen, timeout_after_writing=True)
    body = gen._write_report(BIOMODEL, ANALYSIS, CODE, gen.stdout, "", [gen.plot])
    assert "Body v1." in body
    assert any("timed out" in p.read_text()
               for p in gen._run_dir.glob("*_kiro-cli-stderr.txt"))


# ---- the fix session -------------------------------------------------------

def test_fix_report_gets_the_report_and_the_critique(gen, monkeypatch):
    def handler(sandbox, task, n):
        (sandbox / "report.md").write_text("# Report\nBody v2.\n")
        (sandbox / "RESPONSE.md").write_text("Point 2 is wrong because ...")
    calls = install_fake_kiro(monkeypatch, gen, handler=handler)

    body = gen._fix_report(BIOMODEL, ANALYSIS, CODE, gen.stdout, "", [gen.plot],
                           "# Report\nBody v1.\n", "Critique with {braces} in it")
    assert body.strip().endswith("Body v2.")
    task = calls[0]["task"]
    assert "Critique with {braces} in it" in task
    assert "Fix a Research Report" in task
    assert calls[0]["cmd"][-1].endswith("Only create or modify report.md and RESPONSE.md.")
    assert any("Point 2 is wrong" in p.read_text()
               for p in gen._run_dir.glob("*_fix_report-response.md"))


# ---- the engine-driven check loop ------------------------------------------

def test_clean_first_check_means_one_kiro_session(gen, monkeypatch):
    calls = install_fake_kiro(monkeypatch, gen)
    seen = stub_check(monkeypatch, gen, [False])

    (_, report_md), _ = run_summary(gen)

    assert len(calls) == 1 and len(seen["critiques"]) == 1
    assert "Body v1." in report_md
    assert report_md.count("## Appendices") == 1
    assert "print('MK_PP: 0')" in report_md          # source code appendix
    assert f"{gen._plots_base_url}abc.png" in report_md


def test_flagged_report_is_fixed_then_rechecked(gen, monkeypatch):
    calls = install_fake_kiro(monkeypatch, gen)
    seen = stub_check(monkeypatch, gen, [True, False])

    (_, report_md), _ = run_summary(gen)

    assert len(calls) == 2                            # write, then one fix
    assert len(seen["critiques"]) == 2                # the fix was re-checked
    assert "Fixed in call 2." in report_md
    assert seen["critiques"][0] in calls[1]["task"]   # the critique reached kiro-cli
    assert "Fixed in call 2." in seen["reports"][1]   # the re-check saw the fixed report
    assert report_md.count("## Appendices") == 1


def test_fix_rounds_are_limited_and_then_the_run_fails(gen, monkeypatch, capsys):
    calls = install_fake_kiro(monkeypatch, gen)
    # The critique always calls for changes
    seen = stub_check(monkeypatch, gen, [True] * 10)

    with pytest.raises(engine.ReportCheckFailed) as failure:
        run_summary(gen)

    limit = engine.MAX_REPORT_FIX_ROUNDS
    assert len(calls) == 1 + limit                    # write + `limit` fixes, no more
    assert len(seen["critiques"]) == limit + 1        # checked after every fix
    # the failure carries what a person needs to judge it
    err = failure.value
    assert err.critique == seen["critiques"][-1]
    assert err.fix_rounds == limit
    assert "so the run failed" in str(err)
    assert seen["critiques"][-1] in str(err)
    # the last draft, with the engine's Appendices, and the critique are on disk
    assert str(err.report_path) in str(err)
    draft = err.report_path.read_text()
    assert f"Fixed in call {limit + 1}." in draft and draft.count("## Appendices") == 1
    assert next(gen._run_dir.glob("*_unresolved-report-critique.md")).read_text() \
        == seen["critiques"][-1]
    assert "the run fails" in capsys.readouterr().out


def test_the_fix_round_limit_is_read_when_the_stage_runs(gen, monkeypatch):
    """Changing MAX_REPORT_FIX_ROUNDS takes effect without editing the method."""
    monkeypatch.setattr(engine, "MAX_REPORT_FIX_ROUNDS", 0)
    calls = install_fake_kiro(monkeypatch, gen)
    stub_check(monkeypatch, gen, [True] * 10)

    with pytest.raises(engine.ReportCheckFailed) as failure:
        run_summary(gen)

    assert len(calls) == 1                            # written once, never fixed
    assert failure.value.fix_rounds == 0
    assert "after 0 fix rounds" in str(failure.value)


def test_a_check_that_passes_after_the_last_allowed_fix_does_not_fail(gen, monkeypatch):
    calls = install_fake_kiro(monkeypatch, gen)
    limit = engine.MAX_REPORT_FIX_ROUNDS
    stub_check(monkeypatch, gen, [True] * limit + [False])

    (_, report_md), _ = run_summary(gen)

    assert len(calls) == 1 + limit
    assert f"Fixed in call {limit + 1}." in report_md


def test_appendices_survive_a_fix_that_rewrites_them(gen, monkeypatch):
    def handler(sandbox, task, n):
        if n == 1:
            (sandbox / "report.md").write_text(f"# Report\nBody v1.\n{fig(gen)}\n")
        else:
            (sandbox / "report.md").write_text(
                "# Report\nBody v2.\n\n## Appendices\nI rewrote the code.\n")
    install_fake_kiro(monkeypatch, gen, handler=handler)
    stub_check(monkeypatch, gen, [True, False])

    (_, report_md), _ = run_summary(gen)

    assert "Body v2." in report_md
    assert report_md.count("## Appendices") == 1
    assert "I rewrote the code." not in report_md
    assert "print('MK_PP: 0')" in report_md


def test_report_figures_are_normalised_to_the_plot_urls(gen, monkeypatch):
    def handler(sandbox, task, n):
        (sandbox / "report.md").write_text("# Report\n![fig](plots/abc.png)\n")
    install_fake_kiro(monkeypatch, gen, handler=handler)
    stub_check(monkeypatch, gen, [False])

    (_, report_md), _ = run_summary(gen)

    body = report_md.split("## Appendices")[0]
    assert f"![fig]({gen._plots_base_url}abc.png)" in body
    assert gen._check_image_link(f"{gen._plots_base_url}abc.png")


# ---- the events the frontend receives --------------------------------------

def test_events_for_a_flagged_then_fixed_report(tmp_path, monkeypatch):
    monkeypatch.chdir(REPO)
    monkeypatch.setattr(engine, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(engine, "PLOTS_BUCKET", None)
    queue: asyncio.Queue = asyncio.Queue()
    adapter = InstrumentedReportGenerator("q", queue, "6ac5fd25-d000-4d55-a3e0-aab3e60e6b93")
    g = adapter._generator
    plot = g._run_dir / "plots" / "abc.png"
    plot.write_bytes(b"\x89PNG fake")
    install_fake_kiro(monkeypatch, g)
    stub_check_cls = iter([True, False])
    monkeypatch.setattr(engine.ReportGenerator, "_generate_summary_critique",
                        lambda self, *a: "needs a fix")
    monkeypatch.setattr(engine.ReportGenerator, "_evaluate_summary_critique",
                        lambda self, *a: next(stub_check_cls))

    g._generate_final_summary(BIOMODEL, ANALYSIS, CODE, f"Plot generated: {plot}\n",
                              "", [plot])

    events = []
    while not queue.empty():          # building an Event validates its stage name
        events.append(queue.get_nowait())
    stages = [(e.event_type, e.stage) for e in events]
    assert stages == [
        ("stage_start", "generate_final_summary"),
        ("stage_start", "write_report"), ("stage_complete", "write_report"),
        ("stage_start", "summary_critique"), ("stage_complete", "summary_critique"),
        ("stage_start", "evaluate_summary_critique"),
        ("stage_complete", "evaluate_summary_critique"),
        ("stage_start", "fix_report"), ("stage_complete", "fix_report"),
        ("stage_start", "summary_critique"), ("stage_complete", "summary_critique"),
        ("stage_start", "evaluate_summary_critique"),
        ("stage_complete", "evaluate_summary_critique"),
        ("stage_complete", "generate_final_summary"),
    ]
    assert events[-1].message == "Final report ready"


def test_an_unresolved_check_fails_the_run_with_a_run_error_event(tmp_path, monkeypatch):
    """Through the real EngineEventAdapter: no run_complete, one run_error that
    carries the critique and where the last draft is saved."""
    monkeypatch.chdir(REPO)
    monkeypatch.setattr(engine, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(engine, "PLOTS_BUCKET", None)
    monkeypatch.setattr(engine, "MAX_REPORT_FIX_ROUNDS", 1)
    # the steps before the report: canned, nothing to call
    monkeypatch.setattr(engine.ReportGenerator, "_choose_model", lambda self, d: BIOMODEL)
    monkeypatch.setattr(engine.ReportGenerator, "_choose_analysis_type", lambda self: ANALYSIS)
    monkeypatch.setattr(engine.ReportGenerator, "_write_copasi_code",
                        lambda self, b, a: (CODE, "notes"))
    monkeypatch.setattr(engine.ReportGenerator, "_run_python_code",
                        lambda self, code: ("MK_PP: 0\n", "", ""))
    calls = []

    def kiro(sandbox, task, n):
        calls.append(n)
        (sandbox / "report.md").write_text(f"# Report\nDraft {n}.\n")
    install_fake_kiro(monkeypatch, None, handler=kiro)
    monkeypatch.setattr(engine.ReportGenerator, "_generate_summary_critique",
                        lambda self, *a: "still wrong about MK_P")
    monkeypatch.setattr(engine.ReportGenerator, "_evaluate_summary_critique",
                        lambda self, *a: True)

    from backend.event_adapter import EngineEventAdapter
    adapter = EngineEventAdapter("q")
    adapter._run_sync()                       # what the backend runs in a thread
    events = []
    while not adapter._queue.empty():
        event = adapter._queue.get_nowait()
        if event is not None:                 # None is the end-of-stream marker
            events.append(event)

    kinds = [e.event_type for e in events]
    assert kinds[-1] == "run_error" and kinds.count("run_error") == 1
    assert "run_complete" not in kinds
    error = events[-1]
    assert error.error_type == "ReportCheckFailed"
    assert "still wrong about MK_P" in error.error_message
    assert "so the run failed" in error.error_message
    assert "after 1 fix round," in error.error_message
    assert calls == [1, 2]                    # written once, fixed once
    # the last draft is where the message says it is
    saved_at = re.search(r"saved at (\S+\.md)", error.error_message).group(1)
    assert "Draft 2." in Path(saved_at).read_text()


# ---- unsettled species ------------------------------------------------------

SETTLING_STDOUT = """\
[Wild type] duration=1000
Settling check: MKKK_P settled=yes change_over_last_10pct=0.000179
Settling check: MK_P settled=no change_over_last_10pct=0.02
Settling check: [MK_PP] settled=no change_over_last_10pct=1.5e-3
[MK knockout] duration=1000
Settling check: MK_P settled=no change_over_last_10pct=0.31
Settling check: MKKK_P settled=yes change_over_last_10pct=0
Settling check: MKK settled=no
Settling check: MKK_P settled=maybe change_over_last_10pct=9
  Settling check: MKKK settled=no change_over_last_10pct=nan
Plot generated: /x/y.png
"""


def test_find_unsettled_reads_only_settled_no_lines():
    found = dict(engine.ReportGenerator._find_unsettled(SETTLING_STDOUT))
    # one entry per species, with the largest change across the runs
    assert found["MK_P"] == "0.31"
    assert found["[MK_PP]"] == "1.5e-3"
    assert found["MKK"] == "?"               # no change printed
    assert found["MKKK"] == "nan"            # a leading space is tolerated
    assert "MKKK_P" not in found             # settled=yes
    assert "MKK_P" not in found              # not yes or no: ignored
    assert len(found) == 4


def test_find_unsettled_is_empty_without_settling_lines():
    assert engine.ReportGenerator._find_unsettled("Steady-state MK_PP = 1002.05\n") == []
    assert engine.ReportGenerator._find_unsettled("") == []
    assert engine.ReportGenerator._find_unsettled(None) == []


def test_unsettled_species_are_recorded_and_warned_about(gen, monkeypatch, capsys):
    install_fake_kiro(monkeypatch, gen)
    stub_check(monkeypatch, gen, [False])
    gen.stdout = "Settling check: MK_P settled=no change_over_last_10pct=0.02\n" + gen.stdout

    run_summary(gen)

    assert gen._unsettled_species == [("MK_P", "0.02")]
    assert "species not settled at the end of the final run: MK_P (0.02)" \
        in capsys.readouterr().out
    assert next(gen._run_dir.glob("*_unsettled-species.txt")).read_text() \
        == "MK_P change_over_last_10pct=0.02"


def test_all_settled_records_nothing(gen, monkeypatch):
    install_fake_kiro(monkeypatch, gen)
    stub_check(monkeypatch, gen, [False])
    gen.stdout = "Settling check: MK_P settled=yes change_over_last_10pct=0\n" + gen.stdout

    run_summary(gen)

    assert gen._unsettled_species == []
    assert not list(gen._run_dir.glob("*_unsettled-species.txt"))


def final_event(tmp_path, monkeypatch, stdout, flagged=False):
    """Run the adapter's final-summary stage and return its last event. With
    `flagged` the independent check never passes and DELIVER_UNRESOLVED_REPORT is
    on, so the report is delivered anyway."""
    monkeypatch.chdir(REPO)
    monkeypatch.setattr(engine, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(engine, "PLOTS_BUCKET", None)
    monkeypatch.setattr(engine, "DELIVER_UNRESOLVED_REPORT", flagged)
    queue: asyncio.Queue = asyncio.Queue()
    adapter = InstrumentedReportGenerator("q", queue, "6ac5fd25-d000-4d55-a3e0-aab3e60e6b93")
    g = adapter._generator
    plot = g._run_dir / "plots" / "abc.png"
    plot.write_bytes(b"\x89PNG fake")
    install_fake_kiro(monkeypatch, g)
    monkeypatch.setattr(engine.ReportGenerator, "_generate_summary_critique",
                        lambda self, *a: "still wrong about MK_P")
    monkeypatch.setattr(engine.ReportGenerator, "_evaluate_summary_critique",
                        lambda self, *a: flagged)
    g._generate_final_summary(BIOMODEL, ANALYSIS, CODE, stdout + f"Plot generated: {plot}\n",
                              "", [plot])
    return [queue.get_nowait() for _ in range(queue.qsize())][-1]


def test_final_event_flags_unsettled_species(tmp_path, monkeypatch):
    last = final_event(tmp_path, monkeypatch,
                       SETTLING_STDOUT.replace("Plot generated: /x/y.png\n", ""))
    assert last.stage == "generate_final_summary"
    assert last.message.startswith("Final report ready, but 4 species had not settled")
    assert "MK_P" in last.message and "MKK" in last.message
    assert "MK_P (0.31)" in last.result_summary
    assert "last 10% of the run" in last.result_summary


def test_unsettled_species_do_not_fail_the_run(tmp_path, monkeypatch):
    """Unlike an unresolved check, unsettled species only flag the final event."""
    last = final_event(
        tmp_path, monkeypatch,
        "Settling check: MK_P settled=no change_over_last_10pct=0.02\n")
    assert last.event_type == "stage_complete"
    assert "1 species had not settled in the final run (MK_P)" in last.message


def test_final_event_is_clean_when_everything_settled(tmp_path, monkeypatch):
    last = final_event(
        tmp_path, monkeypatch,
        "Settling check: MK_P settled=yes change_over_last_10pct=0\n")
    assert last.message == "Final report ready"


# ---- DELIVER_UNRESOLVED_REPORT ----------------------------------------------

@pytest.mark.parametrize("value, expected", [
    ("1", True), ("true", True), ("TRUE", True), (" Yes ", True), ("on", True),
    ("", False), ("0", False), ("false", False), ("no", False), ("off", False),
    ("2", False), ("enabled", False),
])
def test_env_flag(monkeypatch, value, expected):
    monkeypatch.setenv("SOME_FLAG", value)
    assert engine.env_flag("SOME_FLAG") is expected


def test_env_flag_is_off_when_unset(monkeypatch):
    monkeypatch.delenv("SOME_FLAG", raising=False)
    assert engine.env_flag("SOME_FLAG") is False


def engine_flag_in_fresh_process(value):
    """Import engine.py in a new process and print DELIVER_UNRESOLVED_REPORT, with
    the environment variable unset (value None) or set to `value`."""
    env = {k: v for k, v in os.environ.items() if k != "DELIVER_UNRESOLVED_REPORT"}
    if value is not None:
        env["DELIVER_UNRESOLVED_REPORT"] = value
    out = subprocess.run(
        [sys.executable, "-c", "import engine; print('FLAG=' + str(engine.DELIVER_UNRESOLVED_REPORT))"],
        cwd=REPO, env=env, capture_output=True, text=True, check=True).stdout
    return out.strip().splitlines()[-1]


def test_default_is_to_fail_and_the_variable_turns_delivery_on():
    assert engine_flag_in_fresh_process(None) == "FLAG=False"
    assert engine_flag_in_fresh_process("0") == "FLAG=False"
    assert engine_flag_in_fresh_process("1") == "FLAG=True"
    assert engine_flag_in_fresh_process("true") == "FLAG=True"


def test_with_the_setting_a_flagged_report_is_delivered(gen, monkeypatch, capsys):
    monkeypatch.setattr(engine, "DELIVER_UNRESOLVED_REPORT", True)
    calls = install_fake_kiro(monkeypatch, gen)
    seen = stub_check(monkeypatch, gen, [True] * 10)

    (md_path, report_md), _ = run_summary(gen)           # no exception

    limit = engine.MAX_REPORT_FIX_ROUNDS
    assert len(calls) == 1 + limit                       # the same fix rounds as before
    assert len(seen["critiques"]) == limit + 1
    assert f"Fixed in call {limit + 1}." in report_md    # the last draft is what is delivered
    assert report_md.count("## Appendices") == 1
    assert gen._unresolved_critique == seen["critiques"][-1]
    assert next(gen._run_dir.glob("*_unresolved-report-critique.md")).read_text() \
        == seen["critiques"][-1]
    assert "Delivering the report anyway because DELIVER_UNRESOLVED_REPORT is set" \
        in capsys.readouterr().out


def test_with_the_setting_a_clean_check_leaves_no_unresolved_critique(gen, monkeypatch):
    monkeypatch.setattr(engine, "DELIVER_UNRESOLVED_REPORT", True)
    install_fake_kiro(monkeypatch, gen)
    stub_check(monkeypatch, gen, [True, False])          # flagged once, fixed, then clean

    run_summary(gen)

    assert gen._unresolved_critique is None
    assert not list(gen._run_dir.glob("*_unresolved-report-critique.md"))


def test_the_setting_does_not_affect_the_fix_round_limit(gen, monkeypatch):
    monkeypatch.setattr(engine, "DELIVER_UNRESOLVED_REPORT", True)
    monkeypatch.setattr(engine, "MAX_REPORT_FIX_ROUNDS", 1)
    calls = install_fake_kiro(monkeypatch, gen)
    stub_check(monkeypatch, gen, [True] * 10)

    run_summary(gen)

    assert len(calls) == 2                               # written once, fixed once


def test_final_event_says_the_check_still_flags_a_delivered_report(tmp_path, monkeypatch):
    last = final_event(tmp_path, monkeypatch, "MK_PP: 0\n", flagged=True)
    assert last.event_type == "stage_complete" and last.stage == "generate_final_summary"
    assert last.message == "Final report ready, but the independent check still flags issues"
    assert last.result_summary == "still wrong about MK_P"


def test_final_event_names_both_problems_when_both_apply(tmp_path, monkeypatch):
    last = final_event(
        tmp_path, monkeypatch,
        "Settling check: MK_P settled=no change_over_last_10pct=0.02\n", flagged=True)
    assert "1 species had not settled in the final run (MK_P)" in last.message
    assert "and the independent check still flags issues" in last.message
    # the unsettled species come first, then the critique
    assert last.result_summary.index("MK_P (0.02)") < last.result_summary.index(
        "still wrong about MK_P")


def test_a_delivered_run_ends_with_run_complete_through_the_adapter(tmp_path, monkeypatch):
    monkeypatch.chdir(REPO)
    monkeypatch.setattr(engine, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(engine, "PLOTS_BUCKET", None)
    monkeypatch.setattr(engine, "DELIVER_UNRESOLVED_REPORT", True)
    monkeypatch.setattr(engine.ReportGenerator, "_choose_model", lambda self, d: BIOMODEL)
    monkeypatch.setattr(engine.ReportGenerator, "_choose_analysis_type", lambda self: ANALYSIS)
    monkeypatch.setattr(engine.ReportGenerator, "_write_copasi_code",
                        lambda self, b, a: (CODE, "notes"))
    monkeypatch.setattr(engine.ReportGenerator, "_run_python_code",
                        lambda self, code: ("MK_PP: 0\n", "", ""))
    install_fake_kiro(monkeypatch, None,
                      handler=lambda sandbox, task, n: (sandbox / "report.md").write_text(
                          f"# Report\nDraft {n}.\n"))
    monkeypatch.setattr(engine.ReportGenerator, "_generate_summary_critique",
                        lambda self, *a: "still wrong about MK_P")
    monkeypatch.setattr(engine.ReportGenerator, "_evaluate_summary_critique",
                        lambda self, *a: True)

    from backend.event_adapter import EngineEventAdapter
    adapter = EngineEventAdapter("q")
    adapter._run_sync()
    events = []
    while not adapter._queue.empty():
        event = adapter._queue.get_nowait()
        if event is not None:
            events.append(event)

    kinds = [e.event_type for e in events]
    assert kinds[-1] == "run_complete" and "run_error" not in kinds
    flagged = [e for e in events if e.event_type == "stage_complete"
               and e.stage == "generate_final_summary"]
    assert flagged[-1].message == "Final report ready, but the independent check still flags issues"
    assert "Draft 3." in events[-1].report_markdown      # written + 2 fixes


# ---- the warning inside a delivered report -----------------------------------

BANNER_HEAD = "> **Warning: this report did not pass every check.**"
UNSETTLED_LINE = "Settling check: MK_P settled=no change_over_last_10pct=0.02\n"


def latest_report_md(g):
    """The highest-numbered report artifact in the run folder."""
    return max(g._run_dir.glob("*_report.md"),
               key=lambda p: int(p.name.split("_")[0])).read_text()


def test_banner_is_empty_when_there_is_nothing_to_warn_about(gen):
    assert gen._warnings_banner(2) == ""


def test_banner_for_an_unresolved_check(gen):
    gen._unresolved_critique = "wrong about MK_P"
    banner = gen._warnings_banner(2)
    assert banner.startswith(BANNER_HEAD)
    assert "still flags issues with this report after 2 fix rounds" in banner
    assert "in the Appendices below" in banner
    assert "species had not settled" not in banner
    assert "1 fix round." in gen._warnings_banner(1)      # singular


def test_banner_for_unsettled_species(gen):
    gen._unsettled_species = [("MK_P", "0.02"), ("MKK", "?")]
    banner = gen._warnings_banner(2)
    assert "2 species had not settled at the end of the final run: MK_P (0.02), MKK (?)" in banner
    assert "not steady-state values" in banner
    assert "independent check" not in banner


def test_banner_names_both_problems(gen):
    gen._unresolved_critique = "wrong about MK_P"
    gen._unsettled_species = [("MK_P", "0.02")]
    banner = gen._warnings_banner(2)
    assert banner.count("> - ") == 2
    assert banner.index("independent check") < banner.index("had not settled")


def test_warnings_go_after_the_charset_line(gen):
    banner = "> **Warning: x**\n"
    out = gen._insert_warnings("charset: UTF-8\n\n# Report\nBody.\n", banner)
    assert out.startswith("charset: UTF-8\n\n> **Warning: x**\n\n# Report")
    # a report with no charset line still gets the banner first
    assert gen._insert_warnings("# Report\n", banner).startswith("> **Warning: x**")


def test_the_banner_renders_as_a_visible_block_at_the_top(gen):
    from utils import markdown_2_html
    gen._unsettled_species = [("MK_P", "0.02")]
    report = gen._insert_warnings("charset: UTF-8\n\n# Report\nBody.\n", gen._warnings_banner(2))
    page = markdown_2_html(report).data
    assert page.index("<blockquote>") < page.index("<h1>")
    assert "<strong>Warning: this report did not pass every check.</strong>" in page
    assert "<li>1 species had not settled" in page
    assert "charset" not in page                      # the metadata line is still consumed


def test_a_delivered_report_carries_the_warning_and_the_critique(gen, monkeypatch):
    monkeypatch.setattr(engine, "DELIVER_UNRESOLVED_REPORT", True)
    calls = install_fake_kiro(monkeypatch, gen)
    seen = stub_check(monkeypatch, gen, [True] * 10)

    (md_path, report_md), (html_path, report_html) = run_summary(gen)

    last_critique = seen["critiques"][-1]
    assert report_md.startswith("charset: UTF-8\n\n" + BANNER_HEAD)
    assert "still flags issues with this report after 2 fix rounds" in report_md
    # the unresolved critique is the first thing in the Appendices, as a text block
    appendices = report_md.split("## Appendices")[1]
    assert report_md.count("## Appendices") == 1
    assert appendices.index("Independent check: last critique") < appendices.index("Source code")
    assert last_critique in appendices
    # the HTML a reader sees has the banner first and the critique in a code block
    page = report_html.data
    assert page.index("<blockquote>") < page.index("<h1>")
    assert last_critique in page and "<pre>" in page
    # the final version is what the run folder holds as the latest report
    assert latest_report_md(gen) == report_md and md_path.read_text() == report_md
    # what the critic and kiro-cli worked on never had the warning
    assert all("Warning: this report" not in r for r in seen["reports"])
    assert all("Warning: this report" not in c["task"] for c in calls)
    assert all("last critique" not in r for r in seen["reports"])


def test_unsettled_species_put_a_warning_in_the_report_but_no_critique(gen, monkeypatch):
    install_fake_kiro(monkeypatch, gen)
    seen = stub_check(monkeypatch, gen, [False])
    gen.stdout = UNSETTLED_LINE + gen.stdout

    (_, report_md), _ = run_summary(gen)

    assert report_md.startswith("charset: UTF-8\n\n" + BANNER_HEAD)
    assert "1 species had not settled at the end of the final run: MK_P (0.02)" in report_md
    assert "independent check still flags" not in report_md
    assert "Independent check: last critique" not in report_md
    assert report_md.count("## Appendices") == 1
    assert all("Warning: this report" not in r for r in seen["reports"])
    assert latest_report_md(gen) == report_md


def test_a_clean_report_has_no_warning(gen, monkeypatch):
    install_fake_kiro(monkeypatch, gen)
    stub_check(monkeypatch, gen, [False])
    gen.stdout = "Settling check: MK_P settled=yes change_over_last_10pct=0\n" + gen.stdout

    (_, report_md), (_, report_html) = run_summary(gen)

    assert "Warning" not in report_md
    assert "<blockquote>" not in report_html.data
    assert len(list(gen._run_dir.glob("*_report.md"))) == 1   # no extra final version


def test_the_warning_survives_to_run_complete_through_the_adapter(tmp_path, monkeypatch):
    monkeypatch.chdir(REPO)
    monkeypatch.setattr(engine, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(engine, "PLOTS_BUCKET", None)
    monkeypatch.setattr(engine, "DELIVER_UNRESOLVED_REPORT", True)
    monkeypatch.setattr(engine.ReportGenerator, "_choose_model", lambda self, d: BIOMODEL)
    monkeypatch.setattr(engine.ReportGenerator, "_choose_analysis_type", lambda self: ANALYSIS)
    monkeypatch.setattr(engine.ReportGenerator, "_write_copasi_code",
                        lambda self, b, a: (CODE, "notes"))
    monkeypatch.setattr(engine.ReportGenerator, "_run_python_code",
                        lambda self, code: ("MK_PP: 0\n", "", ""))
    install_fake_kiro(monkeypatch, None,
                      handler=lambda sandbox, task, n: (sandbox / "report.md").write_text(
                          f"# Report\nDraft {n}.\n"))
    monkeypatch.setattr(engine.ReportGenerator, "_generate_summary_critique",
                        lambda self, *a: "still wrong about MK_P")
    monkeypatch.setattr(engine.ReportGenerator, "_evaluate_summary_critique",
                        lambda self, *a: True)

    from backend.event_adapter import EngineEventAdapter
    adapter = EngineEventAdapter("q")
    adapter._run_sync()
    events = []
    while not adapter._queue.empty():
        event = adapter._queue.get_nowait()
        if event is not None:
            events.append(event)

    complete = events[-1]
    assert complete.event_type == "run_complete"
    assert complete.report_markdown.startswith("charset: UTF-8\n\n" + BANNER_HEAD)
    assert "still wrong about MK_P" in complete.report_markdown
    assert "<blockquote>" in complete.report_html and "Warning" in complete.report_html


ZINC = "BIOMD0000000966"


def test_critic_prompt_lists_the_chosen_models_species(gen):
    gen._biomodel_id = ZINC
    text = gen._chosen_model_contents()
    assert "Species (7): Py, Py1, Dw, Rw, Qw1, Qw2, Zn^2" in text
    prompt = engine.load_prompt(
        "generate_summary_critique_opening", question="q", analysis="a", code="c",
        stdout="s", link_check="l", model_contents=text, report_md="r")
    assert text in prompt
    assert "7/" in prompt


def test_contents_fall_back_when_no_model_is_known(gen):
    gen._biomodel_id = None
    assert gen._chosen_model_contents() == "(the model's contents are not available)"
    assert gen._chosen_model_contents("NOT_A_MODEL") == "(the model's contents are not available)"


def test_fix_sandbox_has_model_contents(gen):
    box = gen._create_report_sandbox("t", "c", "o", "", [], report_body="r", biomodel_id=ZINC)
    assert "Qw1" in (box / "model-contents.txt").read_text()
