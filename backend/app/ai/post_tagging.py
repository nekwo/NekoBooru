"""Tagging one post: run the models on its file, preview what they suggest, and apply it."""
from __future__ import annotations

import asyncio
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ..accounts import rights_now
from ..core import async_session, normalize_tag
from ..media import original
from ..models import Post, Tag
from ..tags import replace_tags_for_post
from .adding import add_to_post, hold_writes, take_off, what_is_new
from .analysis import save_analysis_from_result
from .auto_tagger import AutoTagOptions, AutoTagResult, merge_with_existing, options_for_request, promote_safety, tag_media
from .similar_tags import merge_similar_post_tags


async def tag_media_async(path: Path, opts: AutoTagOptions):
    return await asyncio.to_thread(tag_media, path, opts)


async def tag_post(post: Post, opts: AutoTagOptions) -> AutoTagResult:
    """What the models find in a post's stored file."""
    try:
        async with original(post.sha256, post.extension).local_async() as path:
            return await tag_media_async(path, opts)
    except FileNotFoundError:
        return AutoTagResult(error="The post's file is missing.")


async def preview_post(post_id: int, overrides: dict | None = None) -> dict:
    opts = options_for_request(overrides)
    async with async_session() as db:
        post = (
            await db.execute(
                select(Post).options(selectinload(Post.tags).selectinload(Tag.category)).where(Post.id == post_id, Post.deleted_at.is_(None))
            )
        ).scalars().first()
        if not post:
            raise ValueError("post not found")
        result = await tag_post(post, opts)

        await merge_similar_post_tags(
            db, result, post.phash, post.id, opts, owner_id=post.owner_id, size=(post.width, post.height)
        )

        existing_tags = [tag.name for tag in (post.tags or [])]
        merged_tags, categories = merge_with_existing(existing_tags, result, opts)
        return {
            "postId": post.id,
            "existingTags": existing_tags,
            "existingSafety": post.safety,
            "suggestedTags": merged_tags,
            "suggestedSafety": promote_safety(post.safety or "safe", result.safety, opts, result.unsafe_seen),
            "categories": categories,
            "displayNames": result.display_names,
            "evidence": result.evidence,
            "model": result.model,
            "error": result.error,
            "durationMs": result.duration_ms,
        }


async def apply_post(
    post_id: int,
    user_id: int,
    tags: list[str] | None = None,
    safety: str | None = None,
    categories: dict | None = None,
    display_names: dict | None = None,
    overrides: dict | None = None,
    suggestion: dict | None = None,
    save_analysis: bool = False,
    profile: str | None = None,
    add_tags: list[str] | None = None,
    remove_tags: list[str] | None = None,
) -> None:
    """Add and take off these tags, or else give the post ``tags`` instead of its own, or else add what the models find."""
    opts = options_for_request(overrides)
    by_change = add_tags is not None or remove_tags is not None
    preview = await preview_post(post_id, overrides=overrides) if tags is None and not by_change else None
    async with async_session() as db:
        await hold_writes(db)
        post = await db.scalar(
            select(Post).where(Post.id == post_id, Post.deleted_at.is_(None), (await rights_now(db, user_id)).posts)
        )
        if not post:
            raise ValueError("post not found")
        if preview:
            found = preview["suggestedTags"]
            added, new_safety = await what_is_new(
                db, post, found, preview["suggestedSafety"], opts,
                tags_before=set(preview["existingTags"]), safety_before=preview["existingSafety"],
            )
            await add_to_post(
                db, post, found, added, new_safety,
                user_id=user_id, categories=preview["categories"], display_names=preview["displayNames"],
            )
        else:
            named = {"categories": categories or {}, "display_names": display_names or {}}
            new_safety = post.safety
            if safety in {"safe", "sketchy", "unsafe"}:
                new_safety = promote_safety(post.safety or "safe", safety, opts)
            if by_change:
                await take_off(db, post, [normalize_tag(name) for name in remove_tags or []])
                found = [name for name in map(normalize_tag, add_tags or []) if name]
                added, _ = await what_is_new(db, post, found, None, opts, tags_before=set(), safety_before=post.safety)
                await add_to_post(db, post, found, added, new_safety, user_id=user_id, **named)
            else:
                await replace_tags_for_post(db, post, tags, rights=await rights_now(db, user_id), **named)
                post.safety = new_safety
        if (save_analysis or opts.saveSemanticAnalysis) and (suggestion or preview):
            await save_analysis_from_result(db, post.id, suggestion or preview, opts=opts, profile=profile or "post")
        await db.commit()
