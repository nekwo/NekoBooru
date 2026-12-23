#!/usr/bin/env bash
# Runs an image as docs/hosting.md says to, uses it, stops it, starts it again on the same
# volume, and at last restores a backup onto a new one.
#
#   packaging/container/try-image.sh <image>
#
# Needs Docker and Python 3. Everything it makes is removed again.
set -euo pipefail

image="$1"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
name="nekobooru-try-$$"
work="$(mktemp -d)"

finish() {
    result=$?
    if [ "$result" -ne 0 ]; then
        echo "--- the container's log"
        docker logs "$name" 2>&1 | tail -n 100 || true
    fi
    docker rm --force "$name" > /dev/null 2>&1 || true
    docker volume rm "$name" "$name-restored" > /dev/null 2>&1 || true
    rm -rf "$work"
    exit "$result"
}
trap finish EXIT

fail() {
    echo "FAILED: $*" >&2
    exit 1
}

wait_until_healthy() {
    for _ in $(seq 90); do
        case "$(docker inspect --format '{{.State.Status}} {{.State.Health.Status}}' "$name")" in
            "running healthy") echo "ok: healthy"; return ;;
            running*) sleep 1 ;;
            *) fail "the container ended" ;;
        esac
    done
    fail "it never became healthy"
}

address() {
    echo "http://$(docker port "$name" 8772/tcp | head -n 1)"
}

run_on_volume() {
    docker run --detach --name "$name" \
        --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges \
        --health-interval 2s \
        --publish 127.0.0.1::8772 --volume "$1:/data" "$image" > /dev/null
    wait_until_healthy
}

run_on_volume "$name"

[ "$(docker exec "$name" id -u)" -ne 0 ] || fail "it runs as root"
echo "ok: not root"

# Without an address it says what it found, and ends with an error.
docker exec "$name" python -m yt_dlp --verbose > "$work/ytdlp" 2>&1 || true
grep -q "JS runtimes: deno" "$work/ytdlp" && grep -q "yt_dlp_ejs" "$work/ytdlp" || { cat "$work/ytdlp"; fail "yt-dlp has no JavaScript runtime"; }
echo "ok: yt-dlp can run JavaScript"

docker exec "$name" sh -c 'ffmpeg -v error -y -f lavfi -i testsrc=size=64x48:duration=1 \
    -pix_fmt yuv420p /tmp/video.mp4 && cat /tmp/video.mp4' > "$work/video.mp4"

# The code is in the log from the first time somebody asks for the sign-in page.
curl --silent --fail "$(address)/api/auth/status" > /dev/null
docker logs "$name" > "$work/log" 2>&1
code="$(sed -n 's/.*asks for this setup code: \([0-9a-f]*\).*/\1/p' "$work/log")"
[ -n "$code" ] || fail "no setup code in the log"
python3 "$here/check.py" first "$(address)" "$code" "$work/video.mp4"

started=$SECONDS
docker stop -t 30 "$name" > /dev/null
took=$((SECONDS - started))
status="$(docker inspect --format '{{.State.ExitCode}}' "$name")"
[ "$took" -lt 15 ] || fail "it took $took seconds to stop"
# 143: ended by the signal, after it had cleaned up.
[ "$status" = 0 ] || [ "$status" = 143 ] || fail "it stopped with $status"
docker logs "$name" > "$work/log" 2>&1
grep -q "Application shutdown complete" "$work/log" || fail "it did not shut down cleanly"
echo "ok: stopped cleanly within $took seconds"

docker start "$name" > /dev/null
wait_until_healthy
python3 "$here/check.py" again "$(address)" "$code" "$work/video.mp4"

copy="$(docker exec "$name" python /app/packaging/container/backup.py)"
docker stop -t 30 "$name" > /dev/null
docker rm "$name" > /dev/null
docker run --rm --volume "$name:/old:ro" --volume "$name-restored:/data" --entrypoint sh "$image" -c \
    "cp /old/${copy#/data/} /data/nekobooru.db && cp -r /old/posts /old/thumbs /old/config /data/"
echo "ok: restored $copy"
run_on_volume "$name-restored"
python3 "$here/check.py" again "$(address)" "$code" "$work/video.mp4"
echo "The image works."
