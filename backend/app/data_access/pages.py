from typing import Any

from app.core.cosmos import get_chunks_container
from app.documents.enums import DocumentType


def get_pages_for_version(
    organization_id: str,
    version_id: str,
) -> list[dict[str, Any]]:
    """All pages of one version, in page order.

    Used to build a page-marked prompt for the summary service, so the model
    can report which page a field's value came from -- full_text on its own
    has no page boundaries.
    """
    pages = list(
        get_chunks_container().query_items(
            query=(
                "SELECT * FROM c WHERE c.type = @type "
                "AND c.versionId = @version_id"
            ),
            parameters=[
                {"name": "@type", "value": DocumentType.PAGE.value},
                {"name": "@version_id", "value": version_id},
            ],
            partition_key=organization_id,
        )
    )
    pages.sort(key=lambda p: p["pageNumber"])
    return pages
