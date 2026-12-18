"""Plan size-based evictions without changing the candidate Pages tree."""
import os
import re
import stat
import sys
from pathlib import Path


def tree_bytes(root):
    total = 0
    for directory, dirs, files in os.walk(root):
        dirs[:] = [name for name in dirs if name != '.git']
        for name in dirs + files:
            path = Path(directory, name)
            metadata = path.lstat()
            expected = stat.S_ISDIR if name in dirs else stat.S_ISREG
            if not expected(metadata.st_mode):
                raise ValueError('The Pages site must contain only ordinary deployment files.')
            if name not in dirs and name != '.git':
                total += metadata.st_size
    return total


def check(root, limit):
    total = tree_bytes(root)
    if total > limit:
        raise ValueError('The candidate Pages site exceeds the aggregate publication budget.')
    return total


def plan_evictions(root, limit, current, newest_first):
    total = tree_bytes(root)
    evicted = []
    seen = {current}
    for name in reversed(newest_first):
        if total <= limit:
            break
        if name in seen or not re.fullmatch(r'pr-preview/pr-[1-9][0-9]*', name) or not (root / name).is_dir():
            raise ValueError('The budget eviction list contains an unexpected preview.')
        seen.add(name)
        total -= tree_bytes(root / name)
        evicted.append(name)
    if total > limit:
        raise ValueError('The new preview and other host files exceed the Pages publication budget.')
    return evicted


if __name__ == '__main__':
    try:
        for item in plan_evictions(Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3], sys.argv[4:]):
            print(item)
    except ValueError as error:
        sys.exit(str(error))
