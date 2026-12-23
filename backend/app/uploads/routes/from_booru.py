"""Importing a post from a booru the account added. The booru is named, never an address."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from ...accounts import BROWSE_BOORUS, require_booru_search
from ...models import User
from ..booru_import import import_from_booru
from .imports import ImportRequest, answer

router = APIRouter(prefix="/api/uploads", tags=["uploads"])


class FromBooruRequest(ImportRequest):
    booruId: int
    postId: int


@router.post("/from-booru")
async def upload_from_booru(request: FromBooruRequest, user: User = Depends(require_booru_search)):
    return await answer(
        request, user, BROWSE_BOORUS, lambda _: import_from_booru(user, request.booruId, request.postId)
    )
