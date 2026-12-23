# Hosting NekoBooru for others

How to run NekoBooru on a server that other people reach over the internet. For your own
computer or home network, [README.md](../README.md) is enough; for a systemd service
without containers, [README-SERVICE.md](../README-SERVICE.md).

The example files are in [hosting/](hosting/).

## What you need

- A Linux server with a disk of its own, and about 4 GB of memory, with the limits that the
  examples set (see [Memory](#memory)).
- A name that points to it, such as `booru.example.com`. HTTPS needs one.
- Docker with Compose, or Kubernetes.

**One copy, one disk.** The database is SQLite in WAL mode, a file that one server on one
machine works on.

- Never run two copies on the same data, not even for a moment during an update: stop the
  old one first. The files here do.
- Never put `/data` on a network share (NFS, SMB, EFS and the like). WAL needs memory that
  the programs using the file share, which a share cannot give, and the database breaks.
  An attached disk is fine, also a cloud provider's (EBS, Persistent Disk, a Hetzner volume).
- Keep all of `/data` on one disk. Finished files are moved from the cache into the library.

## The image

`ghcr.io/m0nnnna/nekobooru` comes with each release, for amd64 and arm64: `latest`, or a
version such as `4.7.0`. (It carries the name of the repository a release is made in.) To
build it yourself, run `docker build -t nekobooru .` in the repository and use that name in
the examples.

It has the app, the web app and FFmpeg. It runs as user 1000, not as root, and everything
that changes is under `/data`:

| Folder | What | In the backup |
|---|---|---|
| `/data/nekobooru.db` | the database | yes, but [not by copying it](#backup) |
| `/data/posts` | the pictures and videos | yes |
| `/data/thumbs` | their thumbnails | yes |
| `/data/config` | settings, this server's key, and cookies for video sites | yes, and keep them secret |
| `/data/backups` | copies of the database | they are one |
| `/data/uploads`, `/data/cache`, `/data/tmp`, `/data/logs` | work in progress | no |
| `/data/models`, `/data/runtimes` | downloaded AI models | no |

The app does not update or restart itself there, nor install anything (`NEKO_MANAGED`): a new
version is a new image.

## With Docker Compose

1. Put [compose.yaml](hosting/compose.yaml) and [Caddyfile](hosting/Caddyfile) in a folder on
   the server.
2. Beside them, write `.env`:

   ```
   SITE=booru.example.com
   SETUP_CODE=something only you know
   ```

3. Make the folder for the data, for user 1000, and start:

   ```bash
   mkdir data && sudo chown 1000:1000 data
   docker compose up -d
   docker compose ps          # "healthy" after a few seconds
   ```

4. Open `https://booru.example.com`. It asks for the setup code and makes the first account,
   which is an admin.

**Update:** make a [backup](#backup), then `docker compose pull && docker compose up -d`. If a
version changes the tables, the app first copies the database to `/data/backups`, and does not
start when that fails. To go back to an older version, restore that copy: an older app cannot
use a newer database.

**Something is wrong:** `docker compose logs nekobooru`.

## With Kubernetes

[kubernetes.yaml](hosting/kubernetes.yaml) has a disk, one copy of the app and a service. Change
what is marked `CHANGE`, then `kubectl apply -f kubernetes.yaml`, and send your ingress to the
service `nekobooru`.

- `replicas: 1` and `strategy: Recreate` are what keeps the database whole. Do not use a
  rolling update or an autoscaler.
- The disk is `ReadWriteOnce` and must not be a network share. Where the driver has it,
  `ReadWriteOncePod` is stricter still.
- `/api/health/ready` answers 503 while the database cannot be read: visitors wait. `/api/health`
  only says that the process answers; the liveness probe uses that one, as a restart does not
  mend a disk.
- Let the ingress pass large uploads and slow answers. For ingress-nginx:
  `proxy-body-size: "0"` and `proxy-read-timeout: "300"`.

## HTTPS

Without HTTPS anyone on the way can read passwords. Caddy, in the Compose example, gets and renews the certificate; ports 80
and 443 have to be reachable. Any other proxy will do if it

- sends `X-Forwarded-For` and `X-Forwarded-Proto`, and passes on `Host` as the browser sent it: that is
  how changes that another website asks for are told apart and refused,
- lets uploads through (4 GB unless you change the limit) and does not hold back answers, which
  carry the progress of uploads. It needs no limit of its own: NekoBooru takes files only from who
  is signed in, and refuses any other request above 2 MB (8 MB where the phone sends whole pools),
- waits at least 100 seconds for an answer.

Do not make port 8772 public as well.

### Who is believed about the visitor

Behind a proxy every visitor seems to come from the proxy. `NEKO_TRUSTED_PROXIES` lists the
proxies whose word about the visitor counts. Without it, sign-in cookies are not marked as
HTTPS only, and all visitors share one limit on wrong passwords. List only machines of yours:
whoever is on it can claim to be anyone.

### With a CDN in front

The CDN is one more proxy, so both have to know it. For Cloudflare, with its
[address ranges](https://www.cloudflare.com/ips/):

- Caddy: put this at the top of the Caddyfile

  ```
  {
  	servers {
  		trusted_proxies static 173.245.48.0/20 103.21.244.0/22
  	}
  }
  ```

  with all the ranges, not only these two;
- NekoBooru: the same ranges in `NEKO_TRUSTED_PROXIES`, after the one for Caddy.

So that nobody goes around the CDN, set `NEKO_ORIGIN_SECRET` to a long random text and have the
CDN add it to every request as the header `X-Origin-Secret`. Without it the server answers 403;
only the two health addresses stay open.

CDNs have limits of their own, such as 100 MB for one upload and 100 seconds for one answer on
Cloudflare's free plan. The app and the extension send larger files in pieces of 16 MB, have the
AI tag a post after it was saved, and have files from 64 MB on saved, and links that take longer than
20 seconds downloaded, in the background. So does the Android app from 4.9.0 on;
older ones send a file, and have it saved, in one request each.

## Settings of the server

As environment variables. The image already sets where files are, `NEKO_HOST` and `NEKO_MANAGED`.

| Variable | Set it to | If you do not |
|---|---|---|
| `NEKO_SETUP_CODE` | what making the first account asks for | a random one, in the log once somebody opens the page |
| `NEKO_TRUSTED_PROXIES` | your proxies' addresses or ranges, with commas | nobody is believed |
| `NEKO_HTTPS_ONLY` | `true`, once HTTPS works: browsers then refuse plain HTTP for a year | plain HTTP stays possible |
| `NEKO_ORIGIN_SECRET` | what the CDN sends as `X-Origin-Secret` | everyone is answered |
| `NEKO_MEDIA_TOOL_MEMORY_MB` | memory for one FFmpeg, see [Memory](#memory) | 8192 |
| `NEKO_YTDLP_MEMORY_MB` | memory for one yt-dlp, see [Memory](#memory) | 1024 |
| `NEKO_MIN_FREE_DISK_MB` | below this much free disk uploads are refused | 1024 |
| `NEKO_MAX_DIRECT_UPLOAD_SIZE` | the largest file one upload or link may bring, in bytes | 4 GB |
| `NEKO_MAX_UPLOAD_SIZE` | the size of a clip that the upload page makes ready for X, in bytes | 100 MB |
| `NEKO_MAX_UNFINISHED_UPLOAD_JOBS` | unfinished uploads per account | 100 |
| `NEKO_MAX_MEDIA_PIXELS`, `NEKO_MAX_VIDEO_SECONDS`, `NEKO_MAX_MEDIA_STREAMS` | what a picture or video may be; for the pixels see [Memory](#memory) | 200 million, 12 hours, 32 |
| `NEKO_THUMB_CACHE_MB` | with object storage, room for recent thumbnails on this disk | 512 |
| `NEKO_TAGGER_WORKER_URL` | where the machine that does the [AI tagging](#ai-tagging) is, such as `http://10.0.0.7:8772` | no other machine does it |
| `NEKO_SESSION_TTL_DAYS` | how long somebody stays signed in | 30 |

### Memory

The app itself needs some 500 MB. On top of that come, each at its worst:

- **FFmpeg**, `NEKO_MEDIA_TOOL_MEMORY_MB` for each one running. That is two conversions at a time,
  one for an account; two looks at new videos and their thumbnails, which are short and take far
  less than a conversion; and up to four video downloads, which join picture and sound at the end.
- **yt-dlp**, `NEKO_YTDLP_MEMORY_MB` for each of those four downloads. It usually takes some 100 MB.
- **Pictures**, when their thumbnail is made: at most four usual ones at a time with up to 250 MB
  each, and one larger one. At 200 million pixels that one takes up to 1.4 GB, and as a WebP
  3.2 GB; `NEKO_MAX_MEDIA_PIXELS` makes it less in proportion.

All of it at once is unlikely, but one large file is enough to go over a tight limit, and then the
container is started again. The examples give 4 GB, 1500 MB for one FFmpeg, 500 MB for one yt-dlp, and 110 million pixels,
which every phone's usual pictures keep to: 1.8 GB for the worst WebP.

Leave these alone on a public server: `NEKO_ALLOW_PRIVATE_FETCH` would let people reach your
own network through it, `NEKO_API_DOCS` shows the API's documentation to everyone, and
`NEKO_DEBUG` fills the log.

## Before you let others in

In Settings, as the admin. "Other people use this server" shows what is only for that; it turns on by
itself once something of it is in use.

- **Who can make an account:** nobody, people with a code from you, or everyone. It starts with
  nobody. Before everyone can, new accounts need a storage limit.
- **What a new account starts with:** its storage limit and what it may do, set in the same place on the
  Users page. It counts for the accounts people make themselves and for those you add.
- **Terms of use:** write them and switch them on. Whoever signs up sees them.
- **Each account:** how much room it gets, which files that wait to become posts take too, and whether it may search other boorus, have the
  server fetch links, use the AI, and add to the server library.
- **Deleted posts** keep their files, so that they can be restored, and count towards the room of
  whoever added them. Have the files removed some days after the deletion, or the disk only fills.
- **Reports** and removing and blocking files: look in now and then.

One account gets at most two downloads and one conversion at a time, so that it cannot keep
the server from the others. All together get four downloads and two conversions. Who waits longer
than half a minute for one is told that the server is busy; upload jobs, and the check and thumbnail
of every new file, wait as long as it takes.

The cookies for video sites are somebody's login. They are used for the downloads of admins only,
unless you switch on "Use them for every account's downloads".

## AI tagging

The image has no AI packages; they are several times its size. Either

- let another machine do it, best one with a graphics card:
  [Remote GPU worker](../README.md#remote-gpu-worker-run-inference-on-another-machine). With
  `NEKO_MANAGED`, as in the image, only `NEKO_TAGGER_WORKER_URL` says where it is, not the settings
  page; or
- build an image that has them, and use that:

  ```dockerfile
  FROM ghcr.io/m0nnnna/nekobooru:4.7.0
  USER root
  RUN pip install --no-cache-dir -r requirements-tagger-cpu.txt
  USER 1000:1000
  ```

Then switch it on in Settings. The models are downloaded to `/data/models`. This image has not
been tried by us; it needs more memory than the examples give.

## Backup

Three things: the database, the pictures, the settings. **The database first**, then the
pictures: what is added in between is then a file too many, not a post without its file.

**1. The database.** Do not copy `nekobooru.db` while the server runs; the newest changes are in
a second file, and the copy may be broken. This makes a whole copy and prints its name:

```bash
docker compose exec -T nekobooru python /app/packaging/container/backup.py
# /data/backups/nekobooru-by-hand-20261222-184228-832347.db
```

The app makes such copies itself before an upgrade and before every tagging job that changes
posts; without room for the copy the job does not start. It keeps the ten newest you made, the
ten newest from before jobs with the newest of each of the last seven days that have one, and three from
before upgrades, on the same disk: they help against
a mistake, not against a lost disk.

**2. Pictures and settings, and the copy, to another machine.** Files in `posts` never change, so
only new ones are sent. As a script that root's crontab runs every night:

```bash
#!/bin/sh
set -e
cd /srv/nekobooru
docker compose exec -T nekobooru python /app/packaging/container/backup.py
rsync -a data/backups data/posts data/thumbs data/config backup@other.example.com:nekobooru/
```

Keep a copy of `compose.yaml`, the Caddyfile and `.env` as well.

(`--delete` is left out on purpose: a picture deleted by mistake is still there. The database
has passwords' hashes, and `config` may have keys: whoever has the backup has those.)

**Every change instead of every night:** [Litestream](https://litestream.io) copies the database
to object storage as it changes. [litestream.yaml](hosting/litestream.yaml) adds it to the
Compose example; we have not run it ourselves. Pictures still need step 2.

## Restore

Try it once before you need it. We did on 2026-12-22, both ways below, with a server run from
the source, a picture and a video: posts, files, thumbnails and sign-in were back. GitHub does
the first way with every new image.

**On a new server**, from the backup:

1. Put the Compose files in place and make the folder: `mkdir data`.
2. Bring the backup back, and give the newest copy of the database its name:

   ```bash
   rsync -a backup@other.example.com:nekobooru/ data/
   cp "$(ls -t data/backups/*.db | head -n 1)" data/nekobooru.db
   sudo chown -R 1000:1000 data
   ```

3. `docker compose up -d`, sign in, and look at a picture and a video.

**On the same server**, back to an earlier state:

1. `docker compose down`
2. Remove all three files of the database. The other two belong to the old one and would spoil
   the restored one:

   ```bash
   sudo rm -f data/nekobooru.db data/nekobooru.db-wal data/nekobooru.db-shm
   sudo cp data/backups/nekobooru-by-hand-20261222-184228-832347.db data/nekobooru.db
   sudo chown 1000:1000 data/nekobooru.db
   ```

3. `docker compose up -d`

Pictures added since that copy stay on the disk, or in the object storage, without a post: the
server never removes a file it finds without one, so nothing is lost if you go back again. Posts deleted for good since are
back without their file, unless you bring `posts` back too.

**From Litestream**, instead of the copy: with the server stopped and the three files removed,

```bash
docker compose -f compose.yaml -f litestream.yaml run --rm litestream \
  restore -o /data/nekobooru.db s3://my-bucket/nekobooru
```

## Moving an existing library here

Stop the old server. Copy what is in its `data` folder into the new `data`, and its `config`
folder to `data/config`. Then `sudo chown -R 1000:1000 data` and start. All accounts stay.

## Pictures through a CDN

Optional, off, and experimental: not tried with a real CDN yet. Visitors then load pictures from a CDN by links that run out, set up under
Settings: [Pictures through a CDN](object-storage-and-cdn.md#pictures-through-a-cdn).

## Object storage

Optional, off, and experimental: not tried with a real provider yet. Pictures are then kept in a bucket (S3 and alike) in place of `/data/posts` and
`/data/thumbs`: [Object storage](object-storage-and-cdn.md#object-storage). Back that bucket up
too; the steps above copy only what is under `/data`.

## How many visitors

Measured in December 2026 with a library of 100,000 posts (2 million tags on them) on a desktop computer
with Windows and an SSD, the visitors on the same computer. Each one opened a page of a public booru with its
42 thumbnails, looked at it for 3 to 9 seconds, often opened a post, and went on; nobody waited less.

| Clicking around at the same moment | A page, half of them | A page, slowest 5% | A thumbnail, half of them |
|---|---|---|---|
| 25 | 0.1 s | 0.7 s | 0.05 s |
| 50 | 0.3 s | 2.5 s | 0.1 s |
| 75 | 0.5 s | 6 s | 0.2 s |
| 100 | 3.4 s | 10 s, and some connections were refused | 0.3 s |

So one server is comfortable with about 50 people clicking at the same moment, which is many more on the
site: most of them are looking at a picture. It answers about 150 requests a second, whatever they are for, and
took 240 MB of memory. More processors do not help much, faster ones do.

Nine of ten requests are thumbnails. A CDN in front of the site answers those of public boorus by itself, as their
answers allow it to for five minutes; that is the first thing to add when it gets slow
([Object storage and CDN](object-storage-and-cdn.md)).
