"""Check local paths recognized in the built HTML and CSS."""
import posixpath
import re
import sys
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urljoin, urlsplit

CSS_URL = re.compile(r'url\(\s*["\']?([^"\')\s]+)["\']?\s*\)', re.IGNORECASE)
CSS_IMPORT = re.compile(r"""@import\s+["']([^"']+)["']""", re.IGNORECASE)
URL_ATTRS = {"src", "href", "poster", "action", "content"}


class Refs(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.refs = []

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            value = (value or "").strip()
            if not value:
                continue
            if name == "srcset":
                self.refs += [(c.split()[0], True) for c in value.split(",") if c.split()]
            elif name == "href" and tag == "a" or name in {"action", "content"} or name.startswith("data-"):
                self.refs.append((value, False))
            elif name in URL_ATTRS:
                self.refs.append((value, True))

    handle_startendtag = handle_starttag


def is_local(ref):
    parts = urlsplit(ref)
    return not parts.scheme and not parts.netloc and bool(parts.path)


def target_file(root, prefix, url_path):
    relative = url_path[len(prefix):]
    candidate = Path(root, *PurePosixPath(relative).parts)
    return candidate if candidate.is_file() else candidate / "index.html"


def check(root, prefix):
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError(f"Preview build directory does not exist: {root}")
    prefix = "/" + prefix.strip("/") + "/"
    problems = []
    pages = 0
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix not in {".html", ".css"}:
            continue
        relative = path.relative_to(root).as_posix()
        base = prefix + relative
        text = path.read_text(encoding="utf-8", errors="replace")
        if path.suffix == ".html":
            pages += 1
            parser = Refs()
            parser.feed(text)
            parser.close()
            refs = parser.refs
        else:
            refs = [(ref, True) for ref in CSS_URL.findall(text) + CSS_IMPORT.findall(text)]
        for ref, must_exist in refs:
            if not is_local(ref):
                continue
            resolved = posixpath.normpath(unquote(urlsplit(urljoin(base, ref)).path).replace("\\", "/"))
            if not (resolved + "/").startswith(prefix):
                problems.append(f"{relative}: {ref} resolves to {resolved}, outside {prefix}")
            elif must_exist and not target_file(root, prefix, resolved).is_file():
                problems.append(f"{relative}: {ref} resolves to {resolved}, which was not built")
    if not pages:
        raise FileNotFoundError(f"Preview build contains no HTML pages: {root}")
    return problems


if __name__ == "__main__":
    try:
        found = check(sys.argv[1], sys.argv[2])
    except FileNotFoundError as error:
        print(error, file=sys.stderr)
        sys.exit(1)
    for line in found:
        print(f"broken preview reference: {line}", file=sys.stderr)
    sys.exit(1 if found else 0)
