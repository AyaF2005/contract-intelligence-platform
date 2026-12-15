"""Tests for app.services.clause_locations."""

from unittest.mock import patch

from app.services.clause_extraction import ExtractedClause
from app.services.clause_locations import (
    _normalize,
    find_clause_page,
    locate_clauses,
)

# Clause openings long enough to clear the 100-char minimum anchor, so the
# tests exercise real matching rather than a degenerate short string. Written
# with straight quotes / ASCII hyphens, the way an extracted clause arrives.
TERMINATION = (
    "Termination. Either party may terminate this Agreement upon sixty (60) "
    "days prior written notice to the other party, and immediately upon a "
    "material breach that remains uncured for thirty (30) days."
)
CONFIDENTIALITY = (
    "Confidentiality. Each party shall hold in strict confidence all "
    "Confidential Information disclosed by the other party and shall not use "
    "it for any purpose outside the scope of this Agreement."
)

CURLY_QUOTE = "’"
EN_DASH = "–"
NBSP = " "


def _pages(*texts: str) -> list[tuple[int, str]]:
    return [(i, text) for i, text in enumerate(texts, start=1)]


def test_clause_on_first_page():
    pages = _pages(f"1. {TERMINATION}", "Some later page.", "And another.")
    assert find_clause_page(TERMINATION, pages) == 1


def test_clause_on_later_page():
    pages = _pages("Cover page.", "Recitals.", f"7. {TERMINATION}")
    assert find_clause_page(TERMINATION, pages) == 3


def test_page_spanning_clause_returns_starting_page():
    # The clause opens at the foot of page 2 and runs onto page 3.
    head, tail = TERMINATION[:120], TERMINATION[120:]
    pages = _pages("Earlier.", f"Filler text.\n{head}", f"{tail}\nMore filler.")
    assert find_clause_page(TERMINATION, pages) == 2


def test_clause_whose_opening_is_mostly_on_the_next_page_is_still_placed():
    # Only the heading + a few words land on page 2; the rest of the anchor is
    # on page 3, so matching each page alone would miss it entirely.
    head = "Termination. Either party may"
    tail = TERMINATION[len(head) :].lstrip()
    pages = _pages(
        "Cover page.",
        f"...a full page of earlier clauses ending here.\n{head}",
        f"{tail}\nand the next clause continues down page 3.",
    )
    assert find_clause_page(TERMINATION, pages) == 2


def test_heading_at_page_foot_with_a_page_number_between_it_and_the_body():
    # "7. Marks and Other Designations" is the last line of page 8; its body
    # starts on page 9, with the printed page number "8" in between.
    heading = "7. Marks and Other Designations"
    body = "NARA agrees that Dickinson may make reference to NARA in its materials."
    clause = f"{heading}\n{body}"
    pages = _pages(
        "earlier pages",
        f"6. Limitation of Liability ... likelihood of damages.\n{heading}\n8",
        f"{body}\n9",
    )
    assert find_clause_page(clause, pages) == 2


def test_running_footer_between_page_halves_is_stripped():
    heading = "7. Marks and Other Designations"
    body = "NARA agrees that Dickinson may make reference to NARA in its materials."
    clause = f"{heading}\n{body}"
    footer = "Digitization Services Agreement - Confidential"
    pages = _pages(
        f"1. Scope of work and deliverables.\n{footer}",
        f"3. Fees and payment schedule.\n{footer}",
        f"6. Limitation of Liability ... damages.\n{heading}\n{footer}",
        f"{body}\n{footer}",
    )
    assert find_clause_page(clause, pages) == 3


def test_whitespace_differences_still_match():
    spaced = TERMINATION.replace(" ", "  ").replace(". ", ".\n   ")
    pages = _pages("Nothing here.", spaced)
    assert find_clause_page(TERMINATION, pages) == 2


def test_curly_quotes_dashes_and_nbsp_still_match():
    clause = (
        "Term. The initial term is thirty-six (36) months and the parties' "
        "renewal right continues for successive twelve-month terms unless "
        "either party gives notice."
    )
    on_page = (
        clause.replace("-", EN_DASH)
        .replace("'", CURLY_QUOTE)
        .replace(" ", NBSP)
    )
    pages = _pages("Nothing here.", "Still nothing.", on_page)
    assert find_clause_page(clause, pages) == 3


def test_table_of_contents_entry_does_not_win_over_the_real_clause():
    toc = "3. Confidentiality ...... 4\n4. Termination ...... 9\n5. Notices ...... 11"
    body = f"4. {TERMINATION} The foregoing survives termination of this Agreement."
    pages = _pages(toc, "Definitions.", "Payment.", body)
    assert find_clause_page(TERMINATION, pages) == 4


def test_clause_repeated_in_amendment_history_loses_to_the_full_clause():
    # A short recap in the amendment log shares the opening but diverges fast;
    # the real clause continues verbatim for the rest of the sentence.
    recap = f"Amendment 2 revised the opening of: {TERMINATION[:90]} ... see Schedule B."
    body = f"9. {TERMINATION}"
    pages = _pages("History.", recap, "Filler.", body)
    assert find_clause_page(TERMINATION, pages) == 4


def test_unmatched_clause_returns_none():
    pages = _pages("Totally unrelated.", "Nothing about termination at all.")
    assert find_clause_page(TERMINATION, pages) is None


def test_empty_clause_returns_none():
    assert find_clause_page("   ", _pages("anything")) is None


def test_no_pages_returns_none():
    assert find_clause_page(TERMINATION, []) is None


def test_normalize_folds_whitespace_case_and_punctuation():
    raw = f"  The{CURLY_QUOTE}s   QUICK\n\nbrown{EN_DASH}fox "
    assert _normalize(raw) == "the's quick brown-fox"


# --- locate_clauses (thin DB layer) ---------------------------------------


def _clause(text: str) -> ExtractedClause:
    return ExtractedClause(raw_type="X", text=text)


def test_locate_clauses_attaches_page_numbers():
    stored_pages = [
        {"pageNumber": 1, "text": "Cover."},
        {"pageNumber": 2, "text": f"2. {TERMINATION}"},
        {"pageNumber": 3, "text": f"3. {CONFIDENTIALITY}"},
    ]
    with patch(
        "app.services.clause_locations.get_pages_for_version",
        return_value=stored_pages,
    ):
        located = locate_clauses(
            [_clause(TERMINATION), _clause(CONFIDENTIALITY)], "v1", "org1"
        )
    assert [c.page_number for c in located] == [2, 3]


def test_locate_clauses_leaves_none_when_version_has_no_pages():
    with patch(
        "app.services.clause_locations.get_pages_for_version", return_value=[]
    ):
        located = locate_clauses([_clause(TERMINATION)], "v1", "org1")
    assert located[0].page_number is None


def test_locate_clauses_survives_a_page_load_failure():
    with patch(
        "app.services.clause_locations.get_pages_for_version",
        side_effect=RuntimeError("cosmos down"),
    ):
        located = locate_clauses([_clause(TERMINATION)], "v1", "org1")
    assert located[0].page_number is None


def test_locate_clauses_no_clauses_is_a_noop():
    assert locate_clauses([], "v1", "org1") == []
