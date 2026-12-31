#!/usr/bin/env python3
"""Evaluate URLs with PageSpeed Insights and file GitHub issues programmatically.

The scheduled entry point is self-contained:

  ./pagespeed_issues.py --scheduled

It evaluates blowhorn.ai, layer5.io, and www.kanvas.new, derives every issue title, body,
label set, duplicate decision, and fixed-issue closure from the PageSpeed
report and GitHub state, and writes a JSON run summary. No agent judgment is
needed per issue.

The API key is read from PAGESPEED_API_KEY or, when that is unset, from the
custom.pagespeed-insights connector credential. It is never printed or
written to output files.
"""

from __future__ import annotations

import argparse
import base64
import fcntl
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator

API_URL = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
API_HOST = "www.googleapis.com"
CONNECTOR_NAME = "custom.pagespeed-insights"
DEFAULT_URLS = ("https://blowhorn.ai/", "https://layer5.io/", "https://www.kanvas.new/")
DEFAULT_CATEGORIES = ("performance",)
KNOWN_REPOS = {
    "blowhorn.ai": "blowhorn-ai/blowhorn-site",
    "www.blowhorn.ai": "blowhorn-ai/blowhorn-site",
    "layer5.io": "layer5io/layer5",
    "www.layer5.io": "layer5io/layer5",
    "kanvas.new": "meshery-extensions/kanvas-site",
    "www.kanvas.new": "meshery-extensions/kanvas-site",
}
REPO_TEMPLATES = {
    "blowhorn-ai/blowhorn-site": ".github/ISSUE_TEMPLATE/website.yml",
    "layer5io/layer5": ".github/ISSUE_TEMPLATE/chore_task.md",
    "meshery-extensions/kanvas-site": ".github/ISSUE_TEMPLATE/fbug_report.md",
}
REPO_GUIDES = {
    "blowhorn-ai/blowhorn-site": [
        "- [Blowhorn Documentation](https://blowhorn.ai/docs)",
        "- [Contributing Guidelines](https://github.com/blowhorn-ai/blowhorn-site/blob/master/CONTRIBUTING.md)",
        "- [Local Build & Check Strategy](https://github.com/blowhorn-ai/blowhorn-site#working-on-the-site) (`make site` / `make check`)",
        "- Questions: [Layer5 Community Slack](http://slack.layer5.io) ([#websites](https://mesheryio.slack.com/archives/C015QJKUMPU))",
    ],
    "layer5io/layer5": [
        "- [Contributing Guidelines](https://github.com/layer5io/layer5/blob/master/CONTRIBUTING.md)",
        "- Questions: [Layer5 Community Slack](http://slack.layer5.io) ([#websites](https://mesheryio.slack.com/archives/C015QJKUMPU))",
    ],
    "meshery-extensions/kanvas-site": [
        "- [Contributing Guidelines](https://github.com/meshery-extensions/kanvas-site/blob/master/CONTRIBUTING.md)",
        "- Questions: [Layer5 Community Slack](http://slack.layer5.io) ([#websites](https://mesheryio.slack.com/archives/C015QJKUMPU))",
    ],
}
GUIDANCE = {
    "bootup-time": "Split or defer JavaScript, remove unused dependencies, and reduce parse/compile work on the initial route.",
    "cache-insight": "Serve fingerprinted static assets with long-lived immutable cache headers; keep HTML and other mutable responses on a shorter policy.",
    "cls-culprits-insight": "Reserve space for the shifting elements, set media dimensions, and avoid inserting content above existing content after load.",
    "color-contrast": "Increase foreground/background contrast for the flagged text until it meets WCAG AA ratios.",
    "cumulative-layout-shift": "Reserve layout space for images, embeds, banners, and late-loading content so visible elements do not move after render.",
    "first-contentful-paint": "Reduce render-blocking resources, server response time, and critical-path bytes so first content paints sooner.",
    "forced-reflow-insight": "Batch DOM reads and writes, avoid layout queries after style changes, and move repeated measurements out of hot loops.",
    "heading-order": "Use heading levels in sequential order without skipping levels for visual styling.",
    "image-delivery-insight": "Serve responsive, correctly sized images in modern formats and avoid downloading larger images than the rendered size.",
    "interactive": "Reduce long main-thread tasks and defer non-critical JavaScript so the page becomes reliably interactive sooner.",
    "largest-contentful-paint": "Make the LCP resource discoverable early, prioritize it, reduce its size, and remove render-blocking delays before it paints.",
    "layout-shifts": "Fix the listed shifting elements by reserving dimensions and stabilizing late-loading or animated content.",
    "lcp-breakdown-insight": "Address the largest LCP subpart first, especially resource load delay and element render delay.",
    "lcp-discovery-insight": "Put the LCP image in the initial HTML, avoid lazy-loading it, and apply fetchpriority=high where appropriate.",
    "legacy-javascript-insight": "Update the browser targets and build output so unnecessary polyfills and transforms are not shipped to modern browsers.",
    "mainthread-work-breakdown": "Reduce script evaluation and other long main-thread work; defer, split, or remove non-critical JavaScript.",
    "max-potential-fid": "Break up the longest main-thread task and defer non-critical work so input is not blocked.",
    "network-dependency-tree-insight": "Shorten critical request chains by preloading key resources, inlining critical CSS, and deferring non-critical requests.",
    "render-blocking-insight": "Inline critical CSS, defer non-critical CSS/JS, and remove blocking requests from the initial render path.",
    "speed-index": "Prioritize above-the-fold content, reduce blocking resources, and render the visible page sooner.",
    "target-size": "Increase touch target size and spacing for the flagged controls.",
    "total-blocking-time": "Break up long tasks, defer non-critical JavaScript, and reduce script evaluation during page load.",
    "total-byte-weight": "Reduce total transferred bytes, starting with the largest listed resources; compress, resize, lazy-load, or remove them.",
    "unminified-css": "Minify CSS in the production build and verify the deployed assets are the minified output.",
    "unsized-images": "Add explicit width and height attributes, or an equivalent aspect-ratio, to every flagged image.",
    "unused-css-rules": "Remove unused CSS or split/defer CSS that is not needed for the initial viewport.",
    "unused-javascript": "Remove unused JavaScript, code-split by route/component, and defer scripts until they are needed.",
    "valid-source-maps": "Publish valid source maps for large first-party JavaScript bundles or reduce bundle size so debugging remains practical.",
}


