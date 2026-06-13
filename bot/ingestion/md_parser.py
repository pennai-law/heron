"""Markdown text extraction module with page number and source detection."""

import re
from pathlib import Path
from typing import List, Tuple, Optional, Dict, Any

import yaml


def extract_text_from_markdown(
    md_path: str | Path,
    default_source: str | None = None,
) -> List[Tuple[int, str, str]]:
    """
    Extract text from a Markdown file, split by page markers.

    Looks for page markers in format: <!-- Page XXX -->
    Also extracts source information from ### Source sections.

    Args:
        md_path: Path to the Markdown file
        default_source: Override for default source title (use when md_path
            is a temp file and the real filename is known separately)

    Returns:
        List of (page_number, text, source_title) tuples
    """
    md_path = Path(md_path)
    if not md_path.exists():
        raise FileNotFoundError(f"Markdown file not found: {md_path}")

    content = md_path.read_text(encoding="utf-8")

    # Extract source mappings from the document structure
    source_map = _build_source_map(content)

    # Use provided default_source, or derive from filename
    if default_source is None:
        default_source = " ".join(md_path.stem.replace("_", " ").replace("-", " ").split()).title()

    # Look for page markers: <!-- Page 163 -->
    page_pattern = r'<!--\s*Page\s+(\d+)\s*-->'

    # Find all page markers with their positions
    markers = [(m.start(), int(m.group(1))) for m in re.finditer(page_pattern, content)]

    if not markers:
        # Check for transcript timestamps: [HH:MM:SS]
        ts_markers = _find_timestamp_markers(content)
        if ts_markers:
            return _split_by_timestamps(content, ts_markers, default_source)

        # No page markers or timestamps - fall back to section-based splitting
        return _split_by_sections(content, default_source)

    # Split content by page markers
    pages = []
    for i, (pos, page_num) in enumerate(markers):
        # Get text from this marker to the next (or end of file)
        if i + 1 < len(markers):
            next_pos = markers[i + 1][0]
            text = content[pos:next_pos]
        else:
            text = content[pos:]

        # Remove the page marker itself from the text
        text = re.sub(page_pattern, '', text).strip()

        if text:
            # Find the source for this position in the file
            source = _get_source_for_position(pos, source_map, default_source)
            pages.append((page_num, text, source))

    # If first marker isn't at the start, include the preamble
    if markers and markers[0][0] > 0:
        preamble = content[:markers[0][0]].strip()
        # Remove YAML frontmatter from preamble
        preamble = re.sub(r'^---\s*\n.*?\n---\s*\n', '', preamble, flags=re.DOTALL).strip()
        if preamble:
            first_page = markers[0][1]
            page_num = first_page - 1 if first_page > 1 else 1
            source = _get_source_for_position(0, source_map, default_source)
            pages.insert(0, (page_num, preamble, source))

    return pages


def _build_source_map(content: str) -> List[Tuple[int, str]]:
    """
    Build a mapping of character positions to source titles.

    Parses sections like:
        ## Reading 1 — Reading (Course Reader 2025)
        ### Source
        Course Reader 2025, pp. 42-72

    Returns:
        List of (char_position, source_title) tuples, sorted by position
    """
    source_map = []

    # Pattern for ### Source followed by source info on next line
    source_pattern = r'###\s*Source\s*\n+([^\n]+)'

    for match in re.finditer(source_pattern, content, re.IGNORECASE):
        char_pos = match.start()
        source_line = match.group(1).strip()

        # Extract the source title (remove page numbers if present)
        # Handle formats like "Course Reader 2025, pp. 42-72" -> "Course Reader 2025"
        source_title = re.sub(r',?\s*pp?\.?\s*[\d\-\s]+(?:\([^)]+\))?(?:;\s*[\d\-]+)?$', '', source_line).strip()

        # Also remove trailing parenthetical notes like "(through Note 6)"
        source_title = re.sub(r'\s*\([^)]*\)\s*$', '', source_title).strip()

        # If source still looks like just page numbers, use a cleaner extraction
        if not source_title or source_title.startswith('pp'):
            # Try to get just the main source name before any page info
            parts = re.split(r',\s*pp', source_line, maxsplit=1)
            source_title = parts[0].strip()

        if source_title:
            # Clean up source title - remove file extensions
            source_title = re.sub(r'\.(pdf|docx?|md|txt)$', '', source_title, flags=re.IGNORECASE).strip()
            source_map.append((char_pos, source_title))

    return sorted(source_map, key=lambda x: x[0])


