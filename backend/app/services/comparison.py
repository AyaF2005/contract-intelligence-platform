"""
Lines up the clauses of two contracts so they can be read side by side, and has
the model write up what changed between them.

Two clauses are treated as "the same clause type" primarily by their canonical
``category`` (US 200). A category can hold more than one clause in a contract --
a payment schedule and a late-payment charge are both Payment Terms -- so within
a category the clauses are matched on content rather than position: first a
matching normalised raw label, then the closest wording, and if even that is
weak the clause is left to stand alone rather than force-paired. ``OTHER`` and a
missing category say nothing specific, so those fall back to the normalised raw
label (the behaviour from before categories existed) instead of all landing
together. Nothing is written back; the match only decides what sits opposite
what.
"""

import difflib
import enum
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.core.openai_client import get_completion
from app.data_access.clauses import get_clauses_for_run
from app.documents.enums import ClauseCategory
from app.documents.shapes import ClauseDocument
from app.services.embedding import embed_texts

logger = logging.getLogger(__name__)

# a whole contract's clauses would not fit, and the differences are what the
# summary is about, so only those are sent and each side is trimmed
SUMMARY_CLAUSE_LIMIT = 20
SUMMARY_EXCERPT_CHARS = 400

SUMMARY_SYSTEM_PROMPT = """You summarise the differences between two contracts for the person reviewing them.

You are given the clauses that differ, each with what the first contract says and what the second says.

- Write three or four sentences in plain English, no lists and no headings.
- Lead with the differences that change what a party must do, pay or risk.
- Say which contract is which by name, never as "the first" or "the second".
- Only describe what the clauses below show. Do not guess at anything they leave out.
- If a clause is in one contract and not the other, say so plainly."""

# says nothing about which clause this is, so it is dropped before matching
FILLER_WORDS = frozenset(
    {"a", "agreement", "and", "clause", "clauses", "of", "or", "provision", "provisions", "section", "the"}
)


@dataclass(frozen=True)
class ClausePair:
    """One clause type and what each contract says about it, None where a side is silent."""

    label: str
    left: ClauseDocument | None
    right: ClauseDocument | None


class ClauseChange(str, enum.Enum):
    UNCHANGED = "unchanged"
    CHANGED = "changed"
    # which way round is from the first contract's point of view
    ADDED = "added"
    REMOVED = "removed"


class SegmentChange(str, enum.Enum):
    SAME = "same"
    ADDED = "added"
    REMOVED = "removed"


@dataclass(frozen=True)
class TextSegment:
    """A run of words from one clause, and whether the other contract has it too."""

    text: str
    change: SegmentChange


@dataclass(frozen=True)
class ComparedClause:
    """One clause type, what each contract says about it, and how far apart the two are."""

    label: str
    change: ClauseChange
    left: ClauseDocument | None
    right: ClauseDocument | None
    # 1.0 is word for word, 0.0 is nothing in common or only one side has the clause
    similarity: float
    # each side's wording split into what was kept, dropped and added
    left_segments: list[TextSegment] = field(default_factory=list)
    right_segments: list[TextSegment] = field(default_factory=list)


class ClausesNotExtractedError(Exception):
    """A contract has had no clause extraction run, so there is nothing to compare it by."""


def compare_versions(
    organization_id: str, left_version: dict[str, Any], right_version: dict[str, Any]
) -> list[ComparedClause]:
    """What two versions each say about every clause, and where they differ."""
    left = clauses_of(organization_id, left_version)
    right = clauses_of(organization_id, right_version)
    return [compare_pair(pair) for pair in pair_clauses(left, right)]


def clauses_of(organization_id: str, version: dict[str, Any]) -> list[ClauseDocument]:
    """
    The clauses of a version's committed extraction run.

    Only that run, so a re-run halfway through writing is never compared
    against. A version nobody has run extraction on is refused rather than
    read as one that happens to share nothing with the other side.
    """
    run_id = version.get("currentClauseRunId")
    if not run_id:
        raise ClausesNotExtractedError

    rows = get_clauses_for_run(organization_id, version["id"], run_id)
    return [ClauseDocument.model_validate(row) for row in rows]


