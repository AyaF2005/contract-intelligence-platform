"""
Maps each extracted clause to exactly one canonical ``ClauseCategory`` (US 200).

Hybrid strategy:

1. A small deterministic table resolves labels that are already a canonical
   name ("Termination", "Confidentiality", ...). This is a cost saver for the
   obvious cases, deliberately not a synonym dictionary.
2. Every clause it does not resolve is sent to the model in a single batched
   call, using both the clause's ``raw_type`` and its text. A batch response
   that cannot be used -- a call error, non-JSON, no ``assignments`` list, or
   one that does not cover every sent index exactly once -- is retried once
   with a stricter instruction before the batch is given up on.

Every result is validated strictly against ``ClauseCategory`` -- a small,
conservative alias table first rewrites equivalent wording the model sometimes
returns ("Choice of Law" -> "Governing Law") to the exact value, but never
guesses at an approximate meaning. Anything still uncertain -- an unknown label,
a missing entry, a parse failure, a model error -- resolves to
``ClauseCategory.OTHER``. ``categorize_clauses`` also returns a
``CategorizationStatus``: ``FAILED`` when the batch could not be understood even
after the retry, so the caller can tell a real ``OTHER`` from a categorization
it never got (US 203 must not treat a failed batch as "clause not present").

This module never raises for a model or parsing problem. Clause extraction must
succeed even when categorization cannot (see ``extract_and_save_clauses``).
"""

from __future__ import annotations

import json
import logging
import re
from collections import Counter
from typing import TYPE_CHECKING, NamedTuple

from pydantic import ValidationError

from app.core.openai_client import get_completion
from app.documents.enums import CategorizationStatus, ClauseCategory
from app.schemas.clause_categorization import ClauseCategoryAssignment

if TYPE_CHECKING:
    from app.services.clause_extraction import ExtractedClause

logger = logging.getLogger(__name__)


_TEXT_EXCERPT_CHARS = 1500

# words that say nothing about which category a label belongs to
_NOISE_WORDS = frozenset(
    {"a", "and", "clause", "clauses", "of", "or", "provision", "provisions", "section", "the"}
)


def normalize_label(raw_type: str) -> str:
    """Lower-case, keep only letters, drop noise words. Matching aid only."""
    words = re.findall(r"[a-z]+", raw_type.lower())
    return " ".join(word for word in words if word not in _NOISE_WORDS)


# Small deterministic map for obvious labels; keys are normalized before matching.
_DETERMINISTIC_SOURCE: dict[str, ClauseCategory] = {
    "termination": ClauseCategory.TERMINATION,
    "confidentiality": ClauseCategory.CONFIDENTIALITY,
    "indemnification": ClauseCategory.INDEMNIFICATION,
    "indemnity": ClauseCategory.INDEMNIFICATION,
    "governing law": ClauseCategory.GOVERNING_LAW,
    "liability": ClauseCategory.LIABILITY,
    "limitation of liability": ClauseCategory.LIABILITY,
    "payment": ClauseCategory.PAYMENT_TERMS,
    "payment terms": ClauseCategory.PAYMENT_TERMS,
    "dispute resolution": ClauseCategory.DISPUTE_RESOLUTION,
    "force majeure": ClauseCategory.FORCE_MAJEURE,
    "intellectual property": ClauseCategory.INTELLECTUAL_PROPERTY,
    "assignment": ClauseCategory.ASSIGNMENT,
    "warranty": ClauseCategory.WARRANTY,
    "warranties": ClauseCategory.WARRANTY,
    "compliance": ClauseCategory.COMPLIANCE,
    "data protection": ClauseCategory.DATA_PROTECTION,
    "insurance": ClauseCategory.INSURANCE,
    "audit": ClauseCategory.AUDIT_RIGHTS,
    "audit rights": ClauseCategory.AUDIT_RIGHTS,
    "renewal": ClauseCategory.RENEWAL,
    "notices": ClauseCategory.NOTICES,
    "amendment": ClauseCategory.AMENDMENTS,
    "amendments": ClauseCategory.AMENDMENTS,
    "probation": ClauseCategory.EMPLOYMENT_TERMS,
    "probation period": ClauseCategory.EMPLOYMENT_TERMS,
    "working hours": ClauseCategory.EMPLOYMENT_TERMS,
    "meal break": ClauseCategory.EMPLOYMENT_TERMS,
    "rest days": ClauseCategory.EMPLOYMENT_TERMS,
    "wages": ClauseCategory.COMPENSATION,
    "overtime pay": ClauseCategory.COMPENSATION,
    "overtime compensation": ClauseCategory.COMPENSATION,
    "provident fund": ClauseCategory.COMPENSATION,
    "holidays": ClauseCategory.LEAVE,
    "annual leave": ClauseCategory.LEAVE,
    "maternity leave": ClauseCategory.LEAVE,
    "paternity leave": ClauseCategory.LEAVE,
    "sickness allowance": ClauseCategory.LEAVE,
    "sick leave": ClauseCategory.LEAVE,
}

