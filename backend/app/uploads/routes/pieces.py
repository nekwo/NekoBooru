"""Uploading a file in pieces, for connections that break and proxies that take no large or long request.

Included into files.router.
"""
from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field

from ...accounts import get_current_user
from ...models import User
from ..pieces import add_piece, begin, finish, give_up, look_at

router = APIRouter(prefix="/pieces")


class BeginRequest(BaseModel):
    name: str = Field(max_length=1000)
    size: int = Field(gt=0)


@router.post("")
async def begin_upload(request: BeginRequest, current_user: User = Depends(get_current_user)):
    return await begin(current_user.id, request.name, request.size)


@router.get("/{upload_id}")
async def get_progress(upload_id: str, current_user: User = Depends(get_current_user)):
    """How much has arrived, to go on from there."""
    return await look_at(upload_id, current_user.id)


@router.put("/{upload_id}")
async def put_piece(
    upload_id: str, request: Request, offset: int = Query(ge=0), current_user: User = Depends(get_current_user)
):
    """The bytes of the file from ``offset`` on, as the whole body, up to pieceSize of them."""
    return {"received": await add_piece(upload_id, current_user.id, offset, request)}


@router.post("/{upload_id}/finish")
async def finish_upload(upload_id: str, current_user: User = Depends(get_current_user)):
    """Check the file and give the token for creating a post, as POST /api/uploads does."""
    return {"token": await finish(upload_id, current_user.id)}


@router.delete("/{upload_id}", status_code=204)
async def give_up_upload(upload_id: str, current_user: User = Depends(get_current_user)):
    await give_up(upload_id, current_user.id)
    return Response(status_code=204)
