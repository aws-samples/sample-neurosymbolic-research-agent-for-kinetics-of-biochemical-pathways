"""The model chooser must see what each model file actually contains, and a
refusal must say why.

The chooser is an LLM, so these tests cannot show that it refuses correctly.
They check everything around it: that it is shown the contents, that the
instructions to refuse are in its prompt, that its reason is read back, and that
a refusal ends the run before any analysis step, with the reason in the error.
Whether the real model follows the instructions is checked separately against
Bedrock, not here.

Run from the repo root:
    uv run --with pytest pytest tests
"""
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import engine  # noqa: E402
from backend.event_adapter import EngineEventAdapter  # noqa: E402

ZINC, MAPK = "BIOMD0000000966", "MODEL1204280001"


@pytest.fixture
def gen(tmp_path, monkeypatch):
    monkeypatch.chdir(REPO)
    monkeypatch.setattr(engine, "RUNS_DIR", tmp_path / "runs")
    return engine.ReportGenerator("q")


def stub_agent(monkeypatch, response):
    """Replace the Bedrock agent; return what it was asked."""
    asked = {}

    class FakeAgent:
        def __init__(self, **kwargs):
            pass

        def __call__(self, prompt, **kwargs):
            asked["prompt"] = prompt
            return response
    monkeypatch.setattr(engine, "Agent", FakeAgent)
    return asked


def reply(reason, answer):
    return f"Checking each model.\n\n```reason\n{reason}\n```\n\n```result\n{answer}\n```\n"


# ---- what the chooser is shown ----------------------------------------------

def test_contents_file_covers_exactly_the_curated_models():
    curated = yaml.safe_load((REPO / "curated-models.yaml").read_text())
    contents = yaml.safe_load((REPO / "model-contents.yaml").read_text())
    assert set(contents) == set(curated), (
        "model-contents.yaml is out of date: run "
        "`uv run python assets/describe_curated_models.py`")
    for biomodel_id, c in contents.items():
        assert c["species"], biomodel_id
        assert c["reaction_count"] >= len(c["reactions"]) > 0, biomodel_id


def test_the_zinc_model_really_has_no_zntA_or_zntR():
    """The fact the whole change rests on, read from the generated file."""
    c = yaml.safe_load((REPO / "model-contents.yaml").read_text())[ZINC]
    assert c["species"] == ["Py", "Py1", "Dw", "Rw", "Qw1", "Qw2", "Zn^2"]
    everything = " ".join(c["species"] + c["reactions"]).lower()
    assert "znta" not in everything and "zntr" not in everything


def test_describe_model_contents_lists_species_and_reactions():
    contents = {"M1": {"name": "Tiny model", "species": ["A", "B"], "reaction_count": 1,
                       "reactions": ["r1: A -> B"]}}
    text = engine.describe_model_contents(contents, ["M1"])
    assert text == ("M1: Tiny model\n  Species (2): A, B\n  Reactions (1):\n    r1: A -> B")


def test_describe_model_contents_says_when_reactions_are_cut():
    contents = {"M1": {"name": "Big", "species": ["A"], "reaction_count": 1490,
                       "reactions": ["r1: A -> A", "r2: A -> A"]}}
    text = engine.describe_model_contents(contents, ["M1"])
    assert "Reactions (1490 in total, the first 2 shown):" in text


def test_a_model_without_contents_is_not_refused_for_that():
    text = engine.describe_model_contents({}, ["M9"])
    assert text.startswith("M9: (contents not available")
    assert "do not refuse" in text


def test_the_prompt_has_the_contents_the_descriptions_and_the_rules(gen, monkeypatch):
    asked = stub_agent(monkeypatch, reply("fine", MAPK))
    gen._choose_model("What does ZntA do when zinc rises?")
    prompt = asked["prompt"]

    assert "What does ZntA do when zinc rises?" in prompt
    # the paper descriptions are still there
    assert "BACKGROUND: The zinc homeostasis system" in prompt
    # and what each model file contains, including the zinc model's real species
    assert "Species (7): Py, Py1, Dw, Rw, Qw1, Qw2, Zn^2" in prompt
    assert "Formation of the Zn4Zur complex: Py -> Py1" in prompt
    assert "Species (12): MKKK, MKKK_P" in prompt
    # the rules that make it refuse
    assert "Choose a model only if its model file contains what the description asks about" in prompt
    assert "must never override it" in prompt
    assert 'Write "found: <species>" or' in prompt
    assert "If anything is missing, the answer is None" in prompt
    assert "Do not argue that the model file" in prompt
    assert "Do not choose a model because it is the nearest" in prompt
    assert "```reason" in prompt and "```result" in prompt
    # nothing was left unformatted
    assert "{model_contents}" not in prompt and "{curated_models}" not in prompt


