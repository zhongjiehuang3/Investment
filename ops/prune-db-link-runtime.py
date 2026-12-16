#!/usr/bin/env python3
"""Remove expired empty mount-propagation directories from completed DB links."""

import errno
import os
import re
import subprocess
import time

PROPAGATION_ROOT = "/run/systemd/propagate"
UNIT_GLOB = "investment-db-link@*.service"
INSTANCE_DIRECTORY = re.compile(r"investment-db-link@\d+(?:-\d+){2}\.service")
DIRECTORY_LIMIT = 1000
MIN_AGE = 10 * 60


def prune():
    with os.scandir(PROPAGATION_ROOT) as entries:
        count = sum(1 for entry in entries
                    if INSTANCE_DIRECTORY.fullmatch(entry.name) and entry.is_dir(follow_symlinks=False))
    if count < DIRECTORY_LIMIT:
        return 0

    loaded = subprocess.run(
        ["systemctl", "list-units", "--all", "--type=service", "--plain", "--full",
         "--no-legend", "--no-pager", UNIT_GLOB],
        check=True, text=True, stdout=subprocess.PIPE, timeout=15,
    )
    active_names = {line.split()[0] for line in loaded.stdout.splitlines() if line.strip()}
    cutoff = time.time() - MIN_AGE
    root = os.open(PROPAGATION_ROOT, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    removed = 0
    try:
        with os.scandir(root) as entries:
            for entry in entries:
                if entry.name in active_names or not INSTANCE_DIRECTORY.fullmatch(entry.name):
                    continue
                try:
                    if not entry.is_dir(follow_symlinks=False):
                        continue
                    info = entry.stat(follow_symlinks=False)
                    if info.st_uid == 0 and info.st_nlink == 2 and info.st_mtime < cutoff:
                        os.rmdir(entry.name, dir_fd=root)
                        removed += 1
                except OSError as error:
                    if error.errno not in (errno.ENOENT, errno.ENOTEMPTY, errno.EEXIST, errno.EBUSY):
                        raise
    finally:
        os.close(root)
    return removed


if __name__ == "__main__":
    removed = prune()
    if removed:
        print(f"Removed {removed} expired empty DB-link runtime directories.")
