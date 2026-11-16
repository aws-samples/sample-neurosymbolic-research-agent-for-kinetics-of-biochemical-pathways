"""Tests for what the independent report critic is given: the plots as images,
plus the engine's own check of every inline image link.

Bedrock is replaced by stubs, so nothing here calls AWS.

Run from the repo root:
    uv run --with pytest pytest tests
"""
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import engine  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n fake"


@pytest.fixture
def gen(tmp_path, monkeypatch):
    monkeypatch.chdir(REPO)
    monkeypatch.setattr(engine, "RUNS_DIR", tmp_path / "runs")
    g = engine.ReportGenerator("What is the effect of knocking out MK?")
    plot = g._run_dir / "plots" / "abc.png"
    plot.write_bytes(PNG)
    g.test_plot = plot
    g.test_stdout = f"MK_PP: 0\nPlot generated: {plot}\n"
    return g


def test_image_link_check(gen):
    base = gen._plots_base_url
    assert gen._check_image_link(f"{base}abc.png")
    assert not gen._check_image_link(f"{base}missing.png")
    assert not gen._check_image_link(f"{base}../../etc/passwd")
    # Not a plot link: fetched over HTTP; nothing listens on port 9
    assert not gen._check_image_link("http://127.0.0.1:9/x.png")


def test_critic_gets_plots_and_link_check_not_a_tool(gen, monkeypatch):
    seen = {}

    class FakeAgent:
        def __init__(self, **kwargs):
            seen["tools"] = kwargs.get("tools")

        def __call__(self, content):
            seen["content"] = content
            return "looks good"
    monkeypatch.setattr(engine, "Agent", FakeAgent)

    report_md = (f"# Report\n![ok]({gen._plots_base_url}abc.png)\n"
                 f"![bad]({gen._plots_base_url}gone.png)\n")
    assert gen._generate_summary_critique(
        "print(1)", gen.test_stdout, "Knock_out_analysis", report_md) == "looks good"

    assert seen["tools"] == []
    texts = "\n".join(b["text"] for b in seen["content"] if "text" in b)
    assert "scan_page" not in texts
    assert f"`{gen._plots_base_url}abc.png` (alt text 'ok'): loads as an image" in texts
    assert f"`{gen._plots_base_url}gone.png` (alt text 'bad'): BROKEN" in texts
    images = [b["image"] for b in seen["content"] if "image" in b]
    assert images == [{"format": "png", "source": {"bytes": PNG}}]
    # The persisted request artifact has the image payload elided
    artifact = next(gen._run_dir.glob("*_gen_sum_critique-message.yaml")).read_text()
    assert "elided" in artifact and "PNG" not in artifact
