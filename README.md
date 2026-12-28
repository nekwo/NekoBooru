# NekoBooru

A lightweight, self-hosted booru-style image and video gallery application.  
Organize your personal media collection with tags, pools, favorites, and more.

Coming from 4.7.0? [docs/upgrading.md](docs/upgrading.md) says what changes and what you may have to do.

## Features

### Media Management
- Upload images (JPG, PNG, GIF, WebP) and videos (WebM, MP4)
- Drag-and-drop and copy-paste uploading
- Upload from URL
- **Browser extension**: right-click any image/video on the web and "Download to NekoBooru" (see [`browser-extension/`](browser-extension/README.md))
- Automatic thumbnail generation
- Duplicate detection via SHA256 hashing
- Up to 4 GB for each file (`NEKO_MAX_DIRECT_UPLOAD_SIZE`). Large ones go up in pieces, and go on after a lost connection or a reload

### Tagging System
- Multi-category tags (General, Artist, Character, Copyright, Meta)
- Color-coded tag categories
- Tag implications (automatic tag application)
- Tag aliases (alternate names)
- Autocomplete search

### Organization
- **Pools**: Group posts into ordered collections
- **Favorites**: Mark posts as favorites
- **Notes**: Add annotations to images
- **Comments**: Comment on posts
- **Public booru** (off by default): let anybody look at the posts you choose, without an account. See [Public Boorus](#public-boorus-optional) below
- **Other people's NekoBoorus**: add them to yours, then search, follow and import from them like any booru

### AI Auto-Tagging (optional)
- Local image/video tagging (WD/Camie/CL/PixAI/Haruka/Haruka Lite taggers, plus optional OCR/Whisper/Qwen)
- Disabled by default and **not bundled** with the app — install the AI stack only where you want it
- Offload inference to a **remote GPU worker** on your LAN so the main server stays light
- See [AI Auto-Tagging](#ai-auto-tagging-optional-1) below

### Search
- Tag-based queries: `cat dog`
- Negation: `-unwanted_tag`
- Either of two: `cat OR dog`, also with a negated one: `-cat OR dog` finds what has no cat or has a dog. `OR` joins the words on
  either side of it before the rest is added, so `cat OR dog -sketch` is a cat or a dog, and no sketch
- Filters: `safety:safe`, `type:video`, `width:>=1920`, `height:`, `fav:true`, `pool:3`, `md5:`, `sha256:`; `-` and `OR` work with them too
- The rating boxes are kept apart from the text, so nothing typed gets past them. In the API they are the parameter `hide`, e.g.
  `GET /api/posts?q=cat OR dog&hide=sketchy,unsafe`
- Sorting by date, ID, or file size
- Pagination

### Booru Search (optional)
Search other boorus from the home search bar and import what you pick.

- **Off by default.** An admin turns it on under Settings → Search and tags ("Enable booru search"). Until then nothing about it shows up in the UI and its API answers 403.
- **Sources:** a checkbox dropdown next to the search bar. NekoBooru is ticked by default; add Danbooru, Gelbooru, Safebooru, e621 / e926, Sankaku or a NekoBooru you saved to aggregate their results with your library's. Results are grouped by source, or interleaved with a toggle, and each section shows "page X of Y" (`~` marks an estimate for e621 and Sankaku).
- **Page size:** the per-page dropdown's "Default" uses each booru's own page size (Danbooru 20, e621 75, Sankaku 20, Gelbooru/Safebooru 42); a number applies to every ticked source, capped at each site's maximum.
- **What talks to whom:** Danbooru, e621 and Sankaku are queried straight from your browser. Gelbooru and Safebooru don't allow that, so the server relays their searches (`/api/booru-search/*`). Thumbnails load first; full-size media loads only when you open a post or import it.
- **Gelbooru needs an API key:** save your Gelbooru user ID and API key in Settings (or set `GELBOORU_USER_ID` / `GELBOORU_API_KEY`); without them the Gelbooru source is disabled.
- **Query limits:** anonymous Danbooru allows two terms and Sankaku four. Extra terms are dropped in order and listed in the section header, and the safety filter is always re-applied on your side.
- **Importing:** hold to select posts across your library and the boorus. The batch panel's Import card downloads the selected remote posts at original resolution with their tags, categories, rating and source, optionally auto-tags them or adds them to a pool, and swaps them into your selection as library posts. Posts already in your library are recognized and only get their tags merged.
- **Update tags:** a booru's results show the thumbnail of your own copy where you have one, and a button that adds the tags the booru has now to those posts. It removes none.
- **Rate limits:** downloads are paced (1.5 s apart) and back off on 429/503, honoring `Retry-After`; searches share a per-site request budget.

### Public Boorus (optional)
Show some of your posts to everybody, look at what others show, or let one person see your whole library. All of it is off until somebody turns it on.

- **Opening one:** an admin allows publishing under Settings → Public booru. Each account can then open one booru for its own library, at `/b/<name>`: it chooses the ratings and the tags a post must or must not have, and sees exactly those posts before anything goes live. Files are sent without what a camera wrote into them, such as the place and time. The server library can have one, too.
- **Visitors** search and page through it without an account. "Add to my NekoBooru" takes them to their own server, which asks before it adds anything.
- **Boorus page:** add a booru by its address, after a preview. It is then a source in the home search, with its posts' own pages, "in library" marks and imports. *Find more* shows this server's list and what the owners of your boorus added; *New* collects what is new in the searches you follow, about once an hour. Your browser only ever talks to your own server, so the other one does not learn who is looking. It needs booru search to be on.
- **Being found:** a booru is in no list by itself. Its owner can have it named among this server's boorus, show which boorus they added, or ask the admin of another server to put it on theirs. Applications are signed with the server's key, and an admin decides on each one.
- **Private invites:** if the admin allows them, a link lets one person on another NekoBooru look at a whole library and import from it. It works once, can be taken back at any time, and changes nothing here.
- **For programs:** `GET /api/public/v1/boorus/<name>/posts` and what is around it answer without a sign-in, to any website.
- **Many visitors:** put a CDN in front of the server ([docs/hosting.md](docs/hosting.md#with-a-cdn-in-front)), or have only the pictures come from one: Settings → Server → Image CDN makes signed links that run out ([docs/object-storage-and-cdn.md](docs/object-storage-and-cdn.md)).

### Interface
- Grid-based gallery view
- Lightbox media viewer
- Dark/light theme toggle
- Responsive design

## Tech Stack

**Backend**: FastAPI, SQLAlchemy, SQLite, Pillow, FFmpeg (optional)

**Frontend**: Vue.js 3, Vite, Pinia, Vue Router

## Quick Start

### Prerequisites
- Python 3.10+
- Node.js 22.22.2 or newer, and npm
- FFmpeg (optional, for video thumbnails)

### Development

**Windows:**
```batch
start-dev.bat
```

**Linux / macOS:**
```bash
chmod +x start-dev.sh
./start-dev.sh
```

### Production

**Windows:**
```batch
start.bat
```

**Linux / macOS:**
```bash
chmod +x start.sh
./start.sh
```

### Access
- Frontend: http://localhost:5173 (dev) or http://localhost:8772 (prod)

## Manual Setup

### Backend
```bash
# Create virtual environment
python -m venv venv

# Activate (Windows)
venv\Scripts\activate

# Activate (Linux/macOS)
source venv/bin/activate

# Install dependencies
pip install -r backend/requirements.txt

# Run server
cd backend
python run.py
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

## Project Structure

```
nekobooru/
├── backend/
│   ├── app/
│   │   ├── main.py        # FastAPI app
│   │   ├── core/          # Configuration, database, shared basics
│   │   ├── models/        # SQLAlchemy models
│   │   ├── accounts/      # Sign-in, tokens, sharing
│   │   ├── media/         # FFmpeg, thumbnails, stored files
│   │   ├── boorus/        # Calls to outside boorus
│   │   ├── tags/          # Tags, aliases, categories
│   │   ├── ai/            # Auto-tagging
│   │   ├── library/       # Posts, search, pools, notes, comments
│   │   ├── publishing/    # Published boorus, the public API
│   │   ├── uploads/       # Uploads, imports, upload jobs
│   │   ├── sync/          # Sync with the Android app
│   │   ├── system/        # Settings, updates, diagnostics
│   │   └── web/           # Serving the web app
│   ├── run.py             # Dev server
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── api/           # Calls to the server
│   │   ├── ui/ media/ account/ boorus/ tags/ ai/ posts/ pools/   # Shared by the screens
│   │   ├── post/ upload/ gallery/ explore/ stats/ settings/ visitor/   # The screens
│   │   └── app/           # Header and router
│   └── package.json
├── data/                  # Media storage
│   ├── posts/             # Original files
│   ├── thumbs/            # Thumbnails
│   └── nekobooru.db       # Database
└── config/
    └── settings.json      # User settings
```

## API Endpoints

| Endpoint | Description |
|--------|-------------|
| GET /api/posts | List posts with search and pagination |
| POST /api/uploads | Upload a file |
| GET /api/tags | List tags |
| GET /api/pools | List pools |
| GET /api/settings/dashboard | Library statistics |
| GET /api/public/v1/boorus/&lt;name&gt;/posts | Posts of a published booru; needs no sign-in |

With `NEKO_API_DOCS=true` the server shows the full API documentation at `/docs`.

## Configuration

### Environment Variables
```bash
NEKO_PORT=8772      # Backend port
NEKO_HOST=0.0.0.0   # Backend host
NEKO_DEBUG=True     # Debug mode
NEKO_SETUP_CODE=...  # Asked for when creating the first account on a server others can reach (default: see the log)
NEKO_TRUSTED_PROXIES=127.0.0.1  # Reverse proxies or CDN in front, believed about the visitor's address and HTTPS
NEKO_MAX_DIRECT_UPLOAD_SIZE=4294967296  # Largest file one upload or link may bring, in bytes
NEKO_MAX_MEDIA_PIXELS=200000000         # Largest picture or video frame, width x height
NEKO_MAX_VIDEO_SECONDS=43200            # Longest video
NEKO_MAX_MEDIA_STREAMS=32               # Most tracks in one video
NEKO_MEDIA_TOOL_MEMORY_MB=8192          # Memory one FFmpeg may use (Windows and Linux; 0: no limit)
NEKO_YTDLP_MEMORY_MB=1024               # The same for one yt-dlp, without the FFmpeg it starts
NEKO_MAX_UNFINISHED_UPLOAD_JOBS=100     # Unfinished uploads one account may have
NEKO_MIN_FREE_DISK_MB=1024              # Uploads and downloads are refused below this much free disk (0: never)
NEKO_S3_ENDPOINT, _BUCKET, _REGION, _KEY_ID, _SECRET, _PREFIX  # Pictures in an object storage
```

Keeping pictures in an object storage, and having visitors load them through a CDN (both experimental, not tried on a real provider yet):
[docs/object-storage-and-cdn.md](docs/object-storage-and-cdn.md).

### Settings
The data directory can be configured in the Settings page or by editing `config/settings.json`.

## AI Auto-Tagging (optional)

AI tagging is **off by default and not part of the base install or the shipped binary** — the model
stack (torch/CUDA, onnxruntime, transformers) is large, so you install it only where you want it.

### Install the AI runtime
The easiest way is the installer script, which creates/uses the project venv,
installs everything, and verifies torch/onnxruntime. On Windows the NVIDIA packages need
Python 3.11 or newer; Python 3.10 is enough for CPU only, and on Linux and macOS:
```bash
# Windows (auto-detects the GPU and installs the matching stack):
.\install-ai.ps1            # auto: standard / legacy / CPU based on the GPU
.\install-ai.ps1 -CPU       # force CPU only
.\install-ai.ps1 -Legacy    # force older Pascal GPU (GTX 10-series, CUDA 12.6)
.\install-ai.ps1 -GPU       # force standard CUDA 12.8
# Linux / macOS:
./install-ai.sh             # auto-detect
./install-ai.sh --cpu / --legacy / --gpu
```
The installer is idempotent and self-healing: it detects the GPU's compute
capability via `nvidia-smi` (7.0+ → CUDA 12.8, 6.x Pascal → CUDA 12.6, else CPU),
skips work if the right build is already present, and if an installed build can't
launch a kernel on your GPU it uninstalls it and installs the correct one (auto
falling back standard → legacy → CPU).
Run it again after updating NekoBooru: it then updates the AI packages to the
versions this release asks for (transformers 5 since December 2026).
Or install manually into the Python environment running NekoBooru:
```bash
# NVIDIA GPU (CUDA 12.8):
pip install -r backend/requirements-tagger.txt
# Older Pascal GPU — GTX 10-series / sm_61 (CUDA 12.6):
pip install -r backend/requirements-tagger-legacy.txt
# CPU only (slower; large models may be impractical):
pip install -r backend/requirements-tagger-cpu.txt
```
Then open **Settings → AI tagging**, toggle **Enable AI features**, and download the models you want.
The web UI also shows these commands and a CPU/GPU picker when the runtime isn't installed yet.

### CL Tagger v2 (gated model)
[CL Tagger v2](https://huggingface.co/cella110n/cl_tagger_v2) is a SigLIP2-based Danbooru tagger with a
108k-tag vocabulary (characters, copyrights, general, rating). It is **gated**, so before downloading it:

1. Open the model page while signed in to Hugging Face and accept its licence (approval is automatic).
2. Create a Hugging Face access token and save it under **Settings → AI tagging → Hugging Face token**.
3. Download **CL Tagger v2** from the model registry (~2.3 GB; it is excluded from *Download all* because
   the download fails for anyone who has not accepted the licence).

Its thresholds are floored at 0.55 — the value the model card recommends — regardless of the lower
app-wide general/character thresholds, because a 108k-tag vocabulary over-tags badly below that.

### Haruka Tagger
[Haruka Tagger](https://huggingface.co/KaraKaraWitch/haruka-tagger) is an EVA02-B/14 Danbooru tagger with
a 98,782-tag vocabulary that includes characters, copyrights and ~38k artists. NekoBooru runs its ONNX
export (~835 MB). Artist tags use the model card's 0.25 threshold; the others follow the app-wide
thresholds.

**Haruka Lite** is the same model for machines with little memory, made from
[haruka-compressed](https://huggingface.co/alpindale/haruka-compressed) (~190 MB). Its weights stay at
8 bits while it runs, so it takes about a third of the memory, with nearly the same tags. On an
NVIDIA GPU it is about as fast as the full model, on a CPU slower. Turn on one of the two, not both; *Download all* leaves Haruka Lite out.

- The first load rewrites the download for onnxruntime, which takes some seconds and another ~235 MB of disk.
- On a GPU it calculates in half precision. **Settings → AI tagging → Where AI runs** has a switch for full
  precision, which is slower and changes few tags, if any.
- It needs onnxruntime 1.23 or newer. If yours is older, install the AI runtime again.

### Benchmark tagging speed
To see how fast tagging runs on your hardware (and the GPU vs CPU speedup), run
the benchmark with the venv that has the AI stack:
```bash
# Windows
venv\Scripts\python.exe benchmark-tagger.py
# Linux / macOS
venv/bin/python benchmark-tagger.py
```
It times the default WD tagger (preprocess + inference) on CPU and GPU and prints
per-image latency, throughput, and projected times for bulk runs. Use
`--images <folder>` to benchmark your own files, or `--device cpu|gpu|both`.

> **ONNX taggers on the GPU:** `onnxruntime-gpu` ships no CUDA libraries of its own — it loads
> cuDNN 9 and the CUDA 12 runtime by name at session creation. Those DLLs already come with the
> `torch` wheel, but on Windows they sit in a directory Windows never searches, so without help
> onnxruntime reports *"Require cuDNN 9.\* and CUDA 12.\*"* and every ONNX tagger (WD, Camie, CL,
> PixAI, Haruka, Haruka Lite) silently runs on CPU. NekoBooru preloads them automatically from the installed torch (or
> `nvidia-*`) wheels, so no separate CUDA Toolkit or cuDNN install is needed.

> **Older NVIDIA GPUs:** PyTorch's default CUDA 12.8 builds dropped Maxwell/Pascal/Volta
> support, so on a GTX 10-series card (e.g. 1060, `sm_61`) the standard GPU install fails
> with *"no kernel image is available for execution on the device"*. Use the **Legacy**
> option above (CUDA 12.6 wheels, which still include `sm_61`). Maxwell cards (GTX 9-series,
> `sm_50/52`) aren't in CUDA 12.6 either — use the CPU stack there.

> **Packaged Windows note:** the shipped Windows `nekobooru.exe` still keeps
> torch/onnxruntime/transformers out of the main frozen process, but the
> installer can create a managed local AI worker venv. Local AI requests are
> forwarded to that worker, while source checkouts can still run AI directly or
> through a [remote GPU worker](#remote-gpu-worker-run-inference-on-another-machine).

### Remote GPU worker (run inference on another machine)
If your GPU is on a different LAN machine, keep the main server light and offload tagging to a **worker**:

1. **On the GPU machine**, run a normal NekoBooru instance with the AI stack installed
   (`pip install -r backend/requirements-tagger.txt`), reachable on the LAN
   (`NEKO_HOST=0.0.0.0`), and set a shared secret:
   ```bash
   NEKO_TAGGER_WORKER_TOKEN=<your-secret>
   ```
   Download/load the models there via its own **Settings → AI tagging**.
2. **On the main server**, go to **Settings → AI tagging → Where AI runs**, enable
   **Run AI on another computer**, enter the worker address (e.g. `http://192.168.1.50:8772`) and the
   same token, then click **Save and test**.

All tagging (uploads, per-post, and bulk backfill jobs) is then forwarded to the worker's
`/api/auto-tags/infer` endpoint. If the worker is offline, uploads are still saved — just untagged —
and you'll see a warning. The token is required: without one a worker answers only calls from its own
machine.

## Building for Distribution

**Windows:**
```batch
build-windows.bat
```

**Linux:**
```bash
./build-ubuntu.sh [version]
```

## Hosting for Others

A container image, HTTPS, Compose and Kubernetes examples, backup and restore: [docs/hosting.md](docs/hosting.md).

## Installing as a Service (Linux)
```bash
sudo bash install-service.sh [username]
sudo systemctl enable nekobooru
sudo systemctl start nekobooru
```

## License
