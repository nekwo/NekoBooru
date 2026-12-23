"""Importing a post from a booru the account added. The booru is named, never an address."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ...accounts import require_booru_search
from ...models import User
from ..booru_import import import_from_booru
from .imports import _answer

router = APIRouter(prefix="/api/uploads", tags=["uploads"])


class FromBooruRequest(BaseModel):
    booruId: int
    postId: int


@router.post("/from-booru")
async def upload_from_booru(request: FromBooruRequest, user: User = Depends(require_booru_search)):
    return await _answer(import_from_booru(user, request.booruId, request.postId), user)