@dataclass(frozen=True)
class ClauseAcrossContracts:
    """One clause type and what each contract says about it, in the order they were asked for."""

    label: str
    # None where that contract has no clause of this type
    clauses: list[ClauseDocument | None]

    @property
    def present_in(self) -> int:
        return sum(1 for clause in self.clauses if clause is not None)

    @property
    def consistent(self) -> bool:
        """Whether every contract that has this clause words it the same way."""
        wordings = {words_key(clause.text) for clause in self.clauses if clause is not None}
        return len(wordings) <= 1


def compare_clause_types(
    organization_id: str, versions: list[dict[str, Any]]
) -> list[ClauseAcrossContracts]:
    """What each contract says about every clause type any of them covers."""
    return align_clauses([clauses_of(organization_id, version) for version in versions])


def align_clauses(sides: list[list[ClauseDocument]]) -> list[ClauseAcrossContracts]:
    """
    Every clause type across every contract, lined up into one row each.

    Rows come in the order the types are first met, so the first contract sets
    the order and later ones add what they bring of their own.
    """
    labels: dict[str, str] = {}
    rows: dict[str, list[ClauseDocument | None]] = {}

    for index, clauses in enumerate(sides):
        for clause in clauses:
            key = alignment_key(clause)
            if key not in rows:
                rows[key] = [None] * len(sides)
                labels[key] = clause.raw_type
            # a contract can carry the same category twice; the first stands for it
            if rows[key][index] is None:
                rows[key][index] = clause

    return [ClauseAcrossContracts(labels[key], clauses) for key, clauses in rows.items()]


def words_key(text: str) -> tuple[str, ...]:
    return tuple(words(text))


def compare_pair(pair: ClausePair) -> ComparedClause:
    kept, incoming = segments_for(pair)

    if pair.right is None:
        return ComparedClause(pair.label, ClauseChange.REMOVED, pair.left, None, 0.0, kept, incoming)
    if pair.left is None:
        return ComparedClause(pair.label, ClauseChange.ADDED, None, pair.right, 0.0, kept, incoming)

    same = words(pair.left.text) == words(pair.right.text)
    return ComparedClause(
        label=pair.label,
        change=ClauseChange.UNCHANGED if same else ClauseChange.CHANGED,
        left=pair.left,
        right=pair.right,
        similarity=wording_similarity(pair.left.text, pair.right.text),
        left_segments=kept,
        right_segments=incoming,
    )


def diff_wording(left: str, right: str) -> tuple[list[TextSegment], list[TextSegment]]:
    """
    Both clauses split into runs of words, marked as kept, dropped or new.

    Matched on the same normalised words that decide whether the clause counts
    as changed at all, so a difference in case alone is never marked up under an
    unchanged clause. The segments carry the wording as written, because that is
    what the reader is shown.
    """
    # words() only lowercases, so it splits into the same positions as these do
    left_words = left.split()
    right_words = right.split()
    matcher = difflib.SequenceMatcher(None, words(left), words(right))

    kept: list[TextSegment] = []
    incoming: list[TextSegment] = []
    for tag, left_start, left_end, right_start, right_end in matcher.get_opcodes():
        before = " ".join(left_words[left_start:left_end])
        after = " ".join(right_words[right_start:right_end])
        if tag in ("equal", "delete", "replace") and before:
            kept.append(TextSegment(before, SegmentChange.SAME if tag == "equal" else SegmentChange.REMOVED))
        if tag in ("equal", "insert", "replace") and after:
            incoming.append(TextSegment(after, SegmentChange.SAME if tag == "equal" else SegmentChange.ADDED))

    return kept, incoming


