#!/bin/bash
# Gives the worker a 2 GB swap file.
#
# The swap absorbs the peaks in memory usage, so that the kernel doesn't kill the workers when running
# memory-hungry processes.
#
# This runs on every deploy and on every new instance, before Elastic Beanstalk starts the containers.

# The script doesn't use `set -e`, and always exits with 0: Elastic Beanstalk aborts the deploy when a hook fails,
# and a worker without swap is better than no worker.

SWAP_FILE=/swapfile
SWAP_SIZE_MB=2048
# Leave room for the Docker images, which are pulled after this hook, and for the DuckDB files.
MIN_FREE_MB_LEFT=8192

# The web environment gets the same bundle. Only the worker sets WORKER=true.
if [ "$WORKER" != "true" ]; then
    echo "[swap] WORKER is not true: no swap on this instance"
    exit 0
fi

setup_swap() {
    # Never turn off or resize active swap: the kernel would have to move everything back into memory, which could be
    # full. This also keeps a swap file that somebody made by hand.
    if grep -q "^$SWAP_FILE[[:space:]]" /proc/swaps; then
        echo "[swap] $SWAP_FILE is already active"
        return 0
    fi

    # A run that was interrupted can leave this file behind.
    rm -f "$SWAP_FILE.new"

    # A file with the right size is usually a good one that a reboot left inactive. Swapon refuses it if it isn't.
    if [ -f "$SWAP_FILE" ]; then
        if [ "$(stat -c %s "$SWAP_FILE")" = "$((SWAP_SIZE_MB * 1024 * 1024))" ] \
            && chmod 600 "$SWAP_FILE" && swapon "$SWAP_FILE"; then
            echo "[swap] turned the existing $SWAP_FILE back on"
            return 0
        fi
        echo "[swap] $SWAP_FILE is not usable, replacing it"
        rm -f "$SWAP_FILE" || return 1
    fi

    # Check for free available disk space.
    local free_mb
    free_mb=$(df --output=avail -BM / | tail -n 1 | tr -dc '0-9')
    if [ "${free_mb:-0}" -lt "$((SWAP_SIZE_MB + MIN_FREE_MB_LEFT))" ]; then
        echo "[swap] only ${free_mb:-?} MB free on /, not creating the swap file"
        return 1
    fi

    # Write under another name first, so that $SWAP_FILE is always complete. Direct I/O keeps the 2 GB of zeros out of
    # the page cache: the old containers can still be running, and short of memory.
    (umask 077 && timeout 300 dd if=/dev/zero of="$SWAP_FILE.new" bs=1M count="$SWAP_SIZE_MB" oflag=direct status=none) \
        && mkswap "$SWAP_FILE.new" \
        && mv "$SWAP_FILE.new" "$SWAP_FILE" \
        && swapon "$SWAP_FILE" \
        && echo "[swap] created $SWAP_FILE"
}

if setup_swap; then
    # Elastic Beanstalk doesn't run the hooks on a reboot: fstab turns the swap back on. With nofail, the instance still
    # boots if the file is missing.
    if ! grep -q "^$SWAP_FILE[[:space:]]" /etc/fstab; then
        printf '\n%s none swap nofail 0 0\n' "$SWAP_FILE" >> /etc/fstab
    fi
else
    rm -f "$SWAP_FILE.new"
    echo "[swap] WARNING: this worker has no swap, continuing the deploy without it"
fi

cat /proc/swaps
exit 0
