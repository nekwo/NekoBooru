"""Settings management router."""
import asyncio
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from pydantic import BaseModel, Field

from ..core import settings, SettingsManager
from ..accounts import get_current_admin, get_current_user
from ..models import User
from ..services.data_directory import migrate_data_directory
from ..services import ytdlp_manager
from ..ai import MIRRORED_MODEL_FLAGS, MODEL_FLAG_KEYS

# Fixed path for cookies file in config directory
COOKIES_FILENAME = "ytdlp_cookies.txt"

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


class UpdateDataDirRequest(BaseModel):
    data_dir: str
    migrate: bool = False


class YtdlpSettingsRequest(BaseModel):
    updatePolicy: str = "manual"
    pinnedVersion: str = ""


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


class MigrationResponse(BaseModel):
    success: bool
    message: str
    old_path: Optional[str] = None
    new_path: Optional[str] = None
    files_copied: Optional[int] = None
    directories_copied: Optional[int] = None


def _ai_model_defaults_payload(raw: dict | None = None) -> dict:
    if raw is None:
        manager = SettingsManager(settings.config_file)
        raw = manager.get_ai_model_defaults()
        if not raw:
            # Compatibility for settings saved before model defaults became shared.
            extension = manager.get_extension_settings()
            raw = extension.get("modelDefaults") if isinstance(extension.get("modelDefaults"), dict) else {}
    model_defaults = raw.get("modelDefaults") if isinstance(raw.get("modelDefaults"), dict) else raw
    model_defaults = model_defaults if isinstance(model_defaults, dict) else {}
    normalized_model_defaults = _normalize_ai_model_default_stack(model_defaults)
    profile_defaults_raw = raw.get("profileDefaults") if isinstance(raw.get("profileDefaults"), dict) else {}
    profile_defaults = {}
    for profile in ("custom", "anime", "realistic"):
        raw_profile = profile_defaults_raw.get(profile) if isinstance(profile_defaults_raw, dict) else None
        if isinstance(raw_profile, dict):
            profile_defaults[profile] = _normalize_ai_model_default_stack(raw_profile)
    if profile_defaults:
        if "custom" not in profile_defaults:
            profile_defaults["custom"] = normalized_model_defaults
        return {
            **normalized_model_defaults,
            "profileDefaults": profile_defaults,
        }
    return normalized_model_defaults


def _normalize_ai_model_default_stack(model_defaults: dict) -> dict:
    model_defaults = model_defaults if isinstance(model_defaults, dict) else {}
    normalized_model_defaults = {}
    for key in MODEL_FLAG_KEYS:
        if key in model_defaults:
            normalized_model_defaults[key] = model_defaults.get(key) is True
    for mirror, source in MIRRORED_MODEL_FLAGS.items():
        if source in normalized_model_defaults and mirror not in normalized_model_defaults:
            normalized_model_defaults[mirror] = normalized_model_defaults[source]
    return normalized_model_defaults


def _extension_settings_payload(raw: dict | None = None) -> dict:
    raw = raw or SettingsManager(settings.config_file).get_extension_settings()
    return {
        "saveTweetTag": raw.get("saveTweetTag", True) is not False,
        "saveTweetUsername": raw.get("saveTweetUsername") is True,
        "saveSourcePageUrl": raw.get("saveSourcePageUrl", True) is not False,
        "saveMediaUrl": raw.get("saveMediaUrl") is True,
        "saveSemanticAnalysis": raw.get("saveSemanticAnalysis") is True,
        "modelDefaults": _ai_model_defaults_payload(),
    }


@router.get("")
async def get_settings(current_user: User = Depends(get_current_admin)):
    """The server's folders and network address."""
    # Check if cookies file exists in config directory
    cookies_file = settings.config_dir / COOKIES_FILENAME
    cookies_configured = cookies_file.exists() and cookies_file.is_file()

    return SettingsResponse(
        data_dir=str(settings.data_dir),
        database_path=str(settings.database_path),
        posts_dir=str(settings.posts_dir),
        thumbs_dir=str(settings.thumbs_dir),
        uploads_dir=str(settings.uploads_dir),
        host=settings.host,
        port=settings.port,
        frontend_port=settings.frontend_port,
        cors_origins=settings.cors_origins,
        server_restart_required=False,
        ytdlp_cookies_configured=cookies_configured,
    )


@router.put("/server")
async def update_server_settings(request: ServerSettingsRequest, current_user: User = Depends(get_current_admin)):
    """Persist host/port/CORS settings for the next backend start."""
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
    SettingsManager(settings.config_file).set_server_settings(server_settings)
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


@router.get("/extension")
async def get_extension_settings(current_user: User = Depends(get_current_user)):
    """Get defaults used by the browser extension upload popup."""
    return _extension_settings_payload()


@router.put("/extension")
async def update_extension_settings(
    request: ExtensionSettingsRequest, current_user: User = Depends(get_current_admin)
):
    """Persist defaults used by the browser extension upload popup."""
    request_payload = request.model_dump()
    payload = _extension_settings_payload(request_payload)
    if request.modelDefaults:
        payload["modelDefaults"] = _ai_model_defaults_payload(request.modelDefaults)
        SettingsManager(settings.config_file).set_ai_model_defaults(payload["modelDefaults"])
    SettingsManager(settings.config_file).set_extension_settings({
        "saveTweetTag": payload["saveTweetTag"],
        "saveTweetUsername": payload["saveTweetUsername"],
        "saveSourcePageUrl": payload["saveSourcePageUrl"],
        "saveMediaUrl": payload["saveMediaUrl"],
        "saveSemanticAnalysis": payload["saveSemanticAnalysis"],
    })
    return payload


