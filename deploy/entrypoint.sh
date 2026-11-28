#!/bin/sh
# Ark-Agent container entrypoint.
# Render and most hosts start containers as root and mount the persistent disk root-owned. We fix the ownership of the
# data folder, then drop to the unprivileged "ark" user: the agent's commands never run as the container's root.
set -e
DATA="${ARK_DATA_DIR:-/data}"
mkdir -p "$DATA"
if [ "$(id -u)" = "0" ] && [ "${ARK_RUN_AS_ROOT:-0}" != "1" ]; then
    # only touch ownership when it is wrong (a big disk would otherwise be walked on every start)
    if [ "$(stat -c %u "$DATA")" != "$(id -u ark)" ]; then
        chown -R ark:ark "$DATA" 2>/dev/null || echo "[ark] warning: could not chown $DATA"
    fi
    export HOME="$(getent passwd ark | cut -d: -f6)"      # not /root: the unprivileged user cannot write there
    exec setpriv --reuid=ark --regid=ark --init-groups "$@"
fi
exec "$@"
