"""Answering by counting the contracts rather than by searching them (Task 2204)."""

import json
from datetime import datetime, timezone

import pytest

from app.documents.enums import ProcessingStatus
from app.services import portfolio
from app.services.portfolio import PortfolioSubject

ORG = "00000000-0000-0000-0000-000000000001"


def an_org(*contracts):
    """get_contracts_with_current_versions for a made-up organization."""
    rows = [c for c, _ in contracts]
    current = {c["id"]: v for c, v in contracts}
    return lambda org: (rows, current)


def a_contract(contract_id, name, version_id, status=ProcessingStatus.DONE, **version):
    return (
        {"id": contract_id, "name": name},
        {"id": version_id, "processingStatus": status.value, **version},
    )


@pytest.fixture
def sorted_as(monkeypatch):
    """Fixes what the classifier decides the question is counting."""

    def use(subject):
        monkeypatch.setattr(portfolio, "classify", lambda question: subject)

    return use


def rows_given(prompt):
    """The rows out of the prompt, wherever in it they sit."""
    start = prompt.index("[")
    return json.loads(prompt[start : prompt.rindex("]") + 1])


@pytest.fixture
def written(monkeypatch):
    """Captures what the write-up was given, and returns a fixed answer."""
    seen = {}

    def capture(prompt, system=None):
        seen["prompt"] = prompt
        seen["system"] = system
        return json.dumps({"answer": "An answer."})

    monkeypatch.setattr(portfolio, "get_completion", capture)
    return seen


# --- when counting is the wrong tool ------------------------------------------


def test_an_ordinary_question_is_left_to_retrieval(sorted_as, monkeypatch):
    sorted_as(PortfolioSubject.NONE)
    monkeypatch.setattr(
        portfolio, "gather", lambda org, subject: pytest.fail("should not have counted")
    )

    assert portfolio.answer_across_contracts(ORG, "what does clause 4 say?") is None


def test_a_question_that_cannot_be_sorted_is_left_to_retrieval(monkeypatch):
    def explode(prompt, system=None):
        raise RuntimeError("the model would not answer")

    monkeypatch.setattr(portfolio, "get_completion", explode)

    assert portfolio.classify("anything") is PortfolioSubject.NONE


def test_a_reply_that_will_not_parse_is_left_to_retrieval(monkeypatch):
    monkeypatch.setattr(portfolio, "get_completion", lambda prompt, system=None: "not json")

    assert portfolio.classify("anything") is PortfolioSubject.NONE


def test_a_failure_while_counting_is_left_to_retrieval(sorted_as, monkeypatch):
    sorted_as(PortfolioSubject.RISKS)

    def explode(org, subject):
        raise RuntimeError("Cosmos is away")

    monkeypatch.setattr(portfolio, "gather", explode)

    assert portfolio.answer_across_contracts(ORG, "where are the risks?") is None


def test_an_unreachable_model_is_left_to_retrieval(sorted_as, monkeypatch):
    sorted_as(PortfolioSubject.RISKS)
    monkeypatch.setattr(portfolio, "gather", lambda org, subject: ([], 0))
    monkeypatch.setattr(portfolio, "write_answer", lambda q, subject, rows, counted: None)

    assert portfolio.answer_across_contracts(ORG, "where are the risks?") is None


# --- what gets counted --------------------------------------------------------


def test_deadlines_are_counted_across_every_contract(sorted_as, written, monkeypatch):
    sorted_as(PortfolioSubject.DEADLINES)
    monkeypatch.setattr(
        portfolio,
        "get_contracts_with_current_versions",
        an_org(a_contract("c1", "Acme MSA", "v1"), a_contract("c2", "Vendor NDA", "v2")),
    )
    monkeypatch.setattr(
        portfolio,
        "get_upcoming_deadlines",
        lambda org: [
            {
                "contract_name": "Acme MSA",
                "date_type": "renewal",
                "date": datetime(2026, 10, 1, tzinfo=timezone.utc),
                "urgency": "later",
            }
        ],
    )

    answered = portfolio.answer_across_contracts(ORG, "what renews next?")

    assert answered.subject is PortfolioSubject.DEADLINES
    assert answered.contracts_counted == 2
    assert "Acme MSA" in written["prompt"]
    assert "2026-10-01" in written["prompt"]


