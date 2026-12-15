from typing import Any
from uuid import UUID

from fastapi import Depends

from app.core.cosmos import get_contracts_container
from app.core.dependencies import current_organization_id
from app.data_access.contracts import get_editor
from app.documents.enums import UserRole
from app.documents.shapes import UserDocument


# stand-in until auth lands. The seeded demo organization already has an
# Editor (scripts/seed.py); a visitor's own, freshly-generated organization
# has none yet, so one is created here on first use rather than requiring
# a seed step per visitor.
def get_current_user(organization_id: UUID = Depends(current_organization_id)) -> dict[str, Any]:
    organization_id_string = str(organization_id)
    user = get_editor(organization_id_string)
    if user is None:
        user_document = UserDocument(
            id="visitor-editor",
            organization_id=organization_id_string,
            external_id="visitor-editor",
            email="visitor@contract-ai.local",
            full_name="Visitor",
            role=UserRole.EDITOR,
        )
        get_contracts_container().upsert_item(user_document.to_item())
        user = user_document.to_item()
    return user
