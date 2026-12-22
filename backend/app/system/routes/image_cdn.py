"""The admin's settings of the image CDN."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...accounts import get_current_admin, record_admin_action
from ...core import get_db
from ...library import MOST_LINK_HOURS, ImageCdn, change_image_cdn, current_image_cdn, renew_cdn_key
from ...models import User
from ..image_cdn_check import CdnTrouble, try_image_cdn

router = APIRouter(prefix="/api/admin/image-cdn", tags=["admin"], dependencies=[Depends(get_current_admin)])


class ImageCdnRequest(BaseModel):
    enabled: bool
    address: str = Field("", max_length=500)
    linkHours: int = Field(24, ge=1, le=MOST_LINK_HOURS)
    cloudflareZone: str = ""
    cloudflareToken: str | None = Field(None, max_length=500)


def _shown(cdn: ImageCdn) -> dict:
    """Without its keys, which nobody is told again."""
    return {
        "enabled": cdn.enabled,
        "address": cdn.address,
        "linkHours": cdn.link_hours,
        "cloudflareZone": cdn.cloudflare_zone,
        "cloudflareTokenSet": bool(cdn.cloudflare_token),
    }


@router.get("")
async def get_image_cdn():
    return _shown(current_image_cdn())


@router.put("")
async def put_image_cdn(
    request: ImageCdnRequest, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    """Links work for ``linkHours`` at the most. No token keeps the one there is; no zone forgets it."""
    cdn = change_image_cdn(
        db,
        enabled=request.enabled,
        address=request.address,
        link_hours=request.linkHours,
        zone=request.cloudflareZone,
        token=request.cloudflareToken,
    )
    record_admin_action(db, admin, "image_cdn_set", f"{cdn.address}, {cdn.link_hours} h" if cdn.enabled else "off")
    await db.commit()
    return _shown(cdn)


@router.post("/new-key")
async def new_key(admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    """End every link given out so far."""
    renew_cdn_key(db)
    record_admin_action(db, admin, "image_cdn_key_renewed")
    await db.commit()
    return {"ok": True}


@router.post("/test")
async def test_image_cdn(db: AsyncSession = Depends(get_db)):
    """Try it as it is saved, turned on or not."""
    try:
        return {"ok": True, "message": await try_image_cdn(db, current_image_cdn())}
    except CdnTrouble as exc:
        return {"ok": False, "message": str(exc)}
