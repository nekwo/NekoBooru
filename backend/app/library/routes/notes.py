from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from ...core import get_db
from ...accounts import for_signed_in_user, get_current_user, rights_of
from ...models import Note, Post, User
from ..written import with_authors
from .access import check_visible_post, require_changeable_post

router = APIRouter(prefix="/api", tags=["notes"])


class CreateNoteRequest(BaseModel):
    x: float  # 0-100
    y: float  # 0-100
    width: float  # 0-100
    height: float  # 0-100
    text: str


class UpdateNoteRequest(BaseModel):
    x: Optional[float] = None
    y: Optional[float] = None
    width: Optional[float] = None
    height: Optional[float] = None
    text: Optional[str] = None


async def _changeable_note(db: AsyncSession, user: User, note_id: int) -> Note:
    may_change = (await rights_of(db, user)).posts
    result = await db.execute(select(Note).join(Post, Post.id == Note.post_id).where(Note.id == note_id, may_change))
    note = result.scalars().first()
    if not note:
        raise HTTPException(status_code=404, detail="Note not found")
    return note


async def _as_seen_by(db: AsyncSession, user: User, note: Note) -> dict:
    return (await db.run_sync(with_authors, user, note.post_id, [note]))[0]


@router.get("/posts/{post_id}/notes")
async def list_notes(post_id: int, request: Request):
    """List all notes on a post."""

    def read(db: Session, user: User) -> list[dict]:
        check_visible_post(db, user, post_id)
        return with_authors(db, user, post_id, db.scalars(select(Note).where(Note.post_id == post_id)).all())

    return await for_signed_in_user(request, read)


@router.post("/posts/{post_id}/notes")
async def create_note(
    post_id: int,
    request: CreateNoteRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a note on a post."""
    # A shared-library viewer can read but not annotate (sharing is read-only).
    await require_changeable_post(db, current_user, post_id)

    # Validate bounds
    if not (0 <= request.x <= 100 and 0 <= request.y <= 100):
        raise HTTPException(status_code=400, detail="Note position must be between 0 and 100")
    if not (0 < request.width <= 100 and 0 < request.height <= 100):
        raise HTTPException(status_code=400, detail="Note size must be between 0 and 100")

    note = Note(
        post_id=post_id,
        author_id=current_user.id,
        x=request.x,
        y=request.y,
        width=request.width,
        height=request.height,
        text=request.text,
    )
    db.add(note)
    await db.commit()
    await db.refresh(note)
    return await _as_seen_by(db, current_user, note)


@router.put("/notes/{note_id}")
async def update_note(
    note_id: int,
    request: UpdateNoteRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update a note."""
    note = await _changeable_note(db, current_user, note_id)

    if request.x is not None:
        if not 0 <= request.x <= 100:
            raise HTTPException(status_code=400, detail="Note x position must be between 0 and 100")
        note.x = request.x

    if request.y is not None:
        if not 0 <= request.y <= 100:
            raise HTTPException(status_code=400, detail="Note y position must be between 0 and 100")
        note.y = request.y

    if request.width is not None:
        if not 0 < request.width <= 100:
            raise HTTPException(status_code=400, detail="Note width must be between 0 and 100")
        note.width = request.width

    if request.height is not None:
        if not 0 < request.height <= 100:
            raise HTTPException(status_code=400, detail="Note height must be between 0 and 100")
        note.height = request.height

    if request.text is not None:
        note.text = request.text

    await db.commit()
    await db.refresh(note)
    return await _as_seen_by(db, current_user, note)


@router.delete("/notes/{note_id}")
async def delete_note(
    note_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    """Delete a note."""
    note = await _changeable_note(db, current_user, note_id)

    await db.delete(note)
    await db.commit()
    return {"success": True}