_DETERMINISTIC: dict[str, ClauseCategory] = {
    normalize_label(key): value for key, value in _DETERMINISTIC_SOURCE.items()
}


# Labels the model sometimes returns *as its chosen category* that mean an
# existing ClauseCategory but are not its exact value. This is string
# normalization, never a semantic guess: every entry is equivalent wording for
# one taxonomy concept, justified by the fixture corpus. A wrong forced category
# is worse than OTHER, so borderline mappings (e.g. "Privacy" -> Data Protection)
# are deliberately excluded until evidence shows they are interchangeable.
# Keys are normalize_label()-normalized before matching, like _DETERMINISTIC.
_CATEGORY_ALIAS_SOURCE: dict[str, ClauseCategory] = {
    "choice of law": ClauseCategory.GOVERNING_LAW,
    "law and jurisdiction": ClauseCategory.GOVERNING_LAW,
    "governing law and jurisdiction": ClauseCategory.GOVERNING_LAW,
    "confidential information": ClauseCategory.CONFIDENTIALITY,
}

_CATEGORY_ALIAS: dict[str, ClauseCategory] = {
    normalize_label(key): value for key, value in _CATEGORY_ALIAS_SOURCE.items()
}

_CANONICAL_LIST = ", ".join(category.value for category in ClauseCategory)

SYSTEM_PROMPT = (
    "You are a contracts analyst. You assign each clause to exactly one "
    "category from this fixed list:\n"
    f"{_CANONICAL_LIST}.\n"
    "Use the clause's own label and its text together, and pick the single "
    "best fit. Guidance:\n"
    "- Choice-of-law language is Governing Law; where or how disputes are "
    "heard is Dispute Resolution.\n"
    "- Personal-data language is Data Protection rather than Compliance.\n"
    "- Trademark, logo, service mark, seal, or name/branding usage is "
    "Intellectual Property.\n"
    "- Limiting, excluding or capping damages or liability is Liability.\n"
    "- Employment engagement terms (start date, probation, job title, place "
    "of work, working hours, breaks, rest days) are Employment Terms; wages, "
    "allowances, bonuses, overtime pay and pension or provident-fund "
    "contributions are Compensation; holiday, annual, sick, maternity and "
    "paternity leave are Leave.\n"
    "- No-partnership, no-agency, independent-contractor or 'relationship of "
    "the parties' statements are Other.\n"
    "Prefer Other over a weak or partial match: only assign a named category "
    "when the clause is clearly about that topic. Never answer with a "
    "category that is not on the list."
)


class CategorizationResult(NamedTuple):
    """One canonical category per input clause, plus whether the batch succeeded.

    ``categories`` is always the same length and order as the input, so no
    clause is ever dropped. ``status`` is ``FAILED`` only when the model batch
    could not be categorized at all; the caller still gets ``OTHER`` for those
    clauses but must not read that as a real "no such clause" signal (US 203).
    """

    categories: list[ClauseCategory]
    status: CategorizationStatus


def deterministic_category(raw_type: str) -> ClauseCategory | None:
    """The category for a label that is already canonical, else None."""
    return _DETERMINISTIC.get(normalize_label(raw_type))


