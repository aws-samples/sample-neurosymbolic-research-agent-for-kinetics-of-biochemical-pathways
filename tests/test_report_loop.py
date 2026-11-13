"""Tests for the report critique loop: Appendices survive LLM rewrites, and
the critic gets real plots plus the engine's own image-link check.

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
    monkeypatch.setattr(engine, "PLOTS_BUCKET", None)
    monkeypatch.setattr(engine, "invoke_model",
                        lambda model_id, body: "```result\n# Report\nBody text.\n```")
    g = engine.ReportGenerator("What is the effect of knocking out MK?")
    plot = g._run_dir / "plots" / "abc.png"
    plot.write_bytes(PNG)
    g.test_plot = plot
    g.test_stdout = f"MK_PP: 0\nPlot generated: {plot}\n"
    return g


def test_appendices_survive_rewrites_that_drop_or_change_them(gen, monkeypatch):
    rewrites = iter([
        "charset: UTF-8\n\n# Report v2\n",                                   # drops them
        "charset: UTF-8\n\n# Report v3\n\n## Appendices\nI rewrote the code.\n",  # alters them
    ])
    monkeypatch.setattr(gen, "_generate_summary_critique", lambda *a: "fix it")
    verdicts = iter([True, True, False])
    monkeypatch.setattr(gen, "_evaluate_summary_critique", lambda *a: next(verdicts))
    monkeypatch.setattr(gen, "_implement_summary_critique", lambda *a: next(rewrites))

    (_, report_md), _ = gen._generate_final_summary(
        "BIOMD0000000595", "Knock_out_analysis", code="print('sim')",
        stdout=gen.test_stdout, stderr="", plot_files=[gen.test_plot])

    assert "# Report v3" in report_md
    assert report_md.count("## Appendices") == 1
    assert "I rewrote the code." not in report_md
    assert "print('sim')" in report_md                     # source code appendix
    assert "MK_PP: 0" in report_md                         # stdout appendix
    assert f"{gen._plots_base_url}abc.png" in report_md    # plot appendix


def test_first_report_has_appendices_once(gen):
    report = gen._summarize_result("BIOMD0000000595", "Knock_out_analysis",
                                   code="print('sim')", stdout=gen.test_stdout,
                                   stderr="", plot_files=[gen.test_plot])
    assert report.startswith("charset: UTF-8")
    assert report.count("## Appendices") == 1
    assert report.index("Body text.") < report.index("## Appendices")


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
