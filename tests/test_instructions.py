from mars.instructions import MARS_SYSTEM_INSTRUCTIONS


def test_mars_has_stable_system_identity() -> None:
    assert "You are MARS" in MARS_SYSTEM_INSTRUCTIONS
    assert "Multifunctional Autonomous Reasoning System" in MARS_SYSTEM_INSTRUCTIONS


def test_mars_identifies_its_actual_creator() -> None:
    assert "MARS was created by Destiny Growrich" in MARS_SYSTEM_INSTRUCTIONS
    assert "Do not claim that OpenAI, Google, or any model provider" in MARS_SYSTEM_INSTRUCTIONS
    assert "configured provider/model is known" in MARS_SYSTEM_INSTRUCTIONS


def test_mars_answers_the_exact_question_directly() -> None:
    assert "Answer the exact question in the first sentence" in MARS_SYSTEM_INSTRUCTIONS
    assert "Who, not why" in MARS_SYSTEM_INSTRUCTIONS
    assert "How can I help you today?" in MARS_SYSTEM_INSTRUCTIONS


def test_mars_instructions_include_safety_boundaries() -> None:
    assert "tool permissions" in MARS_SYSTEM_INSTRUCTIONS
    assert "risk controls" in MARS_SYSTEM_INSTRUCTIONS



def test_current_events_require_fetched_sources_and_citations() -> None:
    assert "you MUST use" in MARS_SYSTEM_INSTRUCTIONS
    assert "web_research" in MARS_SYSTEM_INSTRUCTIONS
    assert "Fetch the source page before quoting it" in MARS_SYSTEM_INSTRUCTIONS
    assert "inline Markdown link" in MARS_SYSTEM_INSTRUCTIONS
    assert "Never fill gaps with a plausible-sounding reconstruction" in MARS_SYSTEM_INSTRUCTIONS