AUDIT_TITLE_ALIASES = {
    "cumulative-layout-shift": ("Cumulative Layout Shift", "CLS"),
    "largest-contentful-paint": ("Largest Contentful Paint", "LCP"),
    "total-blocking-time": ("Total Blocking Time", "TBT"),
    "first-contentful-paint": ("First Contentful Paint", "FCP"),
    "speed-index": ("Speed Index",),
    "interactive": ("Time to Interactive",),
}


@dataclass
class Finding:
    url: str
    final_url: str
    strategy: str
    fetch_time: str
    category_id: str
    category_title: str
    category_score: int | None
    audit_id: str
    title: str
    score: int
    display_value: str
    description: str
    details: dict[str, Any]
    all_category_scores: dict[str, int | None]

    @property
    def host(self) -> str:
        return urllib.parse.urlparse(self.url).netloc.lower()

    @property
    def marker(self) -> str:
        return (
            f"<!-- pagespeed-insights:v1 url={self.url} "
            f"strategy={self.strategy} audit={self.audit_id} -->"
        )

    @property
    def issue_title(self) -> str:
        return f"[Website] PageSpeed: Improve {self.title} on {self.host} ({self.strategy})"


def score100(value: Any) -> int | None:
    if value is None:
        return None
    return round(float(value) * 100)


def fresh_test_url(url: str, strategy: str) -> str:
    query = urllib.parse.urlencode({"url": url, "form_factor": strategy})
    return f"https://pagespeed.web.dev/analysis?{query}"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        raise RuntimeError("redirect refused for authenticated PageSpeed request")


def connector_request_url(url: str) -> str:
    sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
    try:
        from dynamic_credentials import url_with_surrogate_query_param
    except ImportError as exc:
        raise RuntimeError("custom connector credential helper is unavailable") from exc
    try:
        return url_with_surrogate_query_param(
            url,
            CONNECTOR_NAME,
            allowed_hosts=[API_HOST],
        )
    except Exception as exc:
        raise RuntimeError(
            f"{CONNECTOR_NAME} credential is unavailable; complete its secure setup"
        ) from exc


