from uuid import UUID

from fastapi import Header, Request

from app.core.config import settings

# Two public example contracts (one with two versions, for Compare) that
# every visitor can browse read-only, regardless of their own visitor id -
# real content, but nothing sensitive. Resolving straight to the shared
# demo organization for these specific ids means every existing lookup
# (detail, clauses, risks, dates, summary, approval review) sees them
# consistently, since they all resolve organization the same way.
TEMPLATE_CONTRACT_IDS = {
    "3f2ed55e-9a92-4bdb-9d12-4ba7e4d2bcb8",
    "ba4fe0d9-165d-4377-bd52-38d4001bdd0f",
}


def current_organization_id(
    request: Request,
    x_visitor_id: str | None = Header(default=None),
) -> UUID:
    """Each browser gets its own isolated workspace via a visitor-generated
    UUID sent as a header, so contracts uploaded by one visitor are never
    visible to another - no login system needed. Falls back to the shared
    demo organization when the header is absent (e.g. direct API/docs use),
    or if it isn't a valid UUID. A request for one of the public template
    contracts always resolves to the demo organization they actually live
    in, whatever the visitor's own id is.
    """
    path_contract_id = request.path_params.get("contract_id")
    if path_contract_id in TEMPLATE_CONTRACT_IDS:
        return settings.DEVELOPMENT_ORGANIZATION_ID

    if x_visitor_id:
        try:
            return UUID(x_visitor_id)
        except ValueError:
            pass
    return settings.DEVELOPMENT_ORGANIZATION_ID