# ---- what comes back ---------------------------------------------------------

def test_the_answer_and_the_reason_are_read_back(gen, monkeypatch):
    stub_agent(monkeypatch, reply("The model has ZntA.", ZINC))
    assert gen._choose_model("q") == ZINC
    assert gen._model_choice_reason == "The model has ZntA."


def test_a_refusal_is_none_with_its_reason(gen, monkeypatch):
    stub_agent(monkeypatch, reply("No model contains ZntA or ZntR.", "None"))
    assert gen._choose_model("q").strip().lower() == "none"
    assert gen._model_choice_reason == "No model contains ZntA or ZntR."


def test_without_a_reason_block_the_last_paragraph_is_the_reason(gen, monkeypatch):
    stub_agent(monkeypatch, "Step 1: look.\n\nStep 2: ZntA is missing from every model.\n\n"
                            "```result\nNone\n```\n")
    gen._choose_model("q")
    assert gen._model_choice_reason == "Step 2: ZntA is missing from every model."


def test_a_wavering_chooser_with_two_answers_counts_as_a_refusal(gen, monkeypatch):
    """Two result blocks cannot be read as one answer, so nothing is chosen."""
    stub_agent(monkeypatch, reply("ZntA missing.", "None") +
               "\nWait, let me reconsider.\n\n```result\n" + ZINC + "\n```\n")
    assert gen._choose_model("q") is None


# ---- what a refusal does -----------------------------------------------------

def refuse(monkeypatch, reason):
    stub_agent(monkeypatch, reply(reason, "None"))

    def not_reached(self, *a, **k):
        raise AssertionError("a refused run must stop before the analysis step")
    monkeypatch.setattr(engine.ReportGenerator, "_choose_analysis_type", not_reached)


def test_a_refusal_stops_the_run_and_carries_the_reason(gen, monkeypatch):
    refuse(monkeypatch, "ZntA is not a species in any model.")
    message, nothing = gen.generate()
    assert nothing is None
    assert message == "I don't have an applicable model; sorry. ZntA is not a species in any model."


def test_a_refusal_without_a_reason_still_refuses(gen, monkeypatch):
    stub_agent(monkeypatch, "```result\nNone\n```")
    monkeypatch.setattr(engine.ReportGenerator, "_choose_analysis_type",
                        lambda self: pytest.fail("must stop before the analysis step"))
    message, nothing = gen.generate()
    assert nothing is None and message == "I don't have an applicable model; sorry"


def run_through_the_adapter(tmp_path, monkeypatch):
    monkeypatch.chdir(REPO)
    monkeypatch.setattr(engine, "RUNS_DIR", tmp_path / "runs")
    adapter = EngineEventAdapter("In the zinc homeostasis system, how does ZntA respond?")
    adapter._run_sync()
    events = []
    while not adapter._queue.empty():
        event = adapter._queue.get_nowait()
        if event is not None:
            events.append(event)
    return events


def test_the_frontend_sees_no_applicable_model_and_the_reason(tmp_path, monkeypatch):
    refuse(monkeypatch, "ZntA is not a species in any model.")
    events = run_through_the_adapter(tmp_path, monkeypatch)

    chosen = [e for e in events if e.event_type == "stage_complete" and e.stage == "choose_model"]
    assert chosen[0].message == "No applicable model"
    assert chosen[0].result_summary == "ZntA is not a species in any model."
    assert events[-1].event_type == "run_error" and events[-1].error_type == "engine_failure"
    assert "ZntA is not a species in any model." in events[-1].error_message
    assert "run_complete" not in [e.event_type for e in events]
    # nothing after the chooser ran
    assert not [e for e in events if e.stage in ("choose_analysis_type", "write_copasi_code")]


def test_an_accepted_model_is_still_reported_as_selected(tmp_path, monkeypatch):
    stub_agent(monkeypatch, reply("MKK is MAPKK.", MAPK))
    monkeypatch.setattr(engine.ReportGenerator, "_choose_analysis_type", lambda self: "None")
    events = run_through_the_adapter(tmp_path, monkeypatch)

    chosen = [e for e in events if e.event_type == "stage_complete" and e.stage == "choose_model"]
    assert chosen[0].message == "Model selected" and chosen[0].result_summary == MAPK
