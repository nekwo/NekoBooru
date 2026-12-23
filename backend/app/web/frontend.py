"""Serving the built web app, and what no API endpoint answers."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from ..accounts import get_current_admin
from ..core import get_bundle_dir, settings
from ..publishing import find_booru_page
from .static_files import AssetFiles, PageFiles

logger = logging.getLogger(__name__)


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


def find_frontend_path():
    """Find the frontend build directory."""
    bundle_dir = get_bundle_dir()
    backend = Path(__file__).resolve().parents[2]
    root = backend.parent

    possible_paths = [
        root / "frontend" / "dist",   # Development: backend/../frontend/dist
        bundle_dir / "frontend" / "dist",                            # PyInstaller/dev bundle with dist nested
        bundle_dir / "frontend",                                     # PyInstaller bundle or build distribution
        root / "frontend",            # Build: nekobooru-windows/frontend
        backend / "frontend",                   # Alternative build path
        backend / "frontend" / "dist",          # Alternative dev path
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


def install_frontend(app: FastAPI) -> None:
    """Add the web app's routes. Call it last: they answer everything still unanswered."""
    app.add_middleware(RefuseUnsafePagePaths)
    frontend_dist = find_frontend_path()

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
        raise HTTPException(status_code=404, detail="Not found")

    if frontend_dist:
        # Serve static assets
        assets_dir = frontend_dist / "assets"
        if assets_dir.exists():
            app.mount("/assets", AssetFiles(directory=str(assets_dir)), name="assets")
            logger.info(f"Serving static assets from: {assets_dir}")
        else:
            logger.warning(f"Assets directory not found at: {assets_dir}")

        pages = PageFiles(directory=str(frontend_dist))

        @app.get("/b/{name}", include_in_schema=False)
        @app.get("/b/{name}/{rest:path}", include_in_schema=False)
        async def serve_booru_page(name: str, rest: str = ""):
            """The web app at a published booru's address, saying in its head whose page it is.

            Browser extensions know a NekoBooru by the tag, and search engines run no scripts.
            """
            booru = await find_booru_page(name)
            names = {"nekobooru-booru": booru.name} if booru else {}
            if not booru or not booru.search_engines:
                names["robots"] = "noindex, nofollow"
            return pages.page_about(
                frontend_dist / "index.html", booru.title if booru else None, names, 200 if booru else 404
            )

        # Serve index.html for all non-API routes (must be last route)
        @app.get("/{full_path:path}")
        async def serve_frontend(full_path: str, request: Request):
            """Serve frontend for all non-API routes."""
            # Don't interfere with API or media routes
            if full_path.startswith("api/") or full_path.startswith("media/"):
                raise HTTPException(status_code=404)
            # Check if the requested path is an actual static file in frontend dist
            # and nothing outside it: this route answers without a login.
            if full_path:
                static_file = (frontend_dist / full_path).resolve()
                if static_file.is_relative_to(frontend_dist) and static_file.is_file():
                    return pages.file_response(static_file, static_file.stat(), request.scope)
            # Fall back to index.html for SPA routing
            index_path = frontend_dist / "index.html"
            if index_path.exists():
                return pages.file_response(index_path, index_path.stat(), request.scope)
            raise HTTPException(status_code=404)
