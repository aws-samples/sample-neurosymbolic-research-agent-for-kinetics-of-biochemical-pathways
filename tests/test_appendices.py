"""The Appendices (source code, stdout, stderr) must render as code blocks in
the HTML report, with no raw fence markers left in the text, even when the code
or output itself contains backtick fences.

Rendering goes through the same markdown converter the engine uses for the
report, so this checks what a reader of the HTML report sees.

Run from the repo root:
    uv run --with pytest pytest tests
"""
import html
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import engine  # noqa: E402
from utils import markdown_2_html  # noqa: E402


@pytest.fixture
def gen(tmp_path, monkeypatch):
    monkeypatch.chdir(REPO)
    monkeypatch.setattr(engine, "RUNS_DIR", tmp_path / "runs")
    return engine.ReportGenerator("q")


def rendered(gen, code, stdout, stderr=""):
    md = "# Report\n\nBody.\n\n" + gen._build_appendices(code, stdout, stderr, [])
    page = markdown_2_html(md).data
    blocks = re.findall(r"<pre>(.*?)</pre>", page, flags=re.DOTALL)
    # plain text of each rendered code block: strip highlighting tags, unescape
    texts = [html.unescape(re.sub(r"<[^>]+>", "", b)) for b in blocks]
    return md, page, texts


def test_source_and_stdout_render_as_code_blocks(gen):
    code = "import os\nprint('MK_PP: 0')\n"
    stdout = "MK_PP: 0\nSettling check: MK settled=yes change_over_last_10pct=0\n"
    md, page, texts = rendered(gen, code, stdout)

    assert len(texts) == 2
    assert "print('MK_PP: 0')" in texts[0] and "import os" in texts[0]
    assert "Settling check: MK settled=yes" in texts[1]
    # no raw markers left in the page, and none were written into the markdown
    assert "<<<<<" not in md and ">>>>>" not in md
    assert "&lt;&lt;&lt;" not in page and "<<<<<" not in page
    # headings and the collapsible sections are intact
    assert "<h2>Appendices</h2>" in page
    assert page.count("<details>") == 2


def test_stderr_is_a_code_block_only_when_present(gen):
    _, _, without = rendered(gen, "x = 1", "out")
    _, page, with_err = rendered(gen, "x = 1", "out", stderr="Warning: slow solver")
    assert len(without) == 2
    assert len(with_err) == 3 and "Warning: slow solver" in with_err[2]
    assert "<h3>Stderr</h3>" in page


def test_stdout_is_not_syntax_highlighted_as_code(gen):
    # Without a language the highlighter guesses one and colours this real
    # stdout shape (it did in a real run); the text lexer adds no markup.
    stdout = ("[Wild type] duration=1000\n"
              "Settling check: MKKK_P settled=yes change_over_last_10pct=0.000179\n"
              "species      WT final     KO final\n"
              "MK_PP       1002.0537       0.0000\n")
    _, page, _ = rendered(gen, "x = 1", stdout)
    stdout_block = re.findall(r"<pre>(.*?)</pre>", page, flags=re.DOTALL)[1]
    assert "<span class=" not in stdout_block


def test_code_that_contains_a_fence_cannot_close_its_block(gen):
    code = 'doc = """\n```\nnot a fence\n```\n"""\nprint(doc)\n'
    stdout = "output with a ``` fence\nand a second line\n"
    md, page, texts = rendered(gen, code, stdout)

    # still exactly two blocks, each holding all of its content
    assert len(texts) == 2
    assert "not a fence" in texts[0] and "print(doc)" in texts[0]
    assert "and a second line" in texts[1]
    assert "```" in texts[0] and "```" in texts[1]
    # later sections were not swallowed or broken
    assert "<h3>Stdout</h3>" in page


@pytest.mark.parametrize("text, expected", [
    ("", "```"),
    ("no backticks", "```"),
    ("one ` and `` two", "```"),
    ("has ``` three", "````"),
    ("has ````` five", "``````"),
])
def test_fence_length(text, expected):
    assert engine.ReportGenerator._fence_for(text) == expected


def test_appendices_can_still_be_replaced_after_a_rewrite(gen):
    appendices = gen._build_appendices("x = 1", "out", "", [])
    rewritten = "# Report v2\n\n## Appendices\nI rewrote the code.\n"
    final = gen._attach_appendices(rewritten, appendices)
    assert final.count("## Appendices") == 1
    assert "I rewrote the code." not in final and "x = 1" in final
