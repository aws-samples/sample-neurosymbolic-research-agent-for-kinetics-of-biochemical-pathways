"""Tests for the version-2 pipeline, where a single kiro-cli session writes,
runs, fixes and critiques the simulation.

kiro-cli itself is replaced by a fake that writes simulation.py / NOTES.md
into the sandbox, so these tests check the engine's side of the contract:
the task it hands kiro-cli, how it reads the result back, and the engine's
own final run of the simulation.

Run from the repo root (engine.py loads its YAML config from the cwd):
    uv run --with pytest pytest tests
"""
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import engine  # noqa: E402

REAL_RUN = subprocess.run

# A real (tiny) simulation: no COPASI needed, but it honours PLOTS_DIR and the
# "Plot generated:" contract exactly as the template asks.
GOOD_SIM = textwrap.dedent("""\
    import os
    from uuid import uuid4
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.plot([0, 1, 2], [0, 1, 4])
    path = os.path.join(os.environ["PLOTS_DIR"], f"{uuid4()}.png")
    plt.savefig(path)
    print("steady state MAPK-PP: 0.42")
    print(f"Plot generated: {path}")
""")


@pytest.fixture
def generator(tmp_path, monkeypatch):
    monkeypatch.chdir(REPO)
    monkeypatch.setattr(engine, "RUNS_DIR", tmp_path / "runs")
    return engine.ReportGenerator("What is the effect of knocking out MK?")


def fake_kiro(code=GOOD_SIM, notes="All checks passed.", calls=None,
              raise_timeout=False):
    """Build a stand-in for subprocess.run that acts like kiro-cli.

    engine and utils share the subprocess module, so anything that is not a
    kiro-cli call (the engine's own run of simulation.py) goes to the real run.
    """
    def _run(cmd, cwd=None, **kwargs):
        if cmd[0] != "kiro-cli":
            return REAL_RUN(cmd, cwd=cwd, **kwargs)
        assert cmd[:4] == ["kiro-cli", "chat", "--no-interactive", "--trust-all-tools"]
        if calls is not None:
            calls.append({"cmd": cmd, "cwd": Path(cwd), **kwargs})
        if code is not None:
            (Path(cwd) / "simulation.py").write_text(code)
        if notes is not None:
            (Path(cwd) / "NOTES.md").write_text(notes)
        if raise_timeout:
            raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout"), output=b"partial")
        return subprocess.CompletedProcess(cmd, 0, stdout="done", stderr="")
    return _run


def test_task_template_fills_every_placeholder(generator, monkeypatch):
    calls = []
    monkeypatch.setattr(engine.subprocess, "run", fake_kiro(calls=calls))
    generator._write_copasi_code("BIOMD0000000595", "Knock_out_analysis")

    sandbox = calls[0]["cwd"]
    task = (sandbox / "TASK.md").read_text()
    # Every placeholder was substituted, and the f-string example survived .format()
    assert "{" + "question" + "}" not in task
    assert 'f"{uuid4()}.png"' in task
    assert "BIOMD0000000595" in task
    # kiro-cli is told to run with the engine's interpreter and a scratch plots dir
    assert f"PLOTS_DIR={sandbox / 'plots'} {sys.executable} simulation.py" in task
    assert (sandbox / "plots").is_dir()
    assert calls[0]["timeout"] == engine.KIRO_TIMEOUT_SECS


def test_task_tells_kiro_to_run_until_species_settle(generator, monkeypatch):
    calls = []
    monkeypatch.setattr(engine.subprocess, "run", fake_kiro(calls=calls))
    generator._write_copasi_code("MODEL1204280001", "Knock_out_analysis")
    task = (calls[0]["cwd"] / "TASK.md").read_text()

    assert "Running Until It Settles" in task
    # the standard line the report session and the critic key on
    assert "Settling check: <species> settled=<yes|no> change_over_last_10pct=<number>" in task
    # the example's duration must not be copied
    assert "Do not copy the duration" in task
    assert "double the duration and run again" in task
    # the critique checklist and the notes ask about it too
    assert "`Settling check` lines show every reported" in task
    assert "whether every reported species had settled" in task
    # the template still formats: the f-string example survived .format()
    assert 'f"{uuid4()}.png"' in task


