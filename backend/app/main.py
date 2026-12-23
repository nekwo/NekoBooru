import asyncio
import gc
import logging
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware

from .ai_runtime_link import link_ai_runtime
from .core import APP_VERSION, get_engine, settings, watched

# Every launcher imports this module, including run.py's reload worker and a
# bare `uvicorn app.main:app`, which never pass through run_prod.py or
# nekobooru.py. Without it a source install whose AI stack lives in the managed
# runtimes/python-ai venv reports torch and onnxruntime missing. Idempotent.
link_ai_runtime()

from .accounts import run_for_others
from .accounts.routes import (
    account as account_routes,
    admin as admin_routes,
    auth as auth_routes,
    server_library as server_library_routes,
    sign_up,
    terms,
)
from .ai import keep_tagging
from .ai.routes import auto_tags, runtime_install
from .boorus import check_loop, close_media_client, close_other_servers
from .boorus.routes import finding, following, saved as saved_boorus, search as booru_search, site_imports
from .library import keep_clearing, keep_tidy, run_backfill, stop_optimizing
from .library.routes import comments, deleted_posts, leaving, moderation, notes, pools, posts, stats
from .media import prefer_unshimmed_media_tools
from .tags import router as tags_router
from .publishing import tidy_loop
from .publishing.routes import (
    directory,
    invites,
    moved,
    owner as publishing_routes,
    public as public_api,
    shared as shared_libraries,
)
from .uploads import cleanup_loop, recover_interrupted, stop_active_jobs, stop_imports
from .uploads.routes import files as upload_files, from_booru, jobs as upload_jobs
from .sync import router as sync_router
from .system import (
    INSTANCE,
    WatchOpenRequests,
    database_answers,
    exit_if_restarting,
    prepare_next_copy_with,
    restart_pending,
    restart_under_way,
    stop_early_for_restart,
    update_ytdlp_if_due,
)
from .system.routes import image_cdn, notices, runtime, settings as settings_router, updates
from .web import AnswerHeaders, CompressJson, LimitBody, RefuseOtherSites, RequireOriginSecret, install_frontend
from .startup import init_db, prepare_ahead

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)

prepare_next_copy_with(prepare_ahead)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown events."""
    # Before anything (yt-dlp included) starts ffmpeg.
    prefer_unshimmed_media_tools()
    if os.environ.get("NEKO_AI_WORKER"):
        # The packaged app started this one to run its models. The library is the app's, which looks after it.
        yield
        return
    # Initialize database
    await init_db()

    await update_ytdlp_if_due()
    await recover_interrupted()
    cleanup_task = asyncio.create_task(watched("Clearing out old uploads", cleanup_loop()))
    md5_task = asyncio.create_task(watched("Bringing older posts up to date", run_backfill()))
    cdn_task = asyncio.create_task(watched("Clearing deleted pictures from the image CDN", keep_clearing()))
    tidy_task = asyncio.create_task(keep_tidy())
    tagging_task = asyncio.create_task(keep_tagging())
    copies_task = asyncio.create_task(run_for_others(tidy_loop))
    follows_task = asyncio.create_task(check_loop())
    # What is loaded by now stays until the app ends. Leaving it out of later garbage
    # collections saves each full one some 150 ms, during which no request is answered.
    gc.collect()
    gc.freeze()
    stopping = asyncio.Lock()

    async def stop_everything() -> None:
        # A restart may be here first. It ends the process, so the other one waits until then.
        async with stopping:
            for task in (cleanup_task, md5_task, cdn_task, tidy_task, tagging_task, copies_task, follows_task):
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            await stop_optimizing()
            await stop_imports()
            await stop_active_jobs()
            await close_media_client()
            await close_other_servers()
            if restart_pending():
                # Close the database cleanly; the process ends without the usual teardown.
                await get_engine().dispose()
                exit_if_restarting()

    stop_early_for_restart(stop_everything)
    try:
        yield
    finally:
        await stop_everything()


app = FastAPI(
    title=settings.app_name,
    description="A lightweight, local booru-style image/video gallery",
    version=APP_VERSION,
    # Without the schema's address there are no /docs and /redoc either.
    openapi_url="/openapi.json" if settings.api_docs else None,
    lifespan=lifespan,
)

# Within CORS, so that a page of another origin that may ask can read the refusal.
app.add_middleware(LimitBody)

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
app.add_middleware(CompressJson)


# install_frontend comes after all of these: its routes answer whatever is left.
app.include_router(auth_routes.router)
app.include_router(account_routes.router)
app.include_router(admin_routes.router)
app.include_router(sign_up.router)
app.include_router(terms.router)
app.include_router(server_library_routes.router)
app.include_router(upload_files.router)
app.include_router(from_booru.router)
app.include_router(upload_jobs.router)
app.include_router(posts.router)
app.include_router(leaving.router)
app.include_router(moderation.router)
app.include_router(deleted_posts.router)
app.include_router(tags_router.router)
app.include_router(pools.router)
app.include_router(notes.router)
app.include_router(comments.router)
app.include_router(sync_router.router)
app.include_router(auto_tags.router)
app.include_router(runtime_install.router)
app.include_router(runtime.router)
app.include_router(notices.router)
app.include_router(image_cdn.router)
app.include_router(updates.router)
app.include_router(site_imports.router)
app.include_router(booru_search.router)
app.include_router(saved_boorus.router)
app.include_router(following.router)
app.include_router(finding.router)
app.include_router(settings_router.router)
app.include_router(stats.router)
app.include_router(publishing_routes.router)
app.include_router(moved.router)
app.include_router(invites.router)
app.include_router(directory.router)
app.include_router(public_api.router)
app.include_router(shared_libraries.router)


@app.get("/api/health")
async def health_check():
    """Whether the process answers at all.

    A page that waits for a restart sees by ``restarting`` whether the next copy still loads or has failed.
    """
    return {"status": "ok", "service": settings.app_name, "instance": INSTANCE, "restarting": restart_under_way()}


@app.get("/api/health/ready")
async def readiness_check(response: Response):
    """Whether visitors can be sent here: 503 when the database cannot be read."""
    ready = await database_answers()
    if not ready:
        response.status_code = 503
    return {"status": "ready" if ready else "unavailable"}


@app.get("/api/info")
async def get_info():
    """Get server information."""
    return {
        "name": settings.app_name,
        "version": APP_VERSION,
    }


install_frontend(app)
# The last one added is the outermost: what the layers inside refuse gets its headers too.
app.add_middleware(RefuseOtherSites)
app.add_middleware(RequireOriginSecret)
app.add_middleware(AnswerHeaders)
app.add_middleware(WatchOpenRequests)
