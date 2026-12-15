import pytest
from pydantic import ValidationError

from app.documents.enums import ClauseCategory
from app.schemas.clause_categorization import (
    ClauseCategoryAssignment,
    ClauseCategoryBatchResponse,
)


def test_assignment_accepts_a_canonical_category():
    assignment = ClauseCategoryAssignment(index=0, category="Termination")

    assert assignment.category is ClauseCategory.TERMINATION


def test_assignment_rejects_a_category_outside_the_taxonomy():
    with pytest.raises(ValidationError):
        ClauseCategoryAssignment(index=0, category="Ending the Agreement")


def test_assignment_rejects_a_missing_index():
    with pytest.raises(ValidationError):
        ClauseCategoryAssignment(category="Termination")


def test_batch_response_parses_a_list_of_assignments():
    response = ClauseCategoryBatchResponse.model_validate_json(
        '{"assignments": [{"index": 0, "category": "Termination"},'
        ' {"index": 1, "category": "Other"}]}'
    )

    assert [(a.index, a.category) for a in response.assignments] == [
        (0, ClauseCategory.TERMINATION),
        (1, ClauseCategory.OTHER),
    ]