def test_report_task_and_critic_use_the_settling_check_lines(generator, monkeypatch):
    template = (REPO / "task-templates" / "write-report.md").read_text()
    assert "do not describe those values as steady-state values" in template
    assert "matches the\n     `Settling check` lines" in template

    prompt = engine.load_prompt(
        "generate_summary_critique_opening", question="q", analysis="a",
        code="c", stdout="s", link_check="l", model_contents="m", report_md="r")
    assert "`Settling check` lines" in prompt
    assert "settled=no" in prompt


def test_single_kiro_call_returns_code_and_notes(generator, monkeypatch):
    calls = []
    monkeypatch.setattr(engine.subprocess, "run", fake_kiro(calls=calls))
    code, notes = generator._write_copasi_code("BIOMD0000000595", "Knock_out_analysis")
    assert code == GOOD_SIM
    assert notes == "All checks passed."
    assert len(calls) == 1  # one kiro-cli session, nothing else


def test_missing_notes_is_tolerated(generator, monkeypatch):
    monkeypatch.setattr(engine.subprocess, "run", fake_kiro(notes=None))
    _, notes = generator._write_copasi_code("BIOMD0000000595", "Knock_out_analysis")
    assert "no NOTES.md" in notes


def test_missing_simulation_raises(generator, monkeypatch):
    monkeypatch.setattr(engine.subprocess, "run", fake_kiro(code=None))
    with pytest.raises(RuntimeError, match="did not produce simulation.py"):
        generator._write_copasi_code("BIOMD0000000595", "Knock_out_analysis")


def test_timeout_keeps_latest_simulation(generator, monkeypatch):
    monkeypatch.setattr(engine.subprocess, "run", fake_kiro(raise_timeout=True))
    code, _ = generator._write_copasi_code("BIOMD0000000595", "Knock_out_analysis")
    assert code == GOOD_SIM
    stderr_artifact = next(generator._run_dir.glob("*_kiro-cli-stderr.txt"))
    assert "timed out" in stderr_artifact.read_text()


def _stub_selection_and_summary(generator, monkeypatch):
    monkeypatch.setattr(generator, "_choose_model", lambda q: "BIOMD0000000595")
    monkeypatch.setattr(generator, "_choose_analysis_type", lambda: "Knock_out_analysis")
    captured = {}

    def fake_summary(biomodel_id, analysis_type, code, stdout, stderr, plot_files):
        captured.update(code=code, stdout=stdout, plot_files=plot_files)
        return "summary"
    monkeypatch.setattr(generator, "_generate_final_summary", fake_summary)
    return captured


def test_engine_reruns_final_code_into_run_plots_dir(generator, monkeypatch):
    monkeypatch.setattr(engine.subprocess, "run", fake_kiro())
    captured = _stub_selection_and_summary(generator, monkeypatch)

    assert generator.generate() == "summary"
    assert captured["code"] == GOOD_SIM
    assert "steady state MAPK-PP: 0.42" in captured["stdout"]
    # Plots come from the engine's own run, in {run_dir}/plots, not kiro's scratch dir
    assert len(captured["plot_files"]) == 1
    plot = captured["plot_files"][0]
    assert plot.parent == generator._run_dir / "plots"
    assert plot.exists()


def test_failing_final_run_stops_before_report(generator, monkeypatch):
    monkeypatch.setattr(engine.subprocess, "run",
                        fake_kiro(code="raise SystemExit('boom')"))
    captured = _stub_selection_and_summary(generator, monkeypatch)
    with pytest.raises(RuntimeError, match="Final simulation from kiro-cli failed"):
        generator.generate()
    assert captured == {}  # no report was generated from a broken run
