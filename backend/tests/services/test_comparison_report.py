from datetime import datetime, timezone

from app.documents.shapes import ClauseDocument
from app.services import comparison
from app.services.comparison import ClausePair
from app.services.comparison_report import (
    NO_CLAUSE,
    NO_SUMMARY,
    build_report,
    report_filename,
)

ORG = "00000000-0000-0000-0000-000000000001"
LEFT = "Nexa Services Agreement"
RIGHT = "Orion Services Agreement"


def clause(text, label="Termination", version_id="v1"):
    return ClauseDocument(
        id=f"{version_id}-clause",
        organization_id=ORG,
        version_id=version_id,
        run_id=f"{version_id}-run",
        clause_order=0,
        raw_type=label,
        text=text,
    )


def compared(left_text=None, right_text=None, label="Termination"):
    left = clause(left_text, label, "v1") if left_text is not None else None
    right = clause(right_text, label, "v2") if right_text is not None else None
    return comparison.compare_pair(ClausePair(label=label, left=left, right=right))


def a_report(clauses=None, change_summary="Notice is shorter in Orion."):
    clauses = [compared("Thirty days notice.", "Seven days notice.")] if clauses is None else clauses
    return build_report(LEFT, RIGHT, clauses, change_summary)


def test_both_contracts_are_named_in_the_report():
    report = a_report()

    assert LEFT in report
    assert RIGHT in report


def test_the_summary_is_in_the_report():
    assert "Notice is shorter in Orion." in a_report()


def test_a_report_without_a_summary_says_so():
    report = a_report(change_summary=None)

    assert NO_SUMMARY in report


def test_both_wordings_are_in_the_report():
    report = a_report()

    assert "Thirty days notice." in report
    assert "Seven days notice." in report


def test_a_clause_only_one_contract_has_is_marked_in_the_report():
    report = a_report([compared(left_text="Only the first has this.")])

    assert NO_CLAUSE in report
    assert "Only the first has this." in report


def test_every_outcome_is_counted_in_the_report():
    report = a_report([
        compared("same", "same"),
        compared("thirty days", "seven days"),
        compared(left_text="dropped"),
        compared(right_text="new"),
    ])

    for word in ("same", "changed", "only in the first", "only in the second"):
        assert word in report.lower()


def test_a_comparison_with_no_clauses_still_makes_a_report():
    report = a_report([], change_summary=None)

    assert "Neither contract has any clauses to compare." in report


def test_contract_wording_cannot_inject_markup():
    # the text comes from a PDF somebody uploaded, so it is never trusted
    report = a_report([compared("<script>alert('x')</script>", "safe wording")])

    assert "<script>" not in report
    assert "&lt;script&gt;" in report


def test_the_summary_cannot_inject_markup():
    report = a_report(change_summary="<img src=x onerror=alert(1)>")

    assert "<img src=x" not in report
    assert "&lt;img" in report


def test_a_contract_name_cannot_inject_markup():
    report = build_report("<b>bold</b>", RIGHT, [compared("a", "b")], None)

    assert "<b>bold</b>" not in report
    assert "&lt;b&gt;bold&lt;/b&gt;" in report


def test_the_report_stands_on_its_own():
    report = a_report()

    # no stylesheet or script to fetch, so it opens anywhere
    assert report.startswith("<!doctype html>")
    assert "<style>" in report
    assert "http://" not in report


def test_the_report_says_when_it_was_made():
    report = build_report(
        LEFT, RIGHT, [compared("a", "b")], None,
        generated_at=datetime(2026, 8, 31, 14, 30, tzinfo=timezone.utc),
    )

    assert "31 August 2026" in report


def test_the_file_is_named_after_both_contracts():
    filename = report_filename(LEFT, RIGHT)

    assert filename == "comparison-nexa-services-agreement-vs-orion-services-agreement.html"


def test_an_awkward_contract_name_still_makes_a_safe_filename():
    name = 'Contract "2024" / final (v2)!'

    filename = report_filename(name, RIGHT)

    assert filename.endswith(".html")
    assert all(character not in filename for character in '"/\\()!')
