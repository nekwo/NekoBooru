"""Settings management router."""
import asyncio
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...core import get_db, refuse_when_managed, settings, SettingsManager
from ...accounts import booru_search_enabled, get_current_admin, get_current_user, record_admin_action
from ...media import storage_folders
from ...models import User
from ..data_directory import change_data_directory
from .. import ytdlp_updates
from ..shared_defaults import ai_model_defaults, extension_settings, save_ai_model_defaults, save_extension_settings

router = APIRouter(prefix="/api/settings", tags=["settings"])


class SettingsResponse(BaseModel):
    data_dir: str
    database_path: str
    posts_dir: str
    thumbs_dir: str
    uploads_dir: str
    host: str
    port: int
    frontend_port: int
    cors_origins: str
    server_restart_required: bool = False
    ytdlp_cookies_configured: bool = False
    ytdlp_cookies_for_everyone: bool = False


class UpdateDataDirRequest(BaseModel):
    data_dir: str
    migrate: bool = False


class YtdlpSettingsRequest(BaseModel):
    updatePolicy: str = "manual"
    pinnedVersion: str = ""


class YtdlpCookiesRequest(BaseModel):
    forEveryone: bool


class YtdlpUpdateRequest(BaseModel):
    target: str = "latest"


class ServerSettingsRequest(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8772
    frontend_port: int = 5173
    cors_origins: str = ""


class ExtensionSettingsRequest(BaseModel):
    saveTweetTag: bool = True
    saveTweetUsername: bool = False
    saveSourcePageUrl: bool = True
    saveMediaUrl: bool = False
    saveSemanticAnalysis: bool = False
    modelDefaults: dict = Field(default_factory=dict)


class AiModelDefaultsRequest(BaseModel):
    modelDefaults: dict = Field(default_factory=dict)


class BooruSearchSettingsRequest(BaseModel):
    enabled: bool


@router.get("")
async def get_settings(current_user: User = Depends(get_current_admin)):
    """The server's folders and network address."""
    # Check if cookies file exists in config directory
    cookies_file = settings.ytdlp_cookies_file
    cookies_configured = cookies_file.exists() and cookies_file.is_file()

    folders = storage_folders()
    return SettingsResponse(
        data_dir=str(settings.data_dir),
        database_path=str(settings.database_path),
        posts_dir=folders["posts"],
        thumbs_dir=folders["thumbs"],
        uploads_dir=str(settings.uploads_dir),
        host=settings.host,
        port=settings.port,
        frontend_port=settings.frontend_port,
        cors_origins=settings.cors_origins,
        server_restart_required=False,
        ytdlp_cookies_configured=cookies_configured,
        ytdlp_cookies_for_everyone=SettingsManager(settings.config_file).ytdlp_cookies_for_everyone(),
    )


@router.put("/server")
async def update_server_settings(
    request: ServerSettingsRequest,
    current_user: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    """Persist host/port/CORS settings for the next backend start."""
    refuse_when_managed("change its network address")
    host = str(request.host or "").strip() or "127.0.0.1"
    if host == "localhost":
        host = "127.0.0.1"
    if not (1 <= int(request.port) <= 65535):
        raise HTTPException(status_code=400, detail="Port must be between 1 and 65535")
    if not (1 <= int(request.frontend_port) <= 65535):
        raise HTTPException(status_code=400, detail="Frontend port must be between 1 and 65535")

    cors = str(request.cors_origins or "").strip()
    if not cors:
        cors = (
            f"http://localhost:{int(request.port)},http://127.0.0.1:{int(request.port)},"
            f"http://localhost:{int(request.frontend_port)},http://127.0.0.1:{int(request.frontend_port)}"
        )

    server_settings = {
        "host": host,
        "port": int(request.port),
        "frontendPort": int(request.frontend_port),
        "corsOrigins": cors,
    }
    manager = SettingsManager(settings.config_file)
    before = {
        "host": settings.host,
        "port": settings.port,
        "frontendPort": settings.frontend_port,
        "corsOrigins": settings.cors_origins,
        **manager.get_server_settings(),
    }
    manager.set_server_settings(server_settings)
    if changed := _changed_address(before, server_settings):
        record_admin_action(db, current_user, "server_address_changed", changed)
    return {
        **server_settings,
        "restartRequired": (
            host != settings.host
            or int(request.port) != settings.port
            or int(request.frontend_port) != settings.frontend_port
            or cors != settings.cors_origins
        ),
        "message": "Server settings saved. Restart NekoBooru/dev frontend for port changes to take effect.",
    }


def _changed_address(before: dict, after: dict) -> str:
    """What is different, in words. The websites themselves are left out: an address can hold a password."""
    changed = []
    if (before["host"], before["port"]) != (after["host"], after["port"]):
        changed.append(f"{after['host']}:{after['port']}")
    if before["frontendPort"] != after["frontendPort"]:
        changed.append(f"development port {after['frontendPort']}")
    if before["corsOrigins"] != after["corsOrigins"]:
        changed.append("the other websites allowed to connect")
    return ", ".join(changed)


@router.get("/extension")
async def get_extension_settings(current_user: User = Depends(get_current_user)):
    """Get defaults used by the browser extension upload popup."""
    return extension_settings()


@router.put("/extension")
async def update_extension_settings(
    request: ExtensionSettingsRequest,
    current_user: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    """Persist defaults used by the browser extension upload popup."""
    before, after = extension_settings(), save_extension_settings(request.model_dump())
    if after["modelDefaults"] != before["modelDefaults"]:
        record_admin_action(db, current_user, "ai_settings_changed", "the shared model choices")
    switched = [
        f"{key} {'on' if value else 'off'}"
        for key, value in after.items()
        if key != "modelDefaults" and value != before[key]
    ]
    if switched:
        record_admin_action(db, current_user, "extension_defaults_changed", ", ".join(switched))
    return after


@router.get("/ai-model-defaults")
async def get_ai_model_defaults(current_user: User = Depends(get_current_user)):
    """Get shared model choices used by app post previews and the browser extension."""
    return {"modelDefaults": ai_model_defaults()}


@router.put("/ai-model-defaults")
async def update_ai_model_defaults(
    request: AiModelDefaultsRequest,
    current_user: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    """Persist shared model choices used by app post previews and the browser extension."""
    before, after = ai_model_defaults(), save_ai_model_defaults(request.modelDefaults)
    if after != before:
        record_admin_action(db, current_user, "ai_settings_changed", "the shared model choices")
    return {"modelDefaults": after}


@router.get("/booru-search")
async def get_booru_search_settings(current_user: User = Depends(get_current_admin)):
    """Instance-wide admin switch for aggregated booru search."""
    return {"enabled": booru_search_enabled()}


@router.put("/booru-search")
async def update_booru_search_settings(
    request: BooruSearchSettingsRequest,
    current_user: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    if request.enabled != booru_search_enabled():
        record_admin_action(db, current_user, "booru_search_on" if request.enabled else "booru_search_off")
        SettingsManager(settings.config_file).set_booru_search_settings({"enabled": request.enabled})
    return {"enabled": request.enabled}


@router.put("/data-dir")
async def update_data_dir(request: UpdateDataDirRequest, current_user: User = Depends(get_current_admin)):
    """Use another data folder from the next start on, copying the present one there when asked to."""
    refuse_when_managed("move its data folder")
    try:
        return await asyncio.to_thread(change_data_directory, request.data_dir, request.migrate, current_user)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/ytdlp-cookies")
async def upload_ytdlp_cookies(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    """Upload yt-dlp cookies file."""
    # Validate file extension
    if not file.filename.endswith('.txt'):
        raise HTTPException(
            status_code=400,
            detail="Cookies file must be a .txt file"
        )

    # Read and validate content
    content = await file.read()

    # Basic validation - check if it looks like a Netscape cookies file
    try:
        content.decode('utf-8')
    except UnicodeDecodeError:
        raise HTTPException(
            status_code=400,
            detail="Invalid file encoding. Cookies file must be UTF-8 encoded text."
        )

    # Save to config directory
    cookies_file = settings.ytdlp_cookies_file
    new = cookies_file.with_name(f"{cookies_file.name}.new")
    try:
        # Whoever can read it is signed in at those sites: it is for this program's account alone.
        new.unlink(missing_ok=True)
        new.touch(mode=0o600)
        new.write_bytes(content)
        new.replace(cookies_file)
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to save cookies file: {str(e)}"
        )
    record_admin_action(db, current_user, "video_cookies_saved")

    return {
        "success": True,
        "message": "Cookies file uploaded successfully",
    }


@router.put("/ytdlp-cookies")
async def update_ytdlp_cookie_settings(
    request: YtdlpCookiesRequest,
    current_user: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    """Whose downloads the saved cookies are used for: every account's, or admins' alone."""
    manager = SettingsManager(settings.config_file)
    if request.forEveryone != manager.ytdlp_cookies_for_everyone():
        whose = "video_cookies_for_everyone" if request.forEveryone else "video_cookies_for_admins"
        record_admin_action(db, current_user, whose)
        manager.set_ytdlp_cookies_for_everyone(request.forEveryone)
    return {"forEveryone": request.forEveryone}


@router.delete("/ytdlp-cookies")
async def delete_ytdlp_cookies(
    current_user: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)
):
    """Delete the uploaded yt-dlp cookies file."""
    cookies_file = settings.ytdlp_cookies_file

    if not cookies_file.exists():
        return {
            "success": True,
            "message": "No cookies file to delete",
        }

    try:
        cookies_file.unlink()
        # Others are another login, and that is to be allowed anew.
        SettingsManager(settings.config_file).set_ytdlp_cookies_for_everyone(False)
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to delete cookies file: {str(e)}"
        )
    record_admin_action(db, current_user, "video_cookies_removed")

    return {
        "success": True,
        "message": "Cookies file deleted successfully",
    }


@router.get("/ytdlp")
async def get_ytdlp_status(current_user: User = Depends(get_current_admin)):
    """Get yt-dlp version, import path, update policy, and update job state."""
    return await asyncio.to_thread(ytdlp_updates.status)


@router.put("/ytdlp")
async def update_ytdlp_settings(
    request: YtdlpSettingsRequest,
    current_user: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    """Persist yt-dlp update policy."""
    refuse_when_managed("update yt-dlp")
    before, after = ytdlp_updates.load_settings(), ytdlp_updates.save_settings(request.model_dump())
    if after != before:
        about = " ".join(filter(None, (after["updatePolicy"], after["pinnedVersion"])))
        record_admin_action(db, current_user, "ytdlp_updates_set", about)
    return after


@router.post("/ytdlp/update")
async def update_ytdlp(
    request: YtdlpUpdateRequest,
    current_user: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    """Start a background yt-dlp pip update in the backend Python environment."""
    refuse_when_managed("update yt-dlp")
    under_way = ytdlp_updates.update_under_way()  # then this one gets that one's job
    try:
        job = await ytdlp_updates.start_update(request.target)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not under_way:
        record_admin_action(db, current_user, "ytdlp_update_started", job["target"])
    return job
