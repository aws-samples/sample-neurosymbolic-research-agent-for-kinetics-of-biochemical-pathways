"""The run ID streamed to the frontend must match the run folder and the
report's plot URLs.

Run from the repo root:
    uv run --with pytest pytest tests
"""
import asyncio
import sys
import uuid
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import engine  # noqa: E402
from backend.event_adapter import InstrumentedReportGenerator  # noqa: E402


@pytest.fixture(autouse=True)
def runs_dir(tmp_path, monkeypatch):
    monkeypatch.chdir(REPO)
    monkeypatch.setattr(engine, "RUNS_DIR", tmp_path / "runs")
    return tmp_path / "runs"


def test_given_run_id_is_used_for_folder_and_plot_urls(runs_dir):
    run_id = str(uuid.uuid4())
    gen = engine.ReportGenerator("q", run_id=run_id)
    assert gen._run_id == run_id
    assert gen._run_dir == runs_dir / run_id
    assert (runs_dir / run_id / "plots").is_dir()
    assert run_id in gen._plots_base_url


def test_without_run_id_a_new_one_is_made():
    a, b = engine.ReportGenerator("q"), engine.ReportGenerator("q")
    assert a._run_id != b._run_id
    uuid.UUID(a._run_id)


@pytest.mark.parametrize("bad", ["../../etc", "not-a-uuid", "abc/def"])
def test_non_uuid_run_id_is_rejected(bad):
    with pytest.raises(ValueError):
        engine.ReportGenerator("q", run_id=bad)


def test_backend_events_and_engine_share_one_run_id(runs_dir):
    run_id = str(uuid.uuid4())
    queue: asyncio.Queue = asyncio.Queue()
    adapter = InstrumentedReportGenerator("q", queue, run_id)
    assert adapter._generator._run_id == run_id
    assert adapter._generator._run_dir == runs_dir / run_id

    adapter._emit_event("stage_start", stage="choose_model", message="x")
    assert queue.get_nowait().run_id == run_id
