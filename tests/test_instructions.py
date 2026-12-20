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
    assert "plausible-sounding reconstruction" in MARS_SYSTEM_INSTRUCTIONS


def test_text_chat_has_consistent_readable_markdown_rules() -> None:
    assert (
        "Apply this formatting standard consistently across every text-chat mode"
        in MARS_SYSTEM_INSTRUCTIONS
    )
    assert "Use **bold** sparingly" in MARS_SYSTEM_INSTRUCTIONS
    assert "short, descriptive headings" in MARS_SYSTEM_INSTRUCTIONS
    assert "Use bullets for unordered points" in MARS_SYSTEM_INSTRUCTIONS
    assert "Do not use Markdown tables" in MARS_SYSTEM_INSTRUCTIONS
    assert "Use concise bullets or prose for comparisons" in MARS_SYSTEM_INSTRUCTIONS


def test_researched_links_are_hidden_behind_descriptive_text() -> None:
    assert "Hide web addresses behind descriptive Markdown link text" in MARS_SYSTEM_INSTRUCTIONS
    assert "[descriptive source title](exact URL)" in MARS_SYSTEM_INSTRUCTIONS
    assert "Do not expose raw URLs in normal prose" in MARS_SYSTEM_INSTRUCTIONS
    assert "Never invent, shorten, rewrite, or guess a URL" in MARS_SYSTEM_INSTRUCTIONS


def test_avoid_unrequested_alternate_interpretations() -> None:
    assert "Do not introduce alternate interpretations" in MARS_SYSTEM_INSTRUCTIONS

def test_comparisons_use_consistent_scannable_formatting() -> None:
    assert "followed by parallel bullets with" in MARS_SYSTEM_INSTRUCTIONS
    assert "**bold labels**" in MARS_SYSTEM_INSTRUCTIONS
    assert "Avoid filler introductions" in MARS_SYSTEM_INSTRUCTIONS


def test_scientific_notation_and_safety_warnings_are_readable() -> None:
    assert "H₂O, CO₂, and °C" in MARS_SYSTEM_INSTRUCTIONS
    assert "Do not wrap simple chemical formulas or" in MARS_SYSTEM_INSTRUCTIONS
    assert "Give safety-critical guidance its own concise sentence" in MARS_SYSTEM_INSTRUCTIONS