def segments_for(pair: ClausePair) -> tuple[list[TextSegment], list[TextSegment]]:
    """The segments to show for a pair, whichever sides of it exist."""
    if pair.left is None and pair.right is None:
        return [], []
    if pair.right is None:
        return [TextSegment(pair.left.text, SegmentChange.REMOVED)], []
    if pair.left is None:
        return [], [TextSegment(pair.right.text, SegmentChange.ADDED)]
    return diff_wording(pair.left.text, pair.right.text)


def wording_similarity(left: str, right: str) -> float:
    """How much wording the two clauses share, compared word by word."""
    return difflib.SequenceMatcher(None, words(left), words(right)).ratio()


# Words any two clauses of a contract share whatever they are about. Left in
# for the diff a reader sees, but they say nothing about whether two clauses
# correspond, so they are dropped before measuring that.
COMMON_LEGAL_WORDS = frozenset(
    """
    a an and or of the to in on at by for with from as is are be been being shall will may must
    not no any all such this that these those it its their his her they them we us you your our
    if then than when where which who whom whose but so nor per each other another same
    agreement clause clauses section sections provision provisions party parties hereto herein
    hereof hereunder thereof therein pursuant subject respect including include includes
    information confidential disclosure disclose disclosed disclosing receiving recipient
    """.split()
)

# A clause with more distinctive words than this has enough of them for a few
# chance matches to clear a ratio on their own, so it must also share a real
# number of them. A shorter clause is judged on proportion alone, having no room
# for coincidence.
BOILERPLATE_RISK_LENGTH = 20
MIN_SHARED_WORDS = 5


def wording_overlap(left: str, right: str) -> float:
    """
    How much of the shorter clause is found in the longer one.

    Two contracts rarely split their clauses the same way: one covers in a
    single section what the other spells out over five. wording_similarity
    divides by both lengths, so it falls away as the two sizes diverge however
    alike the wording is -- a clause fully contained in one five times its size
    cannot score above 0.4. Measuring against the shorter clause is what lets
    those still pair.

    Only distinctive words count. Legal boilerplate is shared by every clause in
    a contract, and against a short clause it alone is enough to clear any
    ratio, which pairs a survival clause with a disclosure one.
    """
    left_words = distinctive(left)
    right_words = distinctive(right)
    shortest = min(len(left_words), len(right_words))
    if not shortest:
        return 0.0

    matcher = difflib.SequenceMatcher(None, left_words, right_words)
    matched = sum(block.size for block in matcher.get_matching_blocks())
    if shortest > BOILERPLATE_RISK_LENGTH and matched < MIN_SHARED_WORDS:
        return 0.0
    return matched / shortest


def distinctive(text: str) -> list[str]:
    """The words of a clause that say what it is about."""
    return [word for word in words(text) if word.strip(".,;:()") not in COMMON_LEGAL_WORDS]


def summarise_changes(
    left_name: str, right_name: str, compared: list[ComparedClause]
) -> str | None:
    """
    The model's plain-English account of what changed, or None if it could not
    be reached. The clause-by-clause result stands on its own either way.
    """
    differences = [clause for clause in compared if clause.change is not ClauseChange.UNCHANGED]
    # nothing differs, so there is nothing for the model to write about
    if not differences:
        return None

    try:
        prompt = build_summary_prompt(left_name, right_name, differences)
        return get_completion(prompt, SUMMARY_SYSTEM_PROMPT).strip()
    except Exception:
        logger.exception("could not summarise the comparison")
        return None


def build_summary_prompt(
    left_name: str, right_name: str, differences: list[ComparedClause]
) -> str:
    described = "\n\n".join(
        _describe(left_name, right_name, clause)
        for clause in differences[:SUMMARY_CLAUSE_LIMIT]
    )
    return (
        f"First contract: {left_name}\n"
        f"Second contract: {right_name}\n\n"
        f"Clauses that differ:\n\n{described}\n\n"
        f"Summarise what changed between {left_name} and {right_name}."
    )


