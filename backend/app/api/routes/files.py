from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask

from app.core.dependencies import TEMPLATE_CONTRACT_IDS, current_organization_id
from app.storage import get_storage
from app.storage.base import ObjectNotFoundError

router = APIRouter()


@router.get("/{key:path}")
def get_local_file(
    key: str, 
    organization_id=Depends(current_organization_id),
    download: str | None = Query(None),
):
    # The key's first segment is the owning organization's id, its second
    # the contract's id (see build_key in app/storage/base.py). A public
    # template contract's file is readable regardless of the caller's own
    # organization; anything else must start with the caller's own org.
    key_parts = key.split("/")
    is_template_file = len(key_parts) > 1 and key_parts[1] in TEMPLATE_CONTRACT_IDS
    if not is_template_file and not key.startswith(f"{organization_id}/"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found",
        )

    storage = get_storage()
    try:
        file_stream = storage.open(key)
    except ObjectNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found",
        ) from None
    headers = {}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{download}"'

    return StreamingResponse(
        file_stream,
        media_type="application/pdf",
        headers=headers,
        background=BackgroundTask(file_stream.close),
    )