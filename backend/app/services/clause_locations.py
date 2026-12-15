"""
Resolves which page of the source PDF each extracted clause starts on
(US 201 / Task 1842).

Deliberately separate from clause extraction: extraction decides *what* the
clauses are, this decides *where* they came from. A later story can add
bounding boxes for in-page highlighting here without touching the extraction
flow.

Strategy -- deterministic, no model call. The extraction prompt makes the
model copy clause text verbatim, so the opening of a clause is a reliable
anchor into the page it sits on:

1. Strip page furniture (page numbers, and headers/footers that repeat across
   many pages), normalise every page's text and the clause the same way
   (unicode, quotes and dashes folded, whitespace collapsed, lower-cased),
   then join the pages into one string, remembering where each page starts.
   Matching the whole document rather than each page in isolation is what
   lets a clause whose opening straddles a page break still be found and
   mapped back to the page it starts on.
2. Try the clause's first 200 normalised characters as an anchor; if it isn't
   found, fall back to 150, 100, then 70. Shorter anchors tolerate a clause
   whose opening is nearly all on the next page, or small extraction drift.
3. One occurrence -> the page that offset falls on. Several (a table of
   contents entry, an amendment-history recap, a genuine duplicate) -> the
   occurrence where the most of the clause keeps matching past the anchor
   wins; a TOC line diverges within a few characters, the real clause runs on
   for paragraphs. Ties break to the earliest occurrence.
4. No anchor is found -> None. The clause is still stored, just without a page
   link, and the UI omits its "view page" action.

``find_clause_page`` is pure and DB-free so the normalisation, TOC,
page-spanning and unmatched cases test with plain string literals.
``locate_clauses`` is the thin layer that loads the pages and calls it.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections import Counter
from dataclasses import replace
from typing import TYPE_CHECKING

from app.data_access.pages import get_pages_for_version

if TYPE_CHECKING:
    from app.services.clause_extraction import ExtractedClause

logger = logging.getLogger(__name__)

# Longest first: a longer anchor is less likely to collide with a heading that
# recurs (a TOC entry, a cross-reference). Each fallback trades specificity for
# tolerance of a clause that is nearly all on the next page, or minor drift.
_ANCHOR_LENGTHS = (200, 150, 100, 70)

# Fold the punctuation a PDF text layer and the model disagree on most often,
# so "’" vs "'" or an en-dash vs a hyphen never breaks a match.
_PUNCTUATION_FOLD = str.maketrans(
    {
        "‘": "'",
        "’": "'",
        "‚": "'",
        "‛": "'",
        "“": '"',
        "”": '"',
        "„": '"',
        "‟": '"',
        "–": "-",
        "—": "-",
        "―": "-",
        " ": " ",
    }
)

_WHITESPACE = re.compile(r"\s+")

# A line that is nothing but a page number -- "8", "Page 8", "- 8 -", "8 of 20".
_PAGE_NUMBER_LINE = re.compile(
    r"^\s*(?:page\s+)?[-–—]?\s*\d+\s*(?:of\s+\d+)?\s*[-–—]?\s*$",
    re.IGNORECASE,
)

# A repeated header/footer longer than this is unlikely to be furniture, so it
# is left in place rather than risk cutting real clause text.
_MAX_FURNITURE_LINE = 200


def _normalize(text: str) -> str:
    """Whitespace-, case- and punctuation-insensitive form of ``text``."""
    text = unicodedata.normalize("NFKC", text)
    text = text.translate(_PUNCTUATION_FOLD)
    text = _WHITESPACE.sub(" ", text)
    return text.strip().lower()


def _repeated_furniture(pages_lines: list[list[str]]) -> set[str]:
    """Short lines that recur across many pages -- a running header or footer.

    Counted once per page (a header appears once a page), and only lines that
    show up on at least half the pages, minimum three, so a phrase that just
    happens to repeat in two clauses is never mistaken for furniture.
    """
    if len(pages_lines) < 3:
        return set()

    counts: Counter[str] = Counter()
    for lines in pages_lines:
        seen = {
            line.strip()
            for line in lines
            if line.strip() and len(line.strip()) <= _MAX_FURNITURE_LINE
        }
        counts.update(seen)

    threshold = max(3, len(pages_lines) // 2)
    return {line for line, count in counts.items() if count >= threshold}


def _clean_pages(page_texts: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Drop page numbers and repeated headers/footers from each page's text."""
    pages_lines = [(number, text.splitlines()) for number, text in page_texts]
    furniture = _repeated_furniture([lines for _, lines in pages_lines])

    cleaned: list[tuple[int, str]] = []
    for number, lines in pages_lines:
        kept = [
            line
            for line in lines
            if not _PAGE_NUMBER_LINE.match(line) and line.strip() not in furniture
        ]
        cleaned.append((number, "\n".join(kept)))
    return cleaned