def _describe(left_name: str, right_name: str, clause: ComparedClause) -> str:
    lines = [f"{clause.label} ({clause.change.value})"]
    for name, side in ((left_name, clause.left), (right_name, clause.right)):
        lines.append(f"  {name}: {_excerpt(side)}")
    return "\n".join(lines)


def _excerpt(clause: ClauseDocument | None) -> str:
    if clause is None:
        return "no such clause"
    text = " ".join(clause.text.split())
    return text if len(text) <= SUMMARY_EXCERPT_CHARS else text[:SUMMARY_EXCERPT_CHARS] + "..."


def count_changes(compared: list[ComparedClause]) -> dict[ClauseChange, int]:
    """How many clauses fell into each outcome."""
    return {
        change: sum(1 for clause in compared if clause.change is change)
        for change in ClauseChange
    }


def words(text: str) -> list[str]:
    # spacing and case move around without changing what a clause says, but a
    # comma can decide who owes what, so punctuation is left alone
    return text.lower().split()


def pair_clauses(
    left: list[ClauseDocument], right: list[ClauseDocument]
) -> list[ClausePair]:
    """
    Every clause from both sides, matched where both cover the same thing.

    The left contract sets the order, then whatever the right one has that the
    left never mentioned follows.
    """
    unmatched: dict[str, list[ClauseDocument]] = {}
    for clause in right:
        unmatched.setdefault(alignment_key(clause), []).append(clause)

    # embedded once for the whole comparison rather than per candidate
    meanings = clause_meanings(left + right)
    opposites = assign_opposites(left, unmatched, meanings)

    pairs = [
        ClausePair(label=clause.raw_type, left=clause, right=opposites.get(clause.id))
        for clause in left
    ]

    for clause in right:
        if any(pair.right is clause for pair in pairs):
            continue
        pairs.append(ClausePair(label=clause.raw_type, left=None, right=clause))

    return pairs


def assign_opposites(
    left: list[ClauseDocument],
    unmatched: dict[str, list[ClauseDocument]],
    meanings: dict[str, list[float]],
) -> dict[str, ClauseDocument]:
    """
    Which clause on the right each clause on the left corresponds to.

    The strongest correspondences are settled first, wherever they fall in
    either contract. Walking the left contract in order instead would let an
    early clause take a counterpart that a later one matches far better, and
    push that later clause onto whatever was left over.
    """
    proposals = []
    for clause in left:
        candidates = unmatched.get(alignment_key(clause))
        if not candidates:
            continue
        for candidate in candidates:
            score = correspondence(clause, candidate, meanings)
            if score is not None:
                proposals.append((score, clause, candidate))

    proposals.sort(key=lambda proposal: proposal[0], reverse=True)

    taken: dict[str, ClauseDocument] = {}
    spoken_for: set[str] = set()
    for _, clause, candidate in proposals:
        if clause.id in taken or candidate.id in spoken_for:
            continue
        taken[clause.id] = candidate
        spoken_for.add(candidate.id)
    return taken


def alignment_key(clause: ClauseDocument) -> str:
    """
    What decides whether two clauses are the same clause type.

    The canonical category is primary. ``OTHER`` and a missing category carry no
    specific meaning, so they fall back to the normalised raw label rather than
    all sharing one bucket.
    """
    category = clause.category
    if category is not None and category != ClauseCategory.OTHER:
        return f"category:{category.value}"
    return f"raw:{match_key(clause.raw_type)}"


# The overlap runs 0.0 (nothing of the shorter clause found) to 1.0 (all of it).
# Below this, two clauses in one category with no matching raw label are far
# more likely to be unrelated than to be one that was reworded, so forcing a
# pair would report a change that is not there.
WEAK_MATCH_THRESHOLD = 0.15


# Cosine between two clause embeddings. Two clauses of one contract sit well
# above this whatever they are about, so it only rules out a bucket whose sides
# have nothing to do with each other.
MIN_MEANING_MATCH = 0.6