def test_risks_are_counted_most_severe_first(sorted_as, written, monkeypatch):
    sorted_as(PortfolioSubject.RISKS)
    monkeypatch.setattr(
        portfolio,
        "get_contracts_with_current_versions",
        an_org(a_contract("c1", "Acme MSA", "v1", currentRiskRunId="run-1")),
    )
    monkeypatch.setattr(
        portfolio,
        "get_risk_findings_for_runs",
        lambda org, runs: [
            {"runId": "run-1", "severity": "low", "category": "Notices", "findingType": "risky_language"},
            {"runId": "run-1", "severity": "high", "category": "Liability", "findingType": "risky_language"},
        ],
    )

    portfolio.answer_across_contracts(ORG, "where are the worst risks?")

    rows = rows_given(written["prompt"])
    assert [row["severity"] for row in rows] == ["high", "low"]
    assert rows[0]["contract"] == "Acme MSA"


def test_clauses_are_counted_by_category_per_contract(sorted_as, written, monkeypatch):
    sorted_as(PortfolioSubject.CLAUSES)
    monkeypatch.setattr(
        portfolio,
        "get_contracts_with_current_versions",
        an_org(a_contract("c1", "Acme MSA", "v1", currentClauseRunId="run-1")),
    )
    monkeypatch.setattr(
        portfolio,
        "get_clauses_for_runs",
        lambda org, runs: [
            {"versionId": "v1", "category": "Confidentiality", "rawType": "3."},
            {"versionId": "v1", "category": "Confidentiality", "rawType": "4."},
            {"versionId": "v1", "category": "Governing Law", "rawType": "9."},
        ],
    )

    portfolio.answer_across_contracts(ORG, "which contracts have confidentiality clauses?")

    rows = rows_given(written["prompt"])
    assert {"contract": "Acme MSA", "category": "Confidentiality", "clauses": 2} in rows
    assert {"contract": "Acme MSA", "category": "Governing Law", "clauses": 1} in rows


def test_a_contract_still_processing_is_not_counted(sorted_as, written, monkeypatch):
    sorted_as(PortfolioSubject.RISKS)
    monkeypatch.setattr(
        portfolio,
        "get_contracts_with_current_versions",
        an_org(
            a_contract("c1", "Ready", "v1", currentRiskRunId="run-1"),
            a_contract("c2", "Still going", "v2", ProcessingStatus.EXTRACTING),
        ),
    )
    seen = {}
    monkeypatch.setattr(
        portfolio,
        "get_risk_findings_for_runs",
        lambda org, runs: seen.update(runs=list(runs)) or [],
    )

    answered = portfolio.answer_across_contracts(ORG, "where are the risks?")

    assert answered.contracts_counted == 1
    assert seen["runs"] == ["run-1"]


# --- how the write-up is asked for --------------------------------------------


def test_the_model_is_told_the_rows_are_all_there_is(sorted_as, written, monkeypatch):
    sorted_as(PortfolioSubject.DEADLINES)
    monkeypatch.setattr(portfolio, "get_contracts_with_current_versions", an_org())
    monkeypatch.setattr(portfolio, "get_upcoming_deadlines", lambda org: [])

    portfolio.answer_across_contracts(ORG, "what renews next?")

    system = written["system"].lower()
    assert "answer only from them" in system
    assert "never add a contract" in system


def test_nothing_found_is_still_answered(sorted_as, written, monkeypatch):
    sorted_as(PortfolioSubject.DEADLINES)
    monkeypatch.setattr(portfolio, "get_contracts_with_current_versions", an_org())
    monkeypatch.setattr(portfolio, "get_upcoming_deadlines", lambda org: [])

    answered = portfolio.answer_across_contracts(ORG, "what renews next?")

    assert answered.answer == "An answer."
    assert answered.contracts_counted == 0
