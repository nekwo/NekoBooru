#!/usr/bin/env python
"""Development server launcher for NekoBooru."""

import uvicorn
from app.core import settings

if __name__ == "__main__":
    print(f"\n{'='*50}")
    print(f"  {settings.app_name} - Development Server")
    print(f"{'='*50}")
    print(f"  URL: http://localhost:{settings.port}")
    if settings.api_docs:
        print(f"  API Docs: http://localhost:{settings.port}/docs")
    print(f"  Database: {settings.database_path}")
    print(f"{'='*50}\n")

    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=True,
        reload_dirs=["app"],
        access_log=False,
        proxy_headers=False,  # core/visitor.py decides which proxy to believe
        timeout_graceful_shutdown=5,
    )
