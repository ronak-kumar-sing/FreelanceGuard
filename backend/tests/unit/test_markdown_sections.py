"""Unit tests for Markdown section parsing."""

from pathlib import Path

from app.services.markdown_sections import parse_sections


def test_parse_sample_rules_file() -> None:
    """Parsing sample_rules.md produces exactly 10 sections with expected titles."""
    fixture_dir = Path(__file__).parents[1] / "fixtures" / "rulebook"
    sample_rules_path = fixture_dir / "sample_rules.md"
    content = sample_rules_path.read_text(encoding="utf-8")
    sections = parse_sections(content)

    assert len(sections) == 10
    assert sections[0] == (
        "Article 1 (Purpose)",
        "These sample rules protect freelancers who receive work from businesses.",
    )
    assert sections[1] == (
        "Article 2 (Written terms)",
        "When a business gives work to a freelancer, it must state in writing the scope "
        "of the work, the fee, the payment method and the payment date.",
    )
    assert sections[2] == (
        "Article 3 (Payment deadline)",
        "The payment date must be no later than sixty days after the business receives the work.",
    )
    assert sections[9] == (
        "Article 10 (Reports)",
        "A freelancer may report a breach of these rules to the authority.",
    )


def test_skips_title_and_preamble() -> None:
    """Top-level title (# ) and preamble text before the first section are skipped."""
    md = (
        "# Document Title\n\n"
        "This is a preamble paragraph that should be ignored.\n\n"
        "## Section One\n"
        "Body of section one.\n\n"
        "## Section Two\n"
        "Body of section two."
    )
    sections = parse_sections(md)
    assert len(sections) == 2
    assert sections[0] == ("Section One", "Body of section one.")
    assert sections[1] == ("Section Two", "Body of section two.")


def test_multiline_body_whitespace_stripped() -> None:
    """Section text preserves internal line breaks while stripping outer whitespace."""
    md = "## Multi-line Section\n\nFirst line.\n\nSecond line.\nThird line.\n\n\n"
    sections = parse_sections(md)
    assert len(sections) == 1
    heading, text = sections[0]
    assert heading == "Multi-line Section"
    assert text == "First line.\n\nSecond line.\nThird line."


def test_empty_input_returns_empty_list() -> None:
    """Empty or header-only markdown returns an empty list."""
    assert parse_sections("") == []
    assert parse_sections("   \n\n  ") == []
    assert parse_sections("# Just a Title\nSome preamble.") == []
