"""Fail when built preview files reference local resources outside the preview prefix."""
import re
import sys
from pathlib import Path

HTML_REF = re.compile(r'\b(?:src|href|poster|action|data-[\w-]+)\s*=\s*["\'](/[^"\'/][^"\']*|/)["\']|\bcontent\s*=\s*["\'](/[^"\'/][^"\']*)["\']', re.I)
SRCSET = re.compile(r'\bsrcset\s*=\s*["\']([^"\']*)["\']', re.I)
CSS_URL = re.compile(r'url\(\s*["\']?(/[^/"\')][^"\')]*)["\']?\s*\)', re.I)


def escapes(ref, prefix):
    return not (ref == prefix.rstrip("/") or ref.startswith(prefix))


def check(root, prefix):
    problems = []
    for path in sorted(Path(root).rglob("*")):
        if not path.is_file() or path.suffix not in {".html", ".css"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        refs = [m.group(1) or m.group(2) for m in HTML_REF.finditer(text)] if path.suffix == ".html" else []
        if path.suffix == ".html":
            for group in SRCSET.findall(text):
                refs += [c.split()[0] for c in group.split(",") if c.split() and re.match(r"/[^/]", c.split()[0])]
        refs += CSS_URL.findall(text)
        for ref in refs:
            if escapes(ref, prefix):
                problems.append(f"{path.relative_to(root)}: {ref}")
    return problems


if __name__ == "__main__":
    found = check(sys.argv[1], sys.argv[2])
    for line in found:
        print(f"root-absolute reference outside {sys.argv[2]}: {line}", file=sys.stderr)
    sys.exit(1 if found else 0)