def _join_pages(page_texts: list[tuple[int, str]]) -> tuple[str, list[tuple[int, int]]]:
    """One normalised string of every page in order, plus ``(offset, page)``
    boundary markers so a match position maps back to the page it starts on.

    Pages are joined with a single space -- the same collapsed separator
    ``_normalize`` leaves between words -- so a clause whose opening straddles a
    page break reads continuously here.
    """
    parts: list[str] = []
    boundaries: list[tuple[int, int]] = []
    cursor = 0
    for page_number, text in page_texts:
        normalized = _normalize(text)
        boundaries.append((cursor, page_number))
        parts.append(normalized)
        cursor += len(normalized) + 1  # + 1 for the joining space
    return " ".join(parts), boundaries


def _page_at(boundaries: list[tuple[int, int]], offset: int) -> int:
    """The page whose text contains ``offset`` in the joined document."""
    page = boundaries[0][1]
    for start, page_number in boundaries:
        if start > offset:
            break
        page = page_number
    return page


def _all_indices(haystack: str, needle: str) -> list[int]:
    indices: list[int] = []
    start = haystack.find(needle)
    while start != -1:
        indices.append(start)
        start = haystack.find(needle, start + 1)
    return indices


def _match_run(document: str, start: int, normalized_clause: str) -> int:
    """How many leading characters of the clause keep matching from ``start``.

    A TOC line diverges within a few characters of the heading; the real clause
    runs on for paragraphs. ``strict=False`` -- the clause running past the end
    of the document is the page-spanning case, not a mismatch.
    """
    length = 0
    for clause_char, doc_char in zip(
        normalized_clause, document[start:], strict=False
    ):
        if clause_char != doc_char:
            break
        length += 1
    return length


def find_clause_page(
    clause_text: str,
    page_texts: list[tuple[int, str]],
) -> int | None:
    """The 1-based page ``clause_text`` starts on, or None if it can't be placed.

    ``page_texts`` is ``[(page_number, text)]`` in document order. Pure: no
    storage, no model.
    """
    normalized_clause = _normalize(clause_text)
    if not normalized_clause:
        return None

    document, boundaries = _join_pages(_clean_pages(page_texts))
    if not document:
        return None

    tried: set[str] = set()
    for anchor_length in _ANCHOR_LENGTHS:
        anchor = normalized_clause[:anchor_length]
        if anchor in tried:
            continue
        tried.add(anchor)

        positions = _all_indices(document, anchor)
        if not positions:
            continue
        if len(positions) == 1:
            return _page_at(boundaries, positions[0])

        # Several occurrences carry the opening; keep the one the clause
        # continues on the longest, and the earliest of those on a tie.
        best = max(
            positions,
            key=lambda position: _match_run(document, position, normalized_clause),
        )
        return _page_at(boundaries, best)

    return None


def locate_clauses(
    clauses: list[ExtractedClause],
    version_id: str,
    organization_id: str,
) -> list[ExtractedClause]:
    """Attach ``page_number`` to each clause from the version's stored pages.

    Never raises: a page-load failure or a version with no stored pages (an
    older contract processed before page storage) leaves every clause's
    ``page_number`` as None rather than failing the extraction run.
    """
    if not clauses:
        return clauses

    try:
        pages = get_pages_for_version(organization_id, version_id)
    except Exception:
        logger.warning(
            "could not load pages for version %s; clauses left without a page",
            version_id,
            exc_info=True,
        )
        return clauses

    page_texts = [(page["pageNumber"], page.get("text") or "") for page in pages]
    if not page_texts:
        logger.info(
            "version %s has no stored pages; clauses left without a page",
            version_id,
        )
        return clauses

    return [
        replace(clause, page_number=find_clause_page(clause.text, page_texts))
        for clause in clauses
    ]
