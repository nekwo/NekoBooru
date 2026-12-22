import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .ai_runtime_link import link_ai_runtime
from .core import APP_VERSION, settings

# Every launcher imports this module, including run.py's reload worker and a
# bare `uvicorn app.main:app`, which never pass through run_prod.py or
# nekobooru.py. Without it a source install whose AI stack lives in the managed
# runtimes/python-ai venv reports torch and onnxruntime missing. Idempotent.
link_ai_runtime()

from .accounts import router as auth_router
from .ai.routes import auto_tags, runtime_install
from .boorus.routes import search as booru_search, site_imports
from .library.routes import comments, notes, pools, posts, stats
from .tags import router as tags_router
from .uploads.routes import files as upload_files, jobs as upload_jobs
from .sync import router as sync_router
from .system.routes import runtime, settings as settings_router, updates
from .web import install_frontend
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


# install_frontend comes after all of these: its routes answer whatever is left.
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


install_frontend(app)