def categorize_clauses(clauses: list[ExtractedClause]) -> CategorizationResult:
    """One canonical category per clause, in the same order as the input.

    Pure apart from the model call. Deterministic hits skip the model; the rest
    go in one batched call. Any uncertainty -- and any model or parsing failure
    -- resolves to ``ClauseCategory.OTHER`` rather than raising. When the batch
    call itself could not be understood, ``status`` is ``FAILED`` so the caller
    can tell a real ``OTHER`` from a categorization it never actually got.
    """
    if not clauses:
        return CategorizationResult([], CategorizationStatus.SUCCESS)

    resolved: list[ClauseCategory | None] = [
        deterministic_category(clause.raw_type) for clause in clauses
    ]

    status = CategorizationStatus.SUCCESS
    unresolved = [index for index, category in enumerate(resolved) if category is None]
    if unresolved:
        from_model, status = _categorize_with_model(
            [(index, clauses[index]) for index in unresolved]
        )
        for index in unresolved:
            resolved[index] = from_model.get(index, ClauseCategory.OTHER)

    return CategorizationResult(
        [category or ClauseCategory.OTHER for category in resolved], status
    )


_STRICT_RETRY_SUFFIX = (
    "\n\nYour previous response could not be used. Reply with EXACTLY one JSON "
    'object of the form {"assignments": [{"index": <int>, "category": "<one '
    'category from the list>"}]}. No prose, no explanation, no markdown code '
    "fence, no top-level array -- just the object."
)


def _categorize_with_model(
    items: list[tuple[int, ExtractedClause]],
) -> tuple[dict[int, ClauseCategory], CategorizationStatus]:
    """``({clause_index: category}, status)`` for the clauses sent to the model.

    The model is shown **contiguous positions 0..k-1**, not the real clause
    indices: a deterministic hit in the middle would otherwise leave a gap
    (...5, 7...) that the model pattern-completes, and the coverage check would
    then reject the whole batch for an "unexpected" index. Positions are mapped
    back to real clause indices here.

    Never raises: when neither the first response nor the one retry can be used
    -- unparseable, or not covering every position exactly once -- returns
    ``({}, FAILED)`` and the caller turns those clauses into OTHER while
    recording that the batch did not really succeed. A response that parses and
    covers every position but carries an unusable individual entry (a category
    value that is neither an exact ``ClauseCategory`` nor a known alias) only
    costs that one clause its category; the batch still counts as SUCCESS.
    """
    clause_index = [index for index, _ in items]
    clauses = [clause for _, clause in items]
    positions = set(range(len(clauses)))

    parsed = _request_assignments(_build_prompt(clauses), positions)
    if parsed is None:
        return {}, CategorizationStatus.FAILED

    result: dict[int, ClauseCategory] = {}
    for entry in parsed:
        if isinstance(entry, dict):
            entry = {**entry, "category": _canonical_category(entry.get("category"))}
        try:
            assignment = ClauseCategoryAssignment.model_validate(entry)
        except ValidationError:
            # a single unusable entry only costs that one clause its category
            continue
        if assignment.index in positions:
            result[clause_index[assignment.index]] = assignment.category
    return result, CategorizationStatus.SUCCESS


def _canonical_category(value: object) -> object:
    """Rewrite a known equivalent category label to its exact ClauseCategory value.

    String normalization only, never a semantic guess. A value that is already
    an exact ClauseCategory value passes straight through; a value that is
    neither an exact value nor a known alias is returned unchanged, so it still
    fails validation and the clause becomes OTHER.
    """
    if not isinstance(value, str):
        return value
    alias = _CATEGORY_ALIAS.get(normalize_label(value))
    return alias.value if alias is not None else value


def _request_assignments(prompt: str, wanted: set[int]) -> list[dict] | None:
    """The model's raw assignment list, retrying once on a response it can't use.

    A response is unusable when it is a call error, non-JSON, or a payload with
    no ``assignments`` list (a shape problem), OR when the assignments do not
    cover ``wanted`` exactly once -- a missing, duplicate, or unexpected index
    (a coverage problem). Both share the one retry; ``None`` is returned when
    the retry is still unusable, which the caller treats as a failed batch.
    """
    for attempt in (1, 2):
        last = attempt == 2
        text = prompt if attempt == 1 else prompt + _STRICT_RETRY_SUFFIX
        try:
            parsed = _parse(get_completion(text, system_prompt=SYSTEM_PROMPT))
        except Exception:
            _log_unusable_batch("could not be parsed", last, exc_info=True)
            continue
        coverage = _coverage_problem(parsed, wanted)
        if coverage is None:
            return parsed
        _log_unusable_batch(f"coverage invalid ({coverage})", last)
    return None


