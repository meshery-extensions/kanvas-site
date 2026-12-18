"""Fail when built preview files reference local resources outside the preview prefix."""
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

CSS_URL = re.compile(r'url\(\s*["\']?(/[^/"\')][^"\')]*)["\']?\s*\)', re.I)
LOCAL = re.compile(r"/(?!/)")
URL_ATTRS = {"src", "href", "poster", "action", "content"}


class Refs(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.refs = []

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if not value:
                continue
            value = value.strip()
            if name == "srcset":
                self.refs += [c.split()[0] for c in value.split(",") if c.split()]
            elif name in URL_ATTRS or name.startswith("data-"):
                self.refs.append(value)

    handle_startendtag = handle_starttag


def escapes(ref, prefix):
    if not LOCAL.match(ref):
        return False
    return not (ref == prefix.rstrip("/") or ref.startswith(prefix))


def check(root, prefix):
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError(f"Preview build directory does not exist: {root}")
    problems = []
    pages = 0
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix not in {".html", ".css"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if path.suffix == ".html":
            pages += 1
            parser = Refs()
            parser.feed(text)
            parser.close()
            refs = parser.refs
        else:
            refs = CSS_URL.findall(text)
        for ref in refs:
            if escapes(ref, prefix):
                problems.append(f"{path.relative_to(root)}: {ref}")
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
        print(f"root-absolute reference outside {sys.argv[2]}: {line}", file=sys.stderr)
    sys.exit(1 if found else 0)
