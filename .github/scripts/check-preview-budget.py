"""Keep the entire candidate Pages tree below its published-size budget."""
import os
import sys
from pathlib import Path


def check(root, limit):
    total = 0
    for directory, dirs, files in os.walk(root):
        dirs[:] = [name for name in dirs if name != '.git']
        for name in dirs + files:
            path = Path(directory, name)
            if path.is_symlink():
                raise ValueError('The Pages site must contain only ordinary deployment files.')
            if name not in dirs and name != '.git':
                total += path.stat().st_size
                if total > limit:
                    raise ValueError('The candidate Pages site exceeds the aggregate publication budget.')
    return total


if __name__ == '__main__':
    try:
        check(Path(sys.argv[1]), int(sys.argv[2]))
    except ValueError as error:
        sys.exit(str(error))