def _coverage_problem(parsed: list, wanted: set[int]) -> str | None:
    """Why ``parsed`` doesn't assign every ``wanted`` index exactly once, else None.

    Looks only at the ``index`` field, never the category -- a bad category
    value is a per-entry concern (Problem 5), not a coverage one.
    """
    seen = Counter(
        entry["index"]
        for entry in parsed
        if isinstance(entry, dict)
        and isinstance(entry.get("index"), int)
        and not isinstance(entry["index"], bool)
    )
    missing = sorted(wanted - seen.keys())
    duplicate = sorted(index for index, count in seen.items() if count > 1)
    unexpected = sorted(seen.keys() - wanted)

    parts = []
    if missing:
        parts.append(f"missing indices {missing}")
    if duplicate:
        parts.append(f"duplicate indices {duplicate}")
    if unexpected:
        parts.append(f"unexpected indices {unexpected}")
    return "; ".join(parts) or None


def _log_unusable_batch(reason: str, is_last_attempt: bool, *, exc_info: bool = False) -> None:
    if is_last_attempt:
        logger.warning(
            "clause categorization retry failed (response %s); marking batch FAILED",
            reason,
            exc_info=exc_info,
        )
    else:
        logger.warning(
            "clause categorization response %s; retrying batch", reason, exc_info=exc_info
        )


# a leading clause number on the heading ("6 General", "8.29 Confidentiality")
# carries no category signal and, left in, gets confused with the position
# index below -- strip it for the prompt only, never from the stored raw_type
_LEADING_CLAUSE_NUMBER = re.compile(r"^\s*\(?\d+(?:\.\d+)*\)?[.)]?\s+")


def _heading_for_prompt(raw_type: str) -> str:
    stripped = _LEADING_CLAUSE_NUMBER.sub("", raw_type).strip()
    return stripped or raw_type


def _build_prompt(clauses: list[ExtractedClause]) -> str:
    # clauses are numbered 0..k-1 here regardless of their real clause index --
    # see _categorize_with_model for why, and for the mapping back. The index is
    # a bracketed token, and the instruction tells the model to ignore heading
    # numbers, because the source-faithful headings often start with a number.
    blocks = [
        f"[{position}] heading: {_heading_for_prompt(clause.raw_type)}\n"
        f"    text: {clause.text[:_TEXT_EXCERPT_CHARS]}"
        for position, clause in enumerate(clauses)
    ]
    last = len(clauses) - 1
    return (
        "Assign every clause below to one category from the list.\n"
        f"The clauses are numbered [0] to [{last}]. Use exactly those bracketed "
        'numbers as "index" -- one assignment per clause, every number exactly '
        "once. Ignore any numbers inside the headings themselves.\n"
        'Respond with ONLY a JSON object of the form '
        '{"assignments": [{"index": <int>, "category": "<one category>"}]}.\n\n'
        + "\n\n".join(blocks)
    )


def _parse(answer: str) -> list[dict]:
    """The raw list of assignment dicts from the model's answer.

    Tolerates a ```json ... ``` fence. Raises if the answer is not JSON or does
    not carry an ``assignments`` list -- the caller treats that as OTHER.
    """
    text = answer.strip()
    if text.startswith("```"):
        fenced = text.split("```")
        text = fenced[1] if len(fenced) > 1 else text
        if text.lstrip().lower().startswith("json"):
            text = text.lstrip()[len("json") :]
        text = text.strip()

    payload = json.loads(text)
    assignments = payload.get("assignments") if isinstance(payload, dict) else None
    if not isinstance(assignments, list):
        raise ValueError("model answer had no assignments list")
    return assignments