@router.get("/ai-model-defaults")
async def get_ai_model_defaults(current_user: User = Depends(get_current_user)):
    """Get shared model choices used by app post previews and the browser extension."""
    return {"modelDefaults": _ai_model_defaults_payload()}


@router.put("/ai-model-defaults")
async def update_ai_model_defaults(
    request: AiModelDefaultsRequest, current_user: User = Depends(get_current_admin)
):
    """Persist shared model choices used by app post previews and the browser extension."""
    model_defaults = _ai_model_defaults_payload(request.modelDefaults)
    SettingsManager(settings.config_file).set_ai_model_defaults(model_defaults)
    return {"modelDefaults": model_defaults}


@router.get("/booru-search")
async def get_booru_search_settings(current_user: User = Depends(get_current_admin)):
    """Instance-wide admin switch for aggregated booru search."""
    stored = SettingsManager(settings.config_file).get_booru_search_settings()
    return {"enabled": stored.get("enabled") is True}


@router.put("/booru-search")
async def update_booru_search_settings(
    request: BooruSearchSettingsRequest, current_user: User = Depends(get_current_admin)
):
    manager = SettingsManager(settings.config_file)
    manager.set_booru_search_settings({"enabled": bool(request.enabled)})
    return {"enabled": manager.get_booru_search_settings().get("enabled") is True}


@router.put("/data-dir")
async def update_data_dir(request: UpdateDataDirRequest, current_user: User = Depends(get_current_admin)):
    """Update data directory path."""
    settings_manager = SettingsManager(settings.config_file)
    
    # Normalize the path
    new_path = settings_manager.normalize_path(request.data_dir)
    new_path_obj = Path(new_path)
    
    # Validate the path
    if not new_path_obj.parent.exists():
        raise HTTPException(
            status_code=400,
            detail=f"Parent directory does not exist: {new_path_obj.parent}"
        )
    
    # Check if migration is needed
    old_path = settings.data_dir
    needs_migration = old_path.exists() and old_path != new_path_obj
    
    if needs_migration:
        if not request.migrate:
            return {
                "needs_migration": True,
                "old_path": str(old_path),
                "new_path": new_path,
                "message": "Data directory exists at old location. Set migrate=true to migrate data."
            }
        
        # Perform migration
        result = migrate_data_directory(old_path, new_path_obj)
        
        if not result["success"]:
            raise HTTPException(
                status_code=500,
                detail=result["message"]
            )
    
    # Update settings
    settings_manager.set_data_dir(new_path)
    
    # Recreate directory structure at new location
    new_path_obj.mkdir(parents=True, exist_ok=True)
    (new_path_obj / "posts").mkdir(parents=True, exist_ok=True)
    (new_path_obj / "thumbs").mkdir(parents=True, exist_ok=True)
    (new_path_obj / "uploads").mkdir(parents=True, exist_ok=True)
    
    response = {
        "success": True,
        "message": "Data directory updated successfully",
        "new_path": new_path
    }
    
    if needs_migration and request.migrate:
        response["migration"] = result
    
    return response


@router.post("/migrate")
async def migrate_data(request: UpdateDataDirRequest, current_user: User = Depends(get_current_admin)):
    """Migrate data from current location to new location."""
    settings_manager = SettingsManager(settings.config_file)
    old_path = settings.data_dir
    new_path_obj = Path(settings_manager.normalize_path(request.data_dir))
    
    result = migrate_data_directory(old_path, new_path_obj)
    
    if result["success"]:
        # Update settings after successful migration
        settings_manager.set_data_dir(str(new_path_obj))
    
    return MigrationResponse(**result)


@router.post("/ytdlp-cookies")
async def upload_ytdlp_cookies(file: UploadFile = File(...), current_user: User = Depends(get_current_admin)):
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
        text_content = content.decode('utf-8')
    except UnicodeDecodeError:
        raise HTTPException(
            status_code=400,
            detail="Invalid file encoding. Cookies file must be UTF-8 encoded text."
        )

    # Save to config directory
    cookies_file = settings.config_dir / COOKIES_FILENAME
    try:
        with open(cookies_file, 'wb') as f:
            f.write(content)
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to save cookies file: {str(e)}"
        )

    return {
        "success": True,
        "message": "Cookies file uploaded successfully",
    }


@router.delete("/ytdlp-cookies")
async def delete_ytdlp_cookies(current_user: User = Depends(get_current_admin)):
    """Delete the uploaded yt-dlp cookies file."""
    cookies_file = settings.config_dir / COOKIES_FILENAME

    if not cookies_file.exists():
        return {
            "success": True,
            "message": "No cookies file to delete",
        }

    try:
        cookies_file.unlink()
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to delete cookies file: {str(e)}"
        )

    return {
        "success": True,
        "message": "Cookies file deleted successfully",
    }


@router.get("/ytdlp")
async def get_ytdlp_status(current_user: User = Depends(get_current_admin)):
    """Get yt-dlp version, import path, update policy, and update job state."""
    return await asyncio.to_thread(ytdlp_manager.status)


@router.put("/ytdlp")
async def update_ytdlp_settings(request: YtdlpSettingsRequest, current_user: User = Depends(get_current_admin)):
    """Persist yt-dlp update policy."""
    return ytdlp_manager.save_settings(request.model_dump())


@router.post("/ytdlp/update")
async def update_ytdlp(request: YtdlpUpdateRequest, current_user: User = Depends(get_current_admin)):
    """Start a background yt-dlp pip update in the backend Python environment."""
    try:
        return await ytdlp_manager.start_update(request.target)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
