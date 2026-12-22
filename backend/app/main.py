import asyncio
import sys
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse

from .ai_runtime_link import link_ai_runtime
from .core import APP_VERSION, get_bundle_dir, settings

# Every launcher imports this module, including run.py's reload worker and a
# bare `uvicorn app.main:app`, which never pass through run_prod.py or
# nekobooru.py. Without it a source install whose AI stack lives in the managed
# runtimes/python-ai venv reports torch and onnxruntime missing. Idempotent.
link_ai_runtime()

from .accounts import get_current_admin, get_current_user
from .accounts import router as auth_router
from .ai.routes import auto_tags, runtime_install
from .boorus.routes import search as booru_search, site_imports
from .library.routes import comments, notes, pools, posts, stats
from .tags import router as tags_router
from .uploads.routes import files as upload_files, jobs as upload_jobs
from .sync import router as sync_router
from .system.routes import runtime, settings as settings_router, updates
from .startup import init_db

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown events."""
    from .media import prefer_unshimmed_media_tools

    # Before anything (yt-dlp included) starts ffmpeg.
    prefer_unshimmed_media_tools()
    # Initialize database
    await init_db()
    from .system import maybe_update_on_startup
    from .uploads import cleanup_loop, recover_and_cleanup, stop_active_jobs

    await maybe_update_on_startup()
    await recover_and_cleanup()
    cleanup_task = asyncio.create_task(cleanup_loop())
    from .library import run_backfill

    md5_task = asyncio.create_task(run_backfill())
    try:
        yield
    finally:
        for task in (cleanup_task, md5_task):
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        await stop_active_jobs()
        from .boorus import close_media_client

        await close_media_client()
        from .core import get_engine
        from .system import exit_if_restarting, restart_pending

        if restart_pending():
            # Close the database cleanly; the process ends without the usual teardown.
            await get_engine().dispose()
            exit_if_restarting()


app = FastAPI(
    title=settings.app_name,
    description="A lightweight, local booru-style image/video gallery",
    version=APP_VERSION,
    lifespan=lifespan,
)

# CORS middleware. Restricted to local origins by default (see
# settings.cors_origins). Login uses an httpOnly session cookie, so credentials
# must be allowed; cors_origin_list is always an explicit list (never "*"), so
# this is safe. Widen NEKO_CORS_ORIGINS only if you deliberately serve the web
# UI to another device's browser.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)



class RefuseUnsafePagePaths:
    """Answers 404 to a web app address that could name a file outside its folder.

    These routes need no login, and on Windows merely looking up a path such as
    \\\\host\\share contacts that host, so the check comes before any file access.
    API paths pass: a tag name may hold these characters.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] == "http" and not path.startswith("/api/") and (
            any(char in path for char in "\\:\0") or "//" in path or ".." in path.split("/")
        ):
            await JSONResponse({"detail": "Not found"}, status_code=404)(scope, receive, send)
            return
        await self.app(scope, receive, send)


app.add_middleware(RefuseUnsafePagePaths)

# Include routers (must be before static file serving)
app.include_router(auth_router.router)
app.include_router(upload_files.router)
app.include_router(upload_jobs.router)
app.include_router(posts.router)
app.include_router(tags_router.router)
app.include_router(pools.router)
app.include_router(notes.router)
app.include_router(comments.router)
app.include_router(sync_router.router)
app.include_router(auto_tags.router)
app.include_router(runtime_install.router)
app.include_router(runtime.router)
app.include_router(updates.router)
app.include_router(site_imports.router)
app.include_router(booru_search.router)
app.include_router(settings_router.router)
app.include_router(stats.router)


@app.get("/api/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "ok", "service": settings.app_name}


@app.get("/api/info")
async def get_info():
    """Get server information."""
    return {
        "name": settings.app_name,
        "version": APP_VERSION,
    }


@app.get("/api/debug/paths")
async def debug_paths(current_user=Depends(get_current_admin)):
    """Debug endpoint to check frontend path resolution."""
    frozen = getattr(sys, 'frozen', False)
    bundle_dir = get_bundle_dir()

    return {
        "frozen": frozen,
        "bundle_dir": str(bundle_dir.resolve()),
        "base_dir": str(settings.base_dir.resolve()),
        "data_dir": str(settings.data_dir),
        "config_dir": str(settings.config_dir),
        "logs_dir": str(settings.logs_dir),
        "frontend_found": frontend_dist is not None,
        "frontend_path": str(frontend_dist.resolve()) if frontend_dist else None,
    }


# Honest 404 for unmatched API paths. Must be registered after every real API
# route (concrete routes match first) but before the SPA catch-all below.
# Otherwise an unknown /api route falls through to ``GET /{full_path:path}`` and
# a non-GET request returns a confusing 405 Method Not Allowed instead of 404.
@app.api_route(
    "/api/{rest:path}",
    methods=["GET", "POST", "PUT", "DELETE", "PATCH"],
    include_in_schema=False,
)
async def api_not_found(rest: str):
    from fastapi import HTTPException

    raise HTTPException(status_code=404, detail="Not found")


# Serve static files in production (must be after all API routes)
# Check if frontend build exists (relative to backend directory)
# Try multiple paths to find frontend build
def find_frontend_path():
    """Find the frontend build directory."""
    bundle_dir = get_bundle_dir()

    possible_paths = [
        Path(__file__).parent.parent.parent / "frontend" / "dist",   # Development: backend/../frontend/dist
        bundle_dir / "frontend" / "dist",                            # PyInstaller/dev bundle with dist nested
        bundle_dir / "frontend",                                     # PyInstaller bundle or build distribution
        Path(__file__).parent.parent.parent / "frontend",            # Build: nekobooru-windows/frontend
        Path(__file__).parent.parent / "frontend",                   # Alternative build path
        Path(__file__).parent.parent / "frontend" / "dist",          # Alternative dev path
    ]

    for path in possible_paths:
        path = path.resolve()
        if path.exists() and (path / "index.html").exists():
            logger.info(f"Found frontend build at: {path}")
            return path

    logger.warning("Frontend build not found. API-only mode. Tried paths:")
    for path in possible_paths:
        logger.warning(f"  - {path.resolve()}")
    return None

frontend_dist = find_frontend_path()

if frontend_dist:
    # Serve static assets
    assets_dir = frontend_dist / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")
        logger.info(f"Serving static assets from: {assets_dir}")
    else:
        logger.warning(f"Assets directory not found at: {assets_dir}")
    
    # Serve index.html for all non-API routes (must be last route)
    @app.get("/{full_path:path}")
    async def serve_frontend(full_path: str):
        """Serve frontend for all non-API routes."""
        # Don't interfere with API or media routes
        if full_path.startswith("api/") or full_path.startswith("media/"):
            from fastapi import HTTPException
            raise HTTPException(status_code=404)
        # Check if the requested path is an actual static file in frontend dist
        # and nothing outside it: this route answers without a login.
        if full_path:
            static_file = (frontend_dist / full_path).resolve()
            if static_file.is_relative_to(frontend_dist) and static_file.is_file():
                return FileResponse(str(static_file))
        # Fall back to index.html for SPA routing
        index_path = frontend_dist / "index.html"
        if index_path.exists():
            return FileResponse(str(index_path))
        from fastapi import HTTPException
        raise HTTPException(status_code=404)