def fetch_pagespeed(
    url: str,
    api_key: str,
    strategy: str,
    categories: Iterable[str],
    timeout: int = 180,
    retries: int = 3,
    credential_source: str = "auto",
) -> dict[str, Any]:
    params: list[tuple[str, str]] = [("url", url), ("strategy", strategy)]
    params.extend(("category", category) for category in categories)
    request_url = f"{API_URL}?{urllib.parse.urlencode(params)}"
    use_connector = credential_source == "connector" or (
        credential_source == "auto" and not api_key
    )
    if use_connector:
        request_url = connector_request_url(request_url)
    elif api_key:
        request_url += "&" + urllib.parse.urlencode({"key": api_key})
    else:
        raise RuntimeError("set PAGESPEED_API_KEY or complete custom.pagespeed-insights setup")

    opener = (
        urllib.request.build_opener(NoRedirect())
        if use_connector
        else urllib.request.build_opener()
    )
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            request = urllib.request.Request(request_url, headers={"Accept": "application/json"})
            with opener.open(request, timeout=timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code not in {429, 500, 502, 503, 504} or attempt == retries - 1:
                break
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = exc
            if attempt == retries - 1:
                break
        time.sleep(2**attempt)
    raise RuntimeError(f"PageSpeed Insights request failed for {url}: {last_error}")


def findings_from_report(
    url: str,
    report: dict[str, Any],
    strategy: str,
    threshold: int = 100,
    mode: str = "audits",
) -> list[Finding]:
    lighthouse = report.get("lighthouseResult") or {}
    audits = lighthouse.get("audits") or {}
    categories = lighthouse.get("categories") or {}
    final_url = lighthouse.get("finalDisplayedUrl") or lighthouse.get("finalUrl") or url
    fetch_time = lighthouse.get("fetchTime") or ""
    all_scores = {
        category.get("title") or category_id: score100(category.get("score"))
        for category_id, category in categories.items()
    }

    selected: list[tuple[str, dict[str, Any], str]] = []
    if mode == "categories":
        for category_id, category in categories.items():
            category_score = score100(category.get("score"))
            if category_score is not None and category_score < threshold:
                selected.append(
                    (
                        category_id,
                        {
                            "title": category.get("title") or category_id,
                            "score": category.get("score"),
                            "description": category.get("description") or "",
                            "details": {},
                        },
                        category_id,
                    )
                )
    else:
        seen: set[str] = set()
        for category_id, category in categories.items():
            for ref in category.get("auditRefs") or []:
                audit_id = ref.get("id")
                if not audit_id or audit_id in seen:
                    continue
                if mode == "metrics" and not ref.get("weight"):
                    continue
                audit = audits.get(audit_id) or {}
                audit_score = score100(audit.get("score"))
                if audit_score is None or audit_score >= threshold:
                    continue
                seen.add(audit_id)
                selected.append((audit_id, audit, category_id))

    findings: list[Finding] = []
    for audit_id, audit, category_id in selected:
        category = categories.get(category_id) or {}
        findings.append(
            Finding(
                url=url,
                final_url=final_url,
                strategy=strategy,
                fetch_time=fetch_time,
                category_id=category_id,
                category_title=category.get("title") or category_id,
                category_score=score100(category.get("score")),
                audit_id=audit_id,
                title=audit.get("title") or audit_id,
                score=score100(audit.get("score")) or 0,
                display_value=audit.get("displayValue") or "",
                description=audit.get("description") or "",
                details=audit.get("details") or {},
                all_category_scores=all_scores,
            )
        )
    return sorted(findings, key=lambda finding: (finding.score, finding.title.lower()))


def clean_text(value: Any, limit: int = 240) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    text = text.replace("|", "\\|").replace("`", "'")
    if len(text) > limit:
        return text[: limit - 3].rstrip() + "..."
    return text


def short_url(value: Any, limit: int = 190) -> str:
    text = str(value or "")
    if text.startswith("data:"):
        return "data: URL (inline resource)"
    parsed = urllib.parse.urlparse(text)
    if parsed.scheme and parsed.netloc:
        text = urllib.parse.urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
    return clean_text(text, limit)


def format_bytes(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    if number >= 1024 * 1024:
        return f"{number / (1024 * 1024):.2f} MiB"
    return f"{number / 1024:.1f} KiB"


def format_ms(value: Any) -> str:
    try:
        return f"{float(value):,.0f} ms"
    except (TypeError, ValueError):
        return ""


def node_label(node: Any) -> str:
    if not isinstance(node, dict):
        return ""
    return clean_text(node.get("selector") or node.get("nodeLabel") or node.get("snippet") or "", 180)


def detail_lines(details: dict[str, Any], max_items: int = 5) -> list[str]:
    if not details:
        return []
    items = details.get("items") or []
    lines: list[str] = []

    if details.get("type") == "debugdata":
        for item in items[:1]:
            if isinstance(item, dict) and item.get("cumulativeLayoutShift") is not None:
                lines.append(f"- Measured CLS: `{float(item['cumulativeLayoutShift']):.3f}`")
        return lines

    def sort_key(item: Any) -> float:
        if not isinstance(item, dict):
            return 0
        for key in ("wastedBytes", "totalBytes", "duration", "total", "score", "reflowTime"):
            if key not in item or item[key] is None:
                continue
            try:
                return float(item[key])
            except (TypeError, ValueError):
                pass
        return 0

    for item in sorted(items, key=sort_key, reverse=True):
        if len(lines) >= max_items:
            break
        if not isinstance(item, dict):
            continue
        item_type = item.get("type")
        if item_type == "checklist":
            checks = item.get("items") or {}
            failed = [
                clean_text(check.get("label"))
                for check in checks.values()
                if isinstance(check, dict) and check.get("value") is False
            ]
            lines.extend(f"- Failed check: {label}" for label in failed[:max_items])
            continue
        if item_type == "table":
            subitems = [
                subitem
                for subitem in (item.get("items") or [])
                if isinstance(subitem, dict)
                and not (
                    isinstance(subitem.get("node"), dict)
                    and subitem["node"].get("value") == "Total"
                )
            ]
            subitems.sort(
                key=lambda subitem: float(
                    subitem.get("score") or subitem.get("duration") or 0
                ),
                reverse=True,
            )
            for subitem in subitems[:max_items]:
                if not isinstance(subitem, dict):
                    continue
                label = node_label(subitem.get("node")) or clean_text(subitem.get("label"))
                duration = format_ms(subitem.get("duration"))
                score = subitem.get("score")
                suffix = f" - {duration}" if duration else ""
                if score is not None and not duration:
                    suffix = f" - shift score {float(score):.3f}"
                if label:
                    lines.append(f"- `{label}`{suffix}")
            continue
        if item_type == "list-section":
            value = item.get("value") or {}
            longest = value.get("longestChain") or {}
            if longest.get("duration") is not None:
                lines.append(f"- Longest critical chain: {format_ms(longest['duration'])}")
            continue

        parts: list[str] = []
        if item.get("url"):
            parts.append(f"`{short_url(item['url'])}`")
        label = node_label(item.get("node"))
        if label:
            parts.append(f"`{label}`")
        if item.get("groupLabel"):
            parts.append(clean_text(item["groupLabel"]))
        if item.get("cause"):
            parts.append(clean_text(item["cause"]))
        metrics: list[str] = []
        if item.get("totalBytes") is not None:
            metrics.append(f"total {format_bytes(item['totalBytes'])}")
        if item.get("wastedBytes") is not None:
            metrics.append(f"wasted {format_bytes(item['wastedBytes'])}")
        if item.get("cacheLifetimeMs") is not None:
            cache_ms = float(item["cacheLifetimeMs"])
            cache_value = f"{cache_ms / 1000:,.0f} s" if cache_ms >= 1000 else format_ms(cache_ms)
            metrics.append(f"cache lifetime {cache_value}")
        for key in ("duration", "total", "scripting", "reflowTime"):
            if item.get(key) is not None:
                metrics.append(f"{key} {format_ms(item[key])}")
                break
        if item.get("score") is not None and item.get("node"):
            metrics.append(f"shift score {float(item['score']):.3f}")
        if metrics:
            parts.append("(" + ", ".join(metrics) + ")")

        subitems = ((item.get("subItems") or {}).get("items") or [])
        reasons = [
            clean_text(subitem.get("reason") or subitem.get("cause") or subitem.get("signal"))
            for subitem in subitems
            if isinstance(subitem, dict) and (subitem.get("reason") or subitem.get("cause") or subitem.get("signal"))
        ]
        if reasons:
            parts.append("- " + "; ".join(reasons[:2]))
        if parts:
            lines.append("- " + " ".join(parts))
    return lines[:max_items]


def issue_body(finding: Finding, repo: str, max_details: int = 5) -> str:
    fresh_url = fresh_test_url(finding.url, finding.strategy)
    guidance = GUIDANCE.get(
        finding.audit_id,
        "Address the flagged audit using the linked guidance, then rerun PageSpeed Insights to verify the score improves.",
    )
    details = detail_lines(finding.details, max_details)
    detail_block = "\n".join(details) if details else "- No itemized offenders were returned for this audit."
    category_scores = ", ".join(
        f"{title} {score}/100" if score is not None else f"{title} not scored"
        for title, score in finding.all_category_scores.items()
    )
    display = f" ({finding.display_value})" if finding.display_value else ""
    guides = "\n".join(REPO_GUIDES.get(repo, []))
    return f"""{finding.marker}
### Affected Page (URL)

{finding.url}

### Current Behavior

[PageSpeed Insights]({fresh_url}) - Google's Lighthouse-based page-speed test.

The **{finding.title}** audit scored **{finding.score}/100**{display} in the {finding.strategy} {finding.category_title} report for {finding.host}. The {finding.category_title} category scored **{finding.category_score}/100**.

{finding.description}

Specific findings from the test:

{detail_block}

How to improve this score: {guidance}

### Expected Behavior

Improve **{finding.title}** so it scores 100/100, or is no longer flagged, when the [fresh PageSpeed Insights test]({fresh_url}) is rerun for the {finding.strategy} form factor.

### Screenshots/Logs

- Audit ID: `{finding.audit_id}`
- Strategy: `{finding.strategy}`
- Fetch time: `{finding.fetch_time}`
- Final URL: {finding.final_url}
- Category scores: {category_scores}

### Your OS

Linux

### Your Browser

Chrome

#### Contributor Guides and Resources
{guides}
"""


def run_gh(args: list[str], input_text: str | None = None, retries: int = 4) -> str:
    last_error = ""
    for attempt in range(retries):
        result = subprocess.run(
            ["gh", *args],
            input=input_text,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=120,
            check=False,
        )
        if result.returncode == 0:
            return result.stdout
        last_error = result.stderr.strip()
        retryable = any(
            token in last_error.lower()
            for token in ("429", "502", "503", "504", "secondary rate", "rate limit")
        )
        if not retryable or attempt == retries - 1:
            break
        time.sleep(2**attempt)
    raise RuntimeError(f"gh {' '.join(args[:3])} failed: {last_error}")


def search_issues(
    repo: str, query_terms: str, per_page: int = 50, state: str = "open"
) -> list[dict[str, Any]]:
    query = f"repo:{repo} is:issue is:{state} {query_terms}"
    # Paginate: a marker beyond the first page must not read as absent,
    # or duplicate detection files a second issue for the same finding.
    items: list[dict[str, Any]] = []
    page = 1
    while True:
        output = run_gh(
            [
                "api",
                "-X",
                "GET",
                "search/issues",
                "-f",
                f"q={query}",
                "-f",
                f"per_page={per_page}",
                "-f",
                f"page={page}",
            ]
        )
        batch = json.loads(output).get("items") or []
        items.extend(batch)
        if len(batch) < per_page:
            return items
        page += 1


def existing_issue(repo: str, finding: Finding) -> dict[str, Any] | None:
    items = search_issues(
        repo,
        f'"pagespeed-insights:v1" "{finding.audit_id}" "{finding.host}" "{finding.strategy}"',
        per_page=20,
    )
    for item in items:
        if finding.marker in (item.get("body") or ""):
            return item

    # A marker issue closed as not planned is a recorded won't-fix decision
    # (e.g. a host-set audit the site cannot change): suppress re-filing it
    # every run. Closed as completed means it was fixed, so a regression
    # below 100 falls through and files a fresh issue.
    items = search_issues(
        repo,
        f'"pagespeed-insights:v1" "{finding.audit_id}" "{finding.host}" "{finding.strategy}"',
        per_page=20,
        state="closed",
    )
    for item in items:
        if finding.marker in (item.get("body") or "") and (
            item.get("state_reason") == "not_planned"
        ):
            return item

    aliases = AUDIT_TITLE_ALIASES.get(finding.audit_id, (finding.title,))
    for alias in aliases:
        items = search_issues(repo, f'in:title "{alias}"', per_page=50)
        for item in items:
            title = (item.get("title") or "").lower()
            body = (item.get("body") or "").lower()
            if alias.lower() not in title:
                continue
            if "pagespeed-insights:v1" in body:
                # A marked issue for a different audit/strategy/path;
                # exact-marker matching above already handled our own.
                continue
            # Page identity, not just host: a legacy homepage issue must
            # not suppress a finding for another path on the same host.
            path = urllib.parse.urlparse(finding.url).path
            if path in ("", "/"):
                if (
                    finding.host in title
                    or finding.host in body
                    or "homepage" in title
                    or "home page" in title
                ):
                    return item
            elif finding.url.lower() in body or path.lower() in title:
                return item
    return None


def parse_template_labels(template: str) -> list[str]:
    match = re.search(r"^labels:\s*(.+?)\s*$", template, re.MULTILINE)
    if not match:
        return []
    value = match.group(1).strip()
    if value.startswith("[") and value.endswith("]"):
        quoted = re.findall(r'"([^"]+)"|\'([^\']+)\'', value)
        if quoted:
            return [double or single for double, single in quoted]
        value = value[1:-1]
    value = value.strip().strip("\"'")
    return [label.strip().strip("\"'") for label in value.split(",") if label.strip()]


def template_labels(repo: str) -> list[str]:
    template_path = REPO_TEMPLATES.get(repo)
    if not template_path:
        raise RuntimeError(f"no issue template mapped for {repo}")
    output = run_gh(
        ["api", f"repos/{repo}/contents/{template_path}", "--jq", ".content"]
    )
    template = base64.b64decode("".join(output.split())).decode()
    labels = parse_template_labels(template)
    if not labels:
        raise RuntimeError(f"no labels found in {repo} issue template {template_path}")
    return labels


def create_issue(repo: str, finding: Finding, labels: list[str], max_details: int) -> dict[str, Any]:
    payload = {
        "title": finding.issue_title,
        "body": issue_body(finding, repo, max_details),
        "labels": labels,
    }
    output = run_gh(
        ["api", "-X", "POST", f"repos/{repo}/issues", "--input", "-"],
        input_text=json.dumps(payload),
    )
    return json.loads(output)


def close_fixed_issues(
    repo: str,
    url: str,
    strategy: str,
    audit_scores: dict[str, int | None],
    fetch_time: str,
) -> list[dict[str, Any]]:
    host = urllib.parse.urlparse(url).netloc.lower()
    items = search_issues(
        repo,
        f'"pagespeed-insights:v1" "{host}" "{strategy}"',
        per_page=100,
    )
    closed: list[dict[str, Any]] = []
    marker_re = re.compile(
        r"<!-- pagespeed-insights:v1 url=(\S+) strategy=(\S+) audit=([A-Za-z0-9_-]+) -->"
    )
    for item in items:
        match = marker_re.search(item.get("body") or "")
        if not match:
            continue
        marker_url, marker_strategy, audit_id = match.groups()
        if marker_url != url or marker_strategy != strategy:
            continue
        if audit_scores.get(audit_id) is None or audit_scores[audit_id] < 100:
            continue
        number = item["number"]
        fresh_url = fresh_test_url(url, strategy)
        comment = (
            f"Closing automatically: the {strategy} PageSpeed Insights run at "
            f"`{fetch_time}` scored `{audit_id}` at 100/100. "
            f"[Run a fresh test]({fresh_url})."
        )
        run_gh(
            ["api", "-X", "POST", f"repos/{repo}/issues/{number}/comments", "--input", "-"],
            input_text=json.dumps({"body": comment}),
        )
        output = run_gh(
            ["api", "-X", "PATCH", f"repos/{repo}/issues/{number}", "--input", "-"],
            input_text=json.dumps({"state": "closed", "state_reason": "completed"}),
        )
        updated = json.loads(output)
        closed.append(
            {
                "audit_id": audit_id,
                "issue_url": updated.get("html_url") or item.get("html_url"),
                "action": "closed-fixed",
            }
        )
    return closed


def parse_key_value(values: Iterable[str], option: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for value in values:
        if "=" not in value:
            raise ValueError(f"{option} expects KEY=VALUE, got {value!r}")
        key, item = value.split("=", 1)
        parsed[key] = item
    return parsed


def repo_for_url(url: str, overrides: dict[str, str]) -> str | None:
    if url in overrides:
        return overrides[url]
    host = urllib.parse.urlparse(url).netloc.lower()
    return overrides.get(host) or KNOWN_REPOS.get(host)


def validate_url(url: str) -> None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"URL must be absolute http(s): {url}")


@contextmanager
def run_lock(path: Path) -> Iterator[bool]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("urls", nargs="*", help="Website URL(s) to evaluate")
    parser.add_argument(
        "--scheduled",
        action="store_true",
        help="Self-contained weekly run: default sites, create issues, close fixed issues, lock, and write a run summary",
    )
    parser.add_argument("--strategy", choices=("desktop", "mobile"), default="desktop")
    parser.add_argument(
        "--category",
        action="append",
        dest="categories",
        help="Lighthouse category to run; repeatable. Default: performance",
    )
    parser.add_argument(
        "--mode",
        choices=("audits", "metrics", "categories"),
        default="audits",
        help="Issue granularity: every scored audit below threshold, weighted metrics only, or categories only",
    )
    parser.add_argument("--threshold", type=int, default=100, help="Only report scores below this value")
    parser.add_argument("--api-key-env", default="PAGESPEED_API_KEY", help="Environment variable holding the API key")
    parser.add_argument(
        "--credential-source",
        choices=("auto", "env", "connector"),
        default="auto",
        help="Use the API key environment variable, the custom connector credential, or auto-select",
    )
    parser.add_argument("--input-json", action="append", default=[], help="Offline report as URL=PATH; repeatable")
    parser.add_argument("--repo", action="append", default=[], help="Repository override as URL=OWNER/REPO or HOST=OWNER/REPO")
    parser.add_argument("--label", action="append", default=[], help="Override issue labels; repeatable")
    parser.add_argument("--create-issues", action="store_true", help="Create non-duplicate GitHub issues with gh")
    parser.add_argument("--close-fixed", action="store_true", help="Close marker issues whose audit now scores 100")
    parser.add_argument("--dry-run", action="store_true", help="Never create issues, even with --create-issues")
    parser.add_argument("--max-details", type=int, default=5, help="Maximum itemized findings per issue")
    parser.add_argument("--output-json", help="Write a machine-readable summary to this path")
    args = parser.parse_args(argv)
    if args.scheduled:
        args.urls = args.urls or list(DEFAULT_URLS)
        args.create_issues = True
        args.close_fixed = True
        if not args.output_json:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            args.output_json = str(Path(__file__).resolve().parent / "runs" / f"{stamp}.json")
    if not args.urls:
        parser.error("provide at least one URL or use --scheduled")

    lock_handle = None
    if args.scheduled and not args.dry_run:
        lock_path = Path(__file__).resolve().parent / ".pagespeed-issues.lock"
        lock_handle = lock_path.open("a+")
        try:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Another PageSpeed run is already active; skipping.")
            lock_handle.close()
            return 0

    categories = tuple(args.categories or DEFAULT_CATEGORIES)
    input_reports = parse_key_value(args.input_json, "--input-json")
    repo_overrides = parse_key_value(args.repo, "--repo")
    api_key = os.environ.get(args.api_key_env, "")

    summary: dict[str, Any] = {
        "strategy": args.strategy,
        "categories": list(categories),
        "mode": args.mode,
        "scheduled": args.scheduled,
        "sites": [],
        "errors": [],
    }
    for url in args.urls:
        validate_url(url)
        try:
            if url in input_reports:
                report = json.loads(Path(input_reports[url]).read_text())
            else:
                report = fetch_pagespeed(
                    url,
                    api_key,
                    args.strategy,
                    categories,
                    credential_source=args.credential_source,
                )
        except Exception as exc:
            summary["errors"].append({"url": url, "error": str(exc)})
            print(f"error: {url}: {exc}", file=sys.stderr)
            continue

        lighthouse = report.get("lighthouseResult") or {}
        runtime_error = lighthouse.get("runtimeError") or {}
        if not lighthouse or runtime_error.get("code"):
            message = runtime_error.get("message") or "no Lighthouse result in report"
            summary["errors"].append({"url": url, "error": message})
            print(f"error: {url}: {message}", file=sys.stderr)
            continue
        category_scores = {
            category.get("title") or category_id: score100(category.get("score"))
            for category_id, category in (lighthouse.get("categories") or {}).items()
        }
        findings = findings_from_report(url, report, args.strategy, args.threshold, args.mode)
        repo = repo_for_url(url, repo_overrides)
        site_summary: dict[str, Any] = {
            "url": url,
            "final_url": lighthouse.get("finalDisplayedUrl") or lighthouse.get("finalUrl") or url,
            "fetch_time": lighthouse.get("fetchTime"),
            "category_scores": category_scores,
            "fresh_test_url": fresh_test_url(url, args.strategy),
            "repo": repo,
            "findings": [],
            "closed_fixed": [],
        }
        labels = list(args.label)
        label_error = None
        if args.create_issues and not args.dry_run and repo and not labels:
            try:
                labels = template_labels(repo)
            except Exception as exc:
                label_error = str(exc)
        print(f"{url} ({args.strategy}) category scores: {category_scores}")
        print(f"Fresh test: {site_summary['fresh_test_url']}")
        for finding in findings:
            action = "reported"
            issue_url = None
            if args.create_issues and not args.dry_run:
                try:
                    if not repo:
                        raise RuntimeError(f"no GitHub repository mapped for {url}; pass --repo URL=OWNER/REPO")
                    if label_error:
                        raise RuntimeError(f"could not read issue template labels: {label_error}")
                    existing = existing_issue(repo, finding)
                    if existing:
                        if (
                            existing.get("state") == "closed"
                            and existing.get("state_reason") == "not_planned"
                        ):
                            action = "suppressed-wontfix"
                        else:
                            action = "existing"
                        issue_url = existing.get("html_url")
                    else:
                        created = create_issue(repo, finding, labels, args.max_details)
                        action = "created"
                        issue_url = created.get("html_url")
                except Exception as exc:
                    action = "error"
                    summary["errors"].append(
                        {"url": url, "audit_id": finding.audit_id, "error": str(exc)}
                    )
                    print(f"error: {url} {finding.audit_id}: {exc}", file=sys.stderr)
            print(f"- {finding.score:3}/100 {finding.audit_id}: {finding.title} [{action}]" + (f" {issue_url}" if issue_url else ""))
            site_summary["findings"].append(
                {
                    "audit_id": finding.audit_id,
                    "title": finding.title,
                    "score": finding.score,
                    "display_value": finding.display_value,
                    "category": finding.category_title,
                    "action": action,
                    "issue_url": issue_url,
                    "issue_title": finding.issue_title,
                }
            )
        if args.close_fixed and args.create_issues and not args.dry_run and repo:
            audit_scores = {
                audit_id: score100(audit.get("score"))
                for audit_id, audit in (lighthouse.get("audits") or {}).items()
            }
            audit_scores.update(
                {
                    category_id: score100(category.get("score"))
                    for category_id, category in (
                        lighthouse.get("categories") or {}
                    ).items()
                }
            )
            try:
                site_summary["closed_fixed"] = close_fixed_issues(
                    repo,
                    url,
                    args.strategy,
                    audit_scores,
                    lighthouse.get("fetchTime") or "",
                )
                for closed in site_summary["closed_fixed"]:
                    print(f"- closed fixed {closed['audit_id']}: {closed['issue_url']}")
            except Exception as exc:
                summary["errors"].append({"url": url, "error": f"close fixed: {exc}"})
                print(f"error: {url} close fixed: {exc}", file=sys.stderr)
        summary["sites"].append(site_summary)

    if args.output_json:
        output_path = Path(args.output_json)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(summary, indent=2) + "\n")
    if lock_handle is not None:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
        lock_handle.close()
    return 1 if summary["errors"] else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
