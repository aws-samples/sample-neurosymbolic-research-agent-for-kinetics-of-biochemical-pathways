"""Tests for the PLOTS_BUCKET / PLOTS_BASE_URL plot configuration.

S3 is replaced by a stub, so nothing here calls AWS.

Run from the repo root:
    uv run --with pytest pytest tests
"""
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import engine  # noqa: E402


@pytest.fixture
def generator(tmp_path, monkeypatch):
    monkeypatch.chdir(REPO)
    monkeypatch.setattr(engine, "RUNS_DIR", tmp_path / "runs")
    uploads = []
    monkeypatch.setattr(engine, "save_image_to_s3",
                        lambda data, bucket, key: uploads.append((bucket, key)))
    gen = engine.ReportGenerator("What is the effect of knocking out MK?")
    plot = gen._run_dir / "plots" / "abc.png"
    plot.write_bytes(b"\x89PNG fake")
    return gen, plot, uploads


def test_no_bucket_means_no_upload(generator, monkeypatch):
    gen, plot, uploads = generator
    monkeypatch.setattr(engine, "PLOTS_BUCKET", None)
    gen._upload_plots([plot])
    assert uploads == []
    # Default links point at the backend's /runs mount for this run
    appendices = gen._build_appendices("print(1)", "1", "", [plot])
    assert f"http://localhost:8000/runs/{gen._run_id}/plots/abc.png" in appendices


def test_bucket_set_uploads_each_plot(generator, monkeypatch):
    gen, plot, uploads = generator
    monkeypatch.setattr(engine, "PLOTS_BUCKET", "amzn-s3-demo-bucket")
    gen._upload_plots([plot])
    assert uploads == [("amzn-s3-demo-bucket", "plots/abc.png")]


def test_failed_upload_does_not_raise(generator, monkeypatch, capsys):
    gen, plot, _ = generator
    monkeypatch.setattr(engine, "PLOTS_BUCKET", "amzn-s3-demo-bucket")

    def boom(*args):
        raise RuntimeError("AccessDenied")
    monkeypatch.setattr(engine, "save_image_to_s3", boom)
    gen._upload_plots([plot])
    assert "S3 upload to amzn-s3-demo-bucket failed" in capsys.readouterr().out


def test_plots_base_url_without_run_id(tmp_path, monkeypatch):
    """A CloudFront-style base URL has no {run_id}; links use it as is."""
    monkeypatch.chdir(REPO)
    monkeypatch.setattr(engine, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(engine, "PLOTS_BASE_URL_TEMPLATE",
                        "https://d111111abcdef8.cloudfront.net/plots/")
    gen = engine.ReportGenerator("q")
    assert gen._plots_base_url == "https://d111111abcdef8.cloudfront.net/plots/"
    md = engine.make_images_self_contained("![p](plots/abc.png)", gen._run_id)
    assert "![p](https://d111111abcdef8.cloudfront.net/plots/abc.png)" in md


def test_no_personal_resources_hardcoded():
    for name in ("engine.py", "prompts.yaml", "architecture.md", "README.md"):
        text = (REPO / name).read_text()
        assert "sgh-copasi" not in text, name
        assert "d3av6g8ag5yn2z" not in text, name
