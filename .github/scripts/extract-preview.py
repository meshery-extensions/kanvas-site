"""Extract bounded static preview files from the exact ZIP registered by GitHub."""
import hashlib
import shutil
import stat
import sys
import zipfile
from pathlib import Path, PurePosixPath


def extract(archive, output, expected):
    if archive.stat().st_size > 80 * 1024 * 1024:
        raise ValueError("Preview archive is too large")
    sha = hashlib.sha256()
    with archive.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            sha.update(block)
    actual = "sha256:" + sha.hexdigest()
    if actual != expected:
        raise ValueError("Preview archive digest does not match the registered artifact")
    with zipfile.ZipFile(archive) as zipped:
        entries = zipped.infolist()
        if (len(entries) > 10000 or sum(item.file_size for item in entries) > 220 * 1024 * 1024
                or "index.html" not in zipped.namelist()):
            raise ValueError("Missing homepage or preview exceeds static output limits")
        output.mkdir()
        seen = set()
        for item in entries:
            name = item.filename.rstrip("/")
            parts = name.split("/")
            kind = stat.S_IFMT(item.external_attr >> 16)
            if (not name or name in seen or "\\" in name or
                    any(not part or part.startswith(".") or any(ord(c) < 32 for c in part) for part in parts) or
                    parts[0].casefold() in {"cname", "robots.txt"} or
                    kind not in (0, stat.S_IFDIR if item.is_dir() else stat.S_IFREG)):
                # Both special root files are deployment-owned; only the build's
                # robots.txt is allowed through indirectly, from our fixed text below.
                if name == "robots.txt" and not item.is_dir() and kind in (0, stat.S_IFREG) and name not in seen:
                    seen.add(name)
                    continue
                raise ValueError("Preview contains an unsupported file")
            seen.add(name)
            target = output / PurePosixPath(name)
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zipped.open(item) as source, target.open("xb") as destination:
                    shutil.copyfileobj(source, destination)
        if not (output / "index.html").is_file():
            raise ValueError("Preview homepage is not a file")
        (output / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")


if __name__ == "__main__":
    extract(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
