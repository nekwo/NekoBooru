"""Uploads imported from a Fediverse post. Included into routers.uploads.router."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..accounts import get_current_user
from ..models import User
from ..services.fediverse_import import FediverseImportError, import_fediverse_post

router = APIRouter()


class FediverseRequest(BaseModel):
    url: str


@router.post("/from-fediverse")
async def upload_from_fediverse(request: FediverseRequest, current_user: User = Depends(get_current_user)):
    """
    Fetch media from a Pleroma or Misskey post.
    Auto-detects the platform via NodeInfo, downloads all media attachments,
    and returns a token per attachment along with suggested tags.
    """
    try:
        return await import_fediverse_post(request.url, current_user.id)
    except FediverseImportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
