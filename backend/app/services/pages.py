from app.core.cosmos import get_chunks_container
from app.documents.shapes import PageDocument
from app.services.text_extraction import PageResult


def page_text(page: PageResult) -> str:
    return "\n\n".join(block.text for block in page.blocks)


def save_pages(
    pages: list[PageResult],
    version_id: str,
    organization_id: str,
) -> None:
    container = get_chunks_container()
    for page in pages:
        document = PageDocument(
            id=f"{version_id}-page-{page.page_number}",
            organization_id=organization_id,
            version_id=version_id,
            page_number=page.page_number,
            text=page_text(page),
        )
        container.upsert_item(document.to_item())