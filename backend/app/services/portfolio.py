"""
Answers questions about the contracts as a set rather than about what one says.

"Which contracts renew soonest" and "where are the high risks" are counting
questions. Retrieval answers them badly: it returns the passages closest to the
wording of the question, so an answer is drawn from whichever contracts happen
to phrase things that way and reads as though it covered them all.

The dates, risks and clauses behind these answers are already extracted from
every contract during processing, so they are counted rather than searched.
What the model receives is the counted rows, and it writes them up; it is never
asked to remember or infer which contracts exist.
"""

import enum
import json
import logging
from typing import Any

from pydantic import BaseModel

from app.core.openai_client import get_completion
from app.data_access.clauses import get_clauses_for_runs
from app.data_access.contracts import get_contracts_with_current_versions
from app.data_access.risk_findings import get_risk_findings_for_runs
from app.documents.enums import ProcessingStatus
from app.services.deadlines import get_upcoming_deadlines

logger = logging.getLogger(__name__)

# enough to answer from without a prompt that costs more than the answer
MAX_ROWS = 60


class PortfolioSubject(str, enum.Enum):
    """What a question is counting, or that it is not counting anything.

    ``NONE`` is the common case: an ordinary question about what a contract says,
    which retrieval answers far better than a count does.
    """

    DEADLINES = "deadlines"
    RISKS = "risks"
    CLAUSES = "clauses"
    NONE = "none"


class Subject(BaseModel):
    subject: PortfolioSubject


class PortfolioAnswer(BaseModel):
    """An answer counted from stored data, with what it was counted from."""

    subject: PortfolioSubject
    answer: str
    contracts_counted: int


SUBJECT_PROMPT = """You sort a question into what it would have to count to be answered.

- "deadlines" -- it asks about dates across contracts: what expires, renews, needs notice, comes
  first, is overdue, or how long is left.
- "risks" -- it asks about risks across contracts: which carry them, how severe, how many, which
  is riskiest.
- "clauses" -- it asks about clauses across contracts: which contain or lack a kind of clause,
  how many clauses each has, which has the most.
- "none" -- anything else, including any question about what one contract says. This is the usual
  answer. Choose it whenever the question could be answered by reading a contract rather than by
  counting across all of them.

Return only valid JSON in this exact structure:

{"subject": "none"}"""

ANSWER_PROMPT = """You answer a question from rows counted out of the reader's contracts.

The rows are the whole of what was counted, not a sample. Answer only from them.

- Lead with the answer. Name contracts and dates plainly.
- Say how many contracts were checked, which is given below and is not the same as how many
  appear in the rows: a contract with nothing to report has no row.
- Where the rows are empty, say nothing was found rather than guessing why.
- Never add a contract, date, risk or clause that is not in the rows.
- No preamble, no restating the question, no sign-off.

Return only valid JSON in this exact structure:

{"answer": "..."}"""


def answer_across_contracts(organization_id: str, question: str) -> PortfolioAnswer | None:
    """
    The question answered by counting, or None if counting is the wrong tool.

    None is not a failure: it means the caller should retrieve and answer from
    passages as it always has.
    """
    subject = classify(question)
    if subject is PortfolioSubject.NONE:
        return None

    try:
        rows, counted = gather(organization_id, subject)
    except Exception:
        logger.exception("could not count the contracts for a %s question", subject.value)
        return None

    written = write_answer(question, subject, rows, counted)
    if written is None:
        return None

    return PortfolioAnswer(subject=subject, answer=written, contracts_counted=counted)


def classify(question: str) -> PortfolioSubject:
    """What the question would have to count. NONE whenever that is unclear."""
    try:
        raw = get_completion(f"Question: {question}", SUBJECT_PROMPT)
        return Subject.model_validate_json(raw.strip()).subject
    except Exception:
        # an unclassifiable question is an ordinary one, and retrieval answers
        # those well, so this never costs the reader an answer
        logger.exception("could not sort the question, treating it as an ordinary one")
        return PortfolioSubject.NONE


def gather(organization_id: str, subject: PortfolioSubject) -> tuple[list[dict[str, Any]], int]:
    """The rows to answer from, and how many contracts they were counted over."""
    contracts, current = get_contracts_with_current_versions(organization_id)
    processed = {
        contract["id"]: current[contract["id"]]
        for contract in contracts
        if contract["id"] in current
        and current[contract["id"]].get("processingStatus") == ProcessingStatus.DONE.value
    }
    names = {contract["id"]: contract["name"] for contract in contracts}

    if subject is PortfolioSubject.DEADLINES:
        return deadline_rows(organization_id), len(processed)
    if subject is PortfolioSubject.RISKS:
        return risk_rows(organization_id, processed, names), len(processed)
    return clause_rows(organization_id, processed, names), len(processed)


def deadline_rows(organization_id: str) -> list[dict[str, Any]]:
    """Every upcoming date across the organization, soonest first."""
    deadlines = get_upcoming_deadlines(organization_id)
    return [
        {
            "contract": deadline["contract_name"],
            "date_type": deadline["date_type"],
            "date": deadline["date"].date().isoformat(),
            "urgency": deadline["urgency"],
        }
        for deadline in deadlines[:MAX_ROWS]
    ]


def risk_rows(
    organization_id: str, processed: dict[str, dict], names: dict[str, str]
) -> list[dict[str, Any]]:
    """Every open risk finding across the organization, most severe first."""
    runs = {
        version["currentRiskRunId"]: names.get(contract_id, "")
        for contract_id, version in processed.items()
        if version.get("currentRiskRunId")
    }
    findings = get_risk_findings_for_runs(organization_id, list(runs))

    order = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda finding: order.get(finding.get("severity"), 3))
    return [
        {
            "contract": runs.get(finding.get("runId"), ""),
            "severity": finding.get("severity"),
            "category": finding.get("category"),
            "finding_type": finding.get("findingType"),
        }
        for finding in findings[:MAX_ROWS]
    ]


def clause_rows(
    organization_id: str, processed: dict[str, dict], names: dict[str, str]
) -> list[dict[str, Any]]:
    """Which categories of clause each contract holds, and how many of each."""
    runs = {
        version["currentClauseRunId"]: version["id"]
        for version in processed.values()
        if version.get("currentClauseRunId")
    }
    version_to_name = {
        version["id"]: names.get(contract_id, "")
        for contract_id, version in processed.items()
    }
    clauses = get_clauses_for_runs(organization_id, list(runs))

    held: dict[tuple[str, str], int] = {}
    for clause in clauses:
        contract = version_to_name.get(clause.get("versionId"), "")
        category = clause.get("category") or clause.get("rawType") or "Other"
        held[(contract, category)] = held.get((contract, category), 0) + 1

    return [
        {"contract": contract, "category": category, "clauses": count}
        for (contract, category), count in sorted(held.items())
    ][:MAX_ROWS]


def write_answer(
    question: str, subject: PortfolioSubject, rows: list[dict[str, Any]], counted: int
) -> str | None:
    """The model's write-up of the rows, or None if it could not be reached."""
    prompt = (
        f"Contracts checked: {counted}\n\n"
        f"Rows found across them ({subject.value}):\n\n"
        f"{json.dumps(rows, indent=1)}\n\n"
        f"Question: {question}"
    )
    try:
        raw = get_completion(prompt, ANSWER_PROMPT)
        return json.loads(raw.strip())["answer"]
    except Exception:
        logger.exception("could not write up the counted rows")
        return None