def _get_source_for_position(char_pos: int, source_map: List[Tuple[int, str]], default: str) -> str:
    """Find the source title for a given character position."""
    current_source = default
    for pos, source in source_map:
        if pos <= char_pos:
            current_source = source
        else:
            break
    return current_source


def _split_by_sections(content: str, default_source: str) -> List[Tuple[int, str, str]]:
    """Fallback: split by H1/H2 headers if no page markers."""
    # Remove YAML frontmatter
    content = re.sub(r'^---\s*\n.*?\n---\s*\n', '', content, flags=re.DOTALL)

    sections = re.split(r"\n(?=#{1,2}\s)", content)

    result = []
    for i, section in enumerate(sections):
        text = section.strip()
        if text:
            result.append((i + 1, text, default_source))

    if not result and content.strip():
        result.append((1, content.strip(), default_source))

    return result


def _find_timestamp_markers(content: str) -> List[Tuple[int, str]]:
    """
    Find [HH:MM:SS] timestamp markers in transcript content.

    Returns:
        List of (char_position, timestamp_string) tuples, e.g. [(0, "00:07:00"), ...]
    """
    # Match [HH:MM:SS] or [MM:SS] at line starts (with optional leading whitespace)
    pattern = r'^\s*\[(\d{1,2}:\d{2}(?::\d{2})?)\]'
    markers = []
    for m in re.finditer(pattern, content, re.MULTILINE):
        markers.append((m.start(), m.group(1)))
    return markers


def _split_by_timestamps(
    content: str,
    ts_markers: List[Tuple[int, str]],
    default_source: str,
) -> List[Tuple[int, str, str]]:
    """
    Split transcript content by timestamp markers.

    Returns standard 3-tuples (page_num, text, source_title) but also
    embeds timestamp metadata that the chunker can extract. Each section
    gets a sequential page number and a leading <!-- timestamp:HH:MM:SS -->
    comment that downstream code can parse.
    """
    # Remove YAML frontmatter
    content_no_fm = re.sub(r'^---\s*\n.*?\n---\s*\n', '', content, flags=re.DOTALL)
    # Recalculate marker positions in the stripped content
    fm_offset = len(content) - len(content_no_fm)
    adjusted = [(pos - fm_offset, ts) for pos, ts in ts_markers if pos >= fm_offset]

    sections = []
    for i, (pos, ts) in enumerate(adjusted):
        if i + 1 < len(adjusted):
            next_pos = adjusted[i + 1][0]
            text = content_no_fm[pos:next_pos]
        else:
            text = content_no_fm[pos:]

        text = text.strip()
        if text:
            # Embed the timestamp as a parseable comment at the start of the section.
            # The chunker will extract this and propagate it as metadata.
            text = f"<!-- timestamp:{ts} -->\n{text}"
            sections.append((i + 1, text, default_source))

    # Include any preamble before first timestamp
    if adjusted and adjusted[0][0] > 0:
        preamble = content_no_fm[:adjusted[0][0]].strip()
        if preamble:
            # Check if the preamble contains the first timestamp's content
            # (happens when there's whitespace before the first marker)
            ts_in_preamble = re.search(r'\[(\d{1,2}:\d{2}(?::\d{2})?)\]', preamble)
            if ts_in_preamble:
                preamble = f"<!-- timestamp:{ts_in_preamble.group(1)} -->\n{preamble}"
            sections.insert(0, (0, preamble, default_source))

    return sections if sections else [(1, content_no_fm.strip(), default_source)]


def get_markdown_section_count(md_path: str | Path) -> int:
    """Get the total number of pages/sections in a Markdown file."""
    pages = extract_text_from_markdown(md_path)
    if not pages:
        return 0
    # Return the highest page number
    return max(p[0] for p in pages)


def extract_yaml_frontmatter(content: str) -> Dict[str, Any]:
    """
    Extract YAML frontmatter from markdown content.

    Args:
        content: Markdown content that may start with YAML frontmatter

    Returns:
        Dictionary of frontmatter data, empty dict if none found.
        Common fields: date, topic, title, class_number
    """
    # Check if content starts with YAML frontmatter
    if not content.startswith('---'):
        return {}

    # Find the closing ---
    match = re.match(r'^---\s*\n(.*?)\n---\s*\n', content, re.DOTALL)
    if not match:
        return {}

    frontmatter_text = match.group(1)

    try:
        data = yaml.safe_load(frontmatter_text)
        if isinstance(data, dict):
            return data
    except yaml.YAMLError:
        pass

    return {}
