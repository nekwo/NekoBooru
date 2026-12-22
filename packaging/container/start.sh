#!/bin/sh
# What the container runs: checks the disk it was given, then becomes the server.
set -eu

# Uploads pass through the temporary folder; in memory a large video would not fit.
export TMPDIR="${TMPDIR:-$NEKO_DATA_DIR/tmp}"

if ! mkdir -p "$TMPDIR" || [ ! -w "$NEKO_DATA_DIR" ]; then
    echo "NekoBooru cannot write to $NEKO_DATA_DIR. What is mounted there has to belong to user $(id -u)." >&2
    exit 1
fi

# exec: the server itself gets the signal to stop.
exec "$@"
