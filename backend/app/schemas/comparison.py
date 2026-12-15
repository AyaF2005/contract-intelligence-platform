from pydantic import BaseModel

from app.services.comparison import ClauseChange, SegmentChange


class ComparedContract(BaseModel):
    contract_id: str
    name: str
    version_number: int


class ComparisonSummary(BaseModel):
    unchanged: int
    changed: int
    added: int
    removed: int


class TextSegmentResponse(BaseModel):
    text: str
    change: SegmentChange


class ComparedClauseResponse(BaseModel):
    # the first contract's label for the clause, or the second's where only it has one
    label: str
    change: ClauseChange
    left_text: str | None
    right_text: str | None
    # 1.0 is word for word, 0.0 when only one side has the clause
    similarity: float
    # the wording split up so the changed parts can be marked in the page
    left_segments: list[TextSegmentResponse] = []
    right_segments: list[TextSegmentResponse] = []


class ContractComparisonResponse(BaseModel):
    left: ComparedContract
    right: ComparedContract
    summary: ComparisonSummary
    # the model's account of what changed. None when nothing differs, and when
    # the model could not be reached -- the clauses below stand on their own
    change_summary: str | None = None
    clauses: list[ComparedClauseResponse]


class ClauseAcrossContractsResponse(BaseModel):
    label: str
    # how many of the contracts asked for carry this clause at all
    present_in: int
    # whether the ones that carry it word it the same way
    consistent: bool
    # one entry per contract, in the order they were asked for, None where absent
    texts: list[str | None]


class ClauseTypeComparisonResponse(BaseModel):
    contracts: list[ComparedContract]
    clauses: list[ClauseAcrossContractsResponse]
