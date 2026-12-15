import enum
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.alias_generators import to_camel

from app.documents.enums import ClauseCategory, ContractType, DecisionType, FindingStatus


class MissingClauseAnalysisState(str, enum.Enum):
    """Why the missing-clause ``findings`` list looks the way it does (US 203).

    ``not_run``   -- no clause-extraction run has committed for this version.
    ``ok``        -- a run committed and its categorization succeeded; an empty
                     ``findings`` list means nothing expected is missing.
    ``categorization_unavailable`` -- a run committed but its categorization
                     failed, so expected-vs-present comparison was skipped
                     rather than reporting every expected clause as missing.
                     ``findings`` is always empty in this state.
    """

    NOT_RUN = "not_run"
    OK = "ok"
    CATEGORIZATION_UNAVAILABLE = "categorization_unavailable"


class MissingClauseDecisionEntryResponse(BaseModel):
    """One audit-trail entry -- mirrors ``FindingDecisionResponse`` (risk
    findings)."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )

    decision: DecisionType
    decided_by: str
    decided_at: datetime
    override_value: str | None = None
    justification: str | None = None


class MissingClauseFindingResponse(BaseModel):
    id: str
    category: ClauseCategory
    explanation: str
    # the contract-type profile that expected this clause
    expected_because: ContractType
    # OPEN until an Editor accepts / rejects / overrides it (Story 204)
    status: FindingStatus
    # whether this category is still among the CURRENT run's findings.
    # False only for a decision whose category no longer appears at all --
    # that state never reverts, so the UI must not offer to "resolve" it by
    # deciding again the way it can for a needs_re_review caused by a
    # contract-type change (still True).
    still_missing: bool
    override_value: str | None = None
    justification: str | None = None
    # None until an Editor has ever decided this category
    decided_by: str | None = None
    decided_at: datetime | None = None
    # True when a decision exists but no longer applies -- the category is no
    # longer detected as missing, or the contract type has since changed
    # (Story 204). Always False when no decision has ever been made.
    needs_re_review: bool = False
    re_review_reason: str | None = None
    # the FULL decision history, not just the latest -- "a history of
    # decisions is retained" has to be visible in the API, not just true in
    # Cosmos (Story 204)
    decisions: list[MissingClauseDecisionEntryResponse] = Field(default_factory=list)


class MissingClauseDecisionRequest(BaseModel):
    """An Editor's Accept / Reject / Override decision on one missing-clause
    finding (Story 204). Override must carry both the Editor's own value and
    their reasoning -- neither alone tells a later reviewer why the AI
    finding was wrong; a non-override decision must carry neither.
    """

    decision: DecisionType
    override_value: str | None = Field(default=None, min_length=1, max_length=2000)
    justification: str | None = Field(default=None, min_length=1, max_length=2000)

    @field_validator("override_value", "justification", mode="before")
    @classmethod
    def strip_text_fields(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value

    @model_validator(mode="after")
    def validate_override_fields(self):
        if self.decision == DecisionType.OVERRIDE:
            if self.override_value is None:
                raise ValueError("Override decisions require an override value")
            if self.justification is None:
                raise ValueError("Override decisions require a justification")
        else:
            if self.override_value is not None:
                raise ValueError("Override value is only allowed for override decisions")
            if self.justification is not None:
                raise ValueError("Justification is only allowed for override decisions")

        return self


class MissingClauseDecisionResponse(BaseModel):
    """The result of applying one decision (Story 204).

    Carries both the flattened CURRENT state (``status``/``decided_by``/
    ``decided_at``/``override_value``/``justification``, for an at-a-glance
    badge) and the full ``decisions`` history, so "a history of decisions is
    retained" is something the UI can actually show, not just something true
    in Cosmos.
    """

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )

    id: str
    category: ClauseCategory
    status: FindingStatus
    override_value: str | None = None
    justification: str | None = None
    decided_by: str
    decided_at: datetime
    decisions: list[MissingClauseDecisionEntryResponse]

    @model_validator(mode="before")
    @classmethod
    def derive_latest_decided_by_and_at(cls, data):
        """``decided_by``/``decided_at`` aren't stored as their own top-level
        fields on ``MissingClauseDecisionDocument`` (only inside each
        ``decisions`` entry) -- fill them in from the latest entry so callers
        don't have to reach into the history array for the common case."""
        if isinstance(data, dict) and "decisions" in data:
            decisions = data["decisions"]
            if decisions and "decidedBy" not in data and "decided_by" not in data:
                latest = decisions[-1]
                data["decidedBy"] = latest.get("decidedBy") or latest.get("decided_by")
                data["decidedAt"] = latest.get("decidedAt") or latest.get("decided_at")
        return data


class MissingClauseResponse(BaseModel):
    contract_id: UUID
    version_number: int
    # whether analysis ran, succeeded, or ran with categorization unavailable --
    # an empty findings list means different things in each state
    analysis_state: MissingClauseAnalysisState
    # the type resolved for the committed run; None for a run that completed
    # before contract-type classification existed
    contract_type: ContractType | None = None
    findings: list[MissingClauseFindingResponse]
