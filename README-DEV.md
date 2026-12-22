# NekoBooru Development Guide

## Quick Start

### Option 1: Start Both Servers Together (Recommended)

**Windows:**
```batch
start-dev.bat
```

**Linux/Mac:**
```bash
chmod +x start-dev.sh
./start-dev.sh
```

This will start both the backend and frontend servers automatically.

### Option 2: Start Servers Separately

**Backend (Terminal 1):**
```batch
# Windows
start.bat

# Linux/Mac
./start.sh
```

**Frontend (Terminal 2):**
```batch
# Windows
start-frontend.bat

# Linux/Mac
cd frontend && npm run dev
```

## Development URLs

- **Backend API**: http://localhost:8772
- **Frontend**: http://localhost:5173

## Troubleshooting

### "Backend server is not running" Error

If you see this error in the frontend, it means the backend server isn't running on port 8772.

**Solution:**
1. Make sure you've started the backend server using `start.bat` (Windows) or `./start.sh` (Linux)
2. Check that the backend is running by visiting http://localhost:8772/api/health
3. If the backend isn't starting, check the terminal for error messages

### "ECONNREFUSED" Proxy Error

This error means the Vite dev server can't connect to the backend.

**Common causes:**
- Backend server is not running
- Backend is running on a different port
- Firewall blocking the connection

**Solution:**
1. Ensure the backend is running on port 8772
2. Check `backend/app/core/config.py` for the port configuration
3. Verify no other application is using port 8772

### Port Already in Use

If you get a "port already in use" error:

**Backend (port 8772):**
- Change the port in `backend/app/core/config.py` or set `NEKO_PORT` environment variable
- Or stop the conflicting service

**Frontend (port 5173):**
- Change the port in `frontend/vite.config.js`
- Or stop the conflicting service

## Project Structure

```
nekobooru/
├── backend/          # FastAPI backend
│   ├── app/          # One folder per feature, see docs/backend-package-map.md
│   └── run.py        # Development server
├── frontend/         # Vue.js frontend
│   ├── src/          # One folder per feature, see docs/web-package-map.md
│   └── vite.config.js
├── browser-extension/ # MV3 extension, see docs/extension-package-map.md
├── data/             # Application data
│   ├── posts/        # Uploaded media files
│   └── thumbs/       # Thumbnail images
├── start.bat         # Backend launcher (Windows)
├── start.sh          # Backend launcher (Linux)
├── start-frontend.bat # Frontend launcher (Windows)
├── start-dev.bat     # Both servers (Windows)
└── start-dev.sh      # Both servers (Linux)
```

## API Development

The backend uses FastAPI with automatic API documentation. It is closed unless the server runs with `NEKO_API_DOCS=true`:

- **Swagger UI**: http://localhost:8772/docs
- **ReDoc**: http://localhost:8772/redoc

## Frontend Development

The frontend uses Vite for fast development:

- Hot Module Replacement (HMR) is enabled
- API requests are proxied from `/api` to `http://localhost:8772/api`
- Changes to Vue components are reflected immediately

## Environment Variables

Backend configuration can be set via environment variables with the `NEKO_` prefix:

- `NEKO_PORT` - Backend port (default: 8772)
- `NEKO_HOST` - Backend host (default: `127.0.0.1`, loopback-only — reachable only from this machine). Set to `0.0.0.0` to expose it on your LAN. Every library needs an account to open, but traffic is plain HTTP. Creating the first account then asks for a setup code, which the server writes to its log.
- `NEKO_SETUP_CODE` - The setup code for the first account, instead of a random one from the log.
- `NEKO_TRUSTED_PROXIES` - Comma-separated addresses or ranges of the reverse proxies or CDN in front of the server, e.g. `127.0.0.1,172.16.0.0/12` (default: none). Only these are believed about who the visitor is (`X-Forwarded-For`, to which the proxy must add the address it heard from) and that they came over HTTPS (`X-Forwarded-Proto`). Without it everyone behind a proxy shares one limit on wrong passwords.
- `NEKO_SESSION_COOKIE_SECURE` - Set to `true` to send the sign-in cookie over HTTPS only, always (default: only for browsers that came over HTTPS).
- `NEKO_CORS_ORIGINS` - Comma-separated browser origins allowed to call the API (default: `http://localhost:8772,http://127.0.0.1:8772,http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000`). Widen only if you serve the web UI to another device's browser.
- `NEKO_ALLOW_PRIVATE_FETCH` - Set to `true` to let pasted links point at this machine or your own network (default: off, because any account could then read your router or other devices through the server).
- `NEKO_MANAGED` - Set to `true` when something outside runs the server, such as a container (default: off): NekoBooru then refuses to update itself or yt-dlp, restart, install the AI packages or move its data folder.
- `NEKO_API_DOCS` - Set to `true` to open the API's documentation (`/docs`, `/redoc`, `/openapi.json`) to everyone who can reach the server (default: off).
- `NEKO_HTTPS_ONLY` - Set to `true` when the site is only ever reached over HTTPS (default: off): browsers then refuse plain HTTP for its address, and remember that for a year.
- `NEKO_ORIGIN_SECRET` - For a server behind a CDN: a long random text the CDN adds to every request as the header `X-Origin-Secret`. Requests without it get 403, except `/api/health` and `/api/health/ready` (default: empty, everyone is answered).
- `NEKO_DEBUG` - Debug mode (default: True)

Example:
```bash
export NEKO_PORT=8080
```
