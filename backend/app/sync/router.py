"""Two-way sync endpoints for the Android (and any offline) client.

- ``GET  /api/sync/changes`` — pull everything that changed since a cursor.
- ``POST /api/sync/push``    — push a batch of offline changes home.

Stable cross-device keys: posts -> sha256, tags -> name (scoped to the
owning user - see below), pools/notes/comments -> uuid, favorites -> the
post's sha256. Conflicts use last-write-wins by ``updatedAt`` (one user's
own devices, so genuine conflicts are rare).

Multi-user scope (v1): both endpoints only ever see/touch the calling
user's own library - their own posts/pools/notes/comments/favorites/tags.
A library shared with this user by someone else is deliberately NOT synced
here - sharing is a web-UI-only view for now. The one exception is what this
user added to the server library, where a new file may go, and must while
everyone there shares: its result says ``library: "server"`` then. A client that
asks with ``additions=true`` gets those posts too, and says ``library: "server"``
to change one. Older ones do neither, and work as before.
"""
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import get_db
from ..accounts import get_current_user
from ..models import User
from .pull import changes_since, latest_cursor
from .push import PushChange, apply_changes

router = APIRouter(prefix="/api/sync", tags=["sync"])


class PushRequest(BaseModel):
    changes: list[PushChange] = []


@router.get("/changes")
async def get_changes(
    since: int = Query(0, ge=0, description="Last cursor the client has applied"),
    limit: int = Query(500, ge=1, le=2000),
    additions: bool = Query(False, description="Also what this user added to the server library, and that one's name"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return entity changes with id > ``since``, plus the new cursor.

    Multiple log rows for the same entity within the window are collapsed to the
    latest state. Call repeatedly while ``hasMore`` is true.

    Only this user's own library is returned, and what they added to the
    server library if asked for - see the module docstring.
    """
    return await changes_since(db, current_user.id, since, limit, with_additions=additions)


@router.post("/push")
async def push_changes(
    request: PushRequest, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Apply a batch of offline client changes; returns per-item results.

    The returned ``cursor`` is the change-log head *after* applying this batch,
    so the client can advance past its own writes and avoid re-pulling them.
    Every change is applied to (or created in) this user's own library only,
    or with ``library: "server"`` to what they added to the server library.
    """
    # Read before applying: see apply_changes.
    owner_id = current_user.id
    results = await apply_changes(db, request.changes, owner_id)
    return {"cursor": await latest_cursor(db), "results": results}
