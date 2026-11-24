"""Parser for splitting Markdown documents into titled sections."""


def parse_sections(markdown: str) -> list[tuple[str, str]]:
    """Split markdown text into sections on '## ' headings.

    Skips the top-level title line ('# ') and any preamble before the first section.
    For each section, heading is stripped of '## ' and outer whitespace.
    The section body is stripped of leading and trailing whitespace.

    Args:
        markdown: Full Markdown document string.

    Returns:
        List of (heading, text) tuples.
    """
    sections: list[tuple[str, str]] = []
    current_heading: str | None = None
    current_lines: list[str] = []

    for line in markdown.splitlines():
        if line.startswith("## "):
            if current_heading is not None:
                sections.append((current_heading, "\n".join(current_lines).strip()))
                current_lines = []
            current_heading = line.removeprefix("## ").strip()
        elif current_heading is not None:
            current_lines.append(line)

    if current_heading is not None:
        sections.append((current_heading, "\n".join(current_lines).strip()))

    return sections