# added to a score so a matching label always outranks one found by meaning
LABEL_MATCH = 1.0


def correspondence(
    left: ClauseDocument,
    right: ClauseDocument,
    meanings: dict[str, list[float]] | None = None,
) -> float | None:
    """
    How well two same-bucket clauses correspond, or None if they do not.

    A matching normalised raw label counts as correspondence on its own, since
    two clauses labelled the same thing are the same thing however they are
    worded. Those score above every unlabelled match so they are settled first,
    and among themselves still by how close they are.
    """
    closeness, floor = _closeness(left, meanings)
    score = closeness(right)

    if match_key(left.raw_type) == match_key(right.raw_type):
        return LABEL_MATCH + score
    return score if score >= floor else None


def pick_opposite(
    left: ClauseDocument,
    candidates: list[ClauseDocument],
    meanings: dict[str, list[float]] | None = None,
) -> ClauseDocument | None:
    """
    The best match for ``left`` among same-bucket clauses on the other side, or
    ``None`` when nothing in the bucket corresponds well enough.

    A candidate whose normalised raw label matches is always taken (closest
    match wins among several). With no raw-label match, the closest is taken
    only if it corresponds well enough; otherwise the two clauses share only a
    category and are left to stand alone. Never pairs by position.

    Clauses are compared by meaning where they could be embedded, because two
    contracts word the same obligation differently -- "will not use the
    information except for the Purpose" and "shall not be used other than for
    the Purpose" share almost no wording. Where they could not, the fallback is
    how much of the shorter clause is found in the longer one, which at least
    does not punish a clause for being the shorter of the two.
    """
    closeness, floor = _closeness(left, meanings)

    left_label = match_key(left.raw_type)
    same_label = [c for c in candidates if match_key(c.raw_type) == left_label]
    if same_label:
        return max(same_label, key=closeness)

    best = max(candidates, key=closeness)
    if closeness(best) < floor:
        return None
    return best


def _closeness(
    left: ClauseDocument, meanings: dict[str, list[float]] | None
) -> tuple[Callable[[ClauseDocument], float], float]:
    """How to score a candidate against ``left``, and the bar it has to clear."""
    left_meaning = (meanings or {}).get(left.id)
    if left_meaning is None:
        return lambda c: wording_overlap(left.text, c.text), WEAK_MATCH_THRESHOLD

    def by_meaning(candidate: ClauseDocument) -> float:
        other = (meanings or {}).get(candidate.id)
        if other is None:
            return wording_overlap(left.text, candidate.text)
        return cosine(left_meaning, other)

    return by_meaning, MIN_MEANING_MATCH


def clause_meanings(clauses: list[ClauseDocument]) -> dict[str, list[float]]:
    """
    Every clause embedded, keyed by id, or empty if they could not be.

    Comparing by meaning is what pairs a clause with the one it corresponds to
    rather than the one that happens to reuse its words, so this is worth a
    model call. It is never required: without it the wording fallback still
    produces a comparison.
    """
    if not clauses:
        return {}

    try:
        vectors = embed_texts([clause.text for clause in clauses])
    except Exception:
        logger.exception("could not embed the clauses, comparing on wording alone")
        return {}

    return {clause.id: vector for clause, vector in zip(clauses, vectors, strict=True)}


def cosine(left: list[float], right: list[float]) -> float:
    """The embeddings are normalised, so the dot product is the cosine."""
    return sum(a * b for a, b in zip(left, right, strict=True))


def match_key(raw_type: str) -> str:
    """
    What a label boils down to, for matching only.

    Sorted, so "Term and Termination" and "Termination and Term" are one thing.
    """
    words = re.findall(r"[a-z]+", raw_type.lower())
    kept = sorted(word for word in words if word not in FILLER_WORDS)
    return " ".join(kept) or raw_type.strip().lower()
