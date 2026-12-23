"""One's own uploads that are not posts: how much room they take, and deleting them.

Included into files.router.
"""
from fastapi import APIRouter, Depends

from ...accounts import get_current_user
from ...models import User
from ..left_over import delete_left_over, left_over

router = APIRouter(prefix="/left-over")


@router.get("")
async def get_left_over(current_user: User = Depends(get_current_user)):
    """``{count, bytes}`` of what is not a post and not under way either."""
    return await left_over(current_user.id)


@router.delete("")
async def remove_left_over(current_user: User = Depends(get_current_user)):
    """Delete all of it, and answer with what is left."""
    return await delete_left_over(current_user.id)
