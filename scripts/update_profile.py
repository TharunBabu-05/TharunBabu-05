#!/usr/bin/env python3
"""Refresh the profile README contribution section and animated dashboard SVG.

Data source: GitHub Search API (all pull requests authored by TharunBabu-05),
including merged, open (pending review), and closed-unmerged pull requests.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

USER = "TharunBabu-05"
ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "Readme.md"
DASHBOARD = ROOT / "assets" / "contributions.svg"
START = "<!-- CONTRIBUTIONS_START -->"
END = "<!-- CONTRIBUTIONS_END -->"
API = "https://api.github.com"

STATUS_META = {
    "merged": {"color": "#3fb950", "label": "MERGED", "md": "\U0001f7e2 Merged"},
    "open": {"color": "#f59e0b", "label": "OPEN", "md": "\U0001f7e1 Open"},
    "closed": {"color": "#64748b", "label": "CLOSED", "md": "\U0001f534 Closed"},
}
STATUS_ORDER = {"open": 0, "merged": 1, "closed": 2}


def esc(value: object) -> str:
    return escape(str(value), {'"': "&quot;"})


def get_token() -> str | None:
    for name in ("GITHUB_TOKEN", "GH_TOKEN"):
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def api_get(url: str, token: str) -> dict:
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": f"{USER}-profile-telemetry",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def fetch_prs(token: str) -> list[dict]:
    items: list[dict] = []
    page = 1
    while page <= 10:
        query = urllib.parse.urlencode(
            {
                "q": f"author:{USER} type:pr",
                "per_page": 100,
                "page": page,
                "sort": "updated",
                "order": "desc",
            }
        )
        data = api_get(f"{API}/search/issues?{query}", token)
        batch = data.get("items", [])
        items.extend(batch)
        total = int(data.get("total_count", 0))
        if len(batch) < 100 or len(items) >= total:
            break
        page += 1
    return [normalize_pr(item) for item in items if item.get("pull_request")]


def normalize_pr(item: dict) -> dict:
    repo = item["repository_url"].split("/repos/", 1)[-1]
    merged_at = (item.get("pull_request") or {}).get("merged_at")
    if merged_at:
        status = "merged"
    elif item.get("state") == "open":
        status = "open"
    else:
        status = "closed"
    return {
        "number": item["number"],
        "title": item["title"],
        "repo": repo,
        "status": status,
        "created": item.get("created_at", ""),
        "updated": item.get("updated_at", item.get("created_at", "")),
        "url": item["html_url"],
    }


def group_repos(prs: list[dict]) -> tuple[list[str], dict[str, list[dict]], dict[str, Counter]]:
    by_repo: dict[str, list[dict]] = defaultdict(list)
    for pr in prs:
        by_repo[pr["repo"]].append(pr)
    counts = {repo: Counter(p["status"] for p in items) for repo, items in by_repo.items()}
    ordered = sorted(by_repo, key=lambda r: (-len(by_repo[r]), -counts[r]["merged"], r.lower()))
    return ordered, by_repo, counts


def md_escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def render_readme_section(prs: list[dict], now: datetime) -> str:
    ordered, by_repo, counts = group_repos(prs)
    total = len(prs)
    totals = Counter(p["status"] for p in prs)
    stamp = now.strftime("%Y-%m-%d %H:%M UTC")
    version = now.strftime("%Y%m%d%H%M")
    lines: list[str] = []
    lines.append('<p align="center">')
    lines.append('  <a href="https://github.com/TharunBabu-05?tab=pull-requests">')
    lines.append(
        f'    <img src="assets/contributions.svg?v={version}" alt="Live contribution telemetry: all authored pull requests" width="100%">'
    )
    lines.append("  </a>")
    lines.append("</p>")
    lines.append("")
    lines.append(
        f"**{total} authored pull requests** across **{len(ordered)} repositories** — "
        f"**{totals['merged']} merged** · **{totals['open']} open** · **{totals['closed']} closed unmerged**."
    )
    lines.append("")
    lines.append("| Repository | Merged | Open | Closed | Total |")
    lines.append("| :--- | ---: | ---: | ---: | ---: |")
    for repo in ordered:
        c = counts[repo]
        lines.append(
            f"| [{repo}](https://github.com/{repo}) | {c['merged']} | {c['open']} | {c['closed']} | **{len(by_repo[repo])}** |"
        )
    lines.append(
        f"| **Total** | **{totals['merged']}** | **{totals['open']}** | **{totals['closed']}** | **{total}** |"
    )
    lines.append("")
    lines.append(
        f'<sub>Auto-synced from the GitHub API on {stamp} by '
        f'<a href="scripts/update_profile.py">scripts/update_profile.py</a>. '
        "Includes merged, open (pending review), and closed pull requests.</sub>"
    )
    lines.append("")
    lines.append("<details>")
    lines.append(f"<summary><b>Browse all {total} authored pull requests (merged · open · closed)</b></summary>")
    lines.append("")
    for repo in ordered:
        c = counts[repo]
        header = f"#### [{repo}](https://github.com/{repo}) — {c['merged']} merged"
        if c["open"]:
            header += f" · {c['open']} open"
        if c["closed"]:
            header += f" · {c['closed']} closed"
        lines.append(header)
        lines.append("")
        lines.append("| PR | Title | Status | Opened |")
        lines.append("| :--- | :--- | :--- | :--- |")
        repo_prs = sorted(
            by_repo[repo],
            key=lambda p: (STATUS_ORDER[p["status"]], _neg_date(p["created"])),
        )
        for pr in repo_prs:
            status_md = STATUS_META[pr["status"]]["md"]
            opened = pr["created"][:10]
            lines.append(
                f"| [#{pr['number']}]({pr['url']}) | {md_escape(pr['title'])} | {status_md} | {opened} |"
            )
        lines.append("")
    lines.append("</details>")
    return "\n".join(lines)


def _neg_date(value: str) -> str:
    # Sort descending by ISO timestamp using an inverted key.
    return "".join(chr(0x10FFFF - ord(ch)) for ch in value)


def render_dashboard_svg(prs: list[dict], now: datetime) -> str:
    ordered, by_repo, counts = group_repos(prs)
    total = len(prs)
    totals = Counter(p["status"] for p in prs)
    merged, open_count, closed = totals["merged"], totals["open"], totals["closed"]
    repo_count = len(ordered)
    stamp = now.strftime("%Y-%m-%d %H:%M UTC")

    top_repos = ordered[:6]
    rest = ordered[6:]
    rows: list[tuple[str, int, int, int, int]] = []
    for repo in top_repos:
        c = counts[repo]
        rows.append((repo, c["merged"], c["open"], c["closed"], len(by_repo[repo])))
    if rest:
        rm = sum(counts[r]["merged"] for r in rest)
        ro = sum(counts[r]["open"] for r in rest)
        rc = sum(counts[r]["closed"] for r in rest)
        rows.append((f"other repositories ({len(rest)})", rm, ro, rc, rm + ro + rc))
    max_total = max((row[4] for row in rows), default=1) or 1

    W, H = 1200, 680
    SANS = "'Segoe UI','SF Pro Display','Helvetica Neue',Arial,sans-serif"
    MONO = "'Cascadia Code','SFMono-Regular',Consolas,monospace"

    style = """
    .live { animation: live 1.9s ease-in-out infinite; }
    @keyframes live { 0%, 100% { opacity: 1; } 50% { opacity: 0.25; } }
    .tw { animation: tw 4.5s ease-in-out infinite; }
    @keyframes tw { 0%, 100% { opacity: 0.15; } 50% { opacity: 0.85; } }
    .sheen { animation: sheen 9s ease-in-out infinite; }
    @keyframes sheen { 0%, 62% { transform: translateX(-260px); opacity: 0; } 70% { opacity: 0.35; } 100% { transform: translateX(1440px); opacity: 0; } }
    """
    defs = """
  <defs>
    <linearGradient id="dbg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#040810"/>
      <stop offset="0.55" stop-color="#071120"/>
      <stop offset="1" stop-color="#0a0b1c"/>
    </linearGradient>
    <radialGradient id="dAuroraA" cx="0.5" cy="0.5" r="0.5">
      <stop offset="0" stop-color="#22d3ee" stop-opacity="0.24"/>
      <stop offset="1" stop-color="#22d3ee" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="dAuroraB" cx="0.5" cy="0.5" r="0.5">
      <stop offset="0" stop-color="#8b5cf6" stop-opacity="0.26"/>
      <stop offset="1" stop-color="#8b5cf6" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="headGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="#f0f9ff"/>
      <stop offset="0.5" stop-color="#7dd3fc"/>
      <stop offset="1" stop-color="#c4b5fd"/>
      <animate attributeName="x1" values="0;0.5;0" dur="8s" repeatCount="indefinite"/>
      <animate attributeName="x2" values="1;1.5;1" dur="8s" repeatCount="indefinite"/>
    </linearGradient>
    <linearGradient id="sheenGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="#ffffff" stop-opacity="0"/>
      <stop offset="0.5" stop-color="#bae6fd" stop-opacity="0.5"/>
      <stop offset="1" stop-color="#ffffff" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="flare" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="#38bdf8" stop-opacity="0"/>
      <stop offset="0.5" stop-color="#a5f3fc" stop-opacity="0.85"/>
      <stop offset="1" stop-color="#38bdf8" stop-opacity="0"/>
    </linearGradient>
    <pattern id="dgrid" width="44" height="44" patternUnits="userSpaceOnUse">
      <path d="M 44 0 L 0 0 0 44" fill="none" stroke="#7dd3fc" stroke-opacity="0.045" stroke-width="1"/>
    </pattern>
    <clipPath id="dframe"><rect width="1200" height="680" rx="24"/></clipPath>
  </defs>
"""
    out: list[str] = []
    out.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="dashTitle dashDesc">'
    )
    out.append('  <title id="dashTitle">Live contribution telemetry for TharunBabu-05</title>')
    out.append(
        f'  <desc id="dashDesc">{total} authored pull requests: {merged} merged, {open_count} open, {closed} closed.</desc>'
    )
    out.append(defs)
    out.append(f"  <style>{style}</style>")
    out.append('  <g clip-path="url(#dframe)">')
    out.append(f'    <rect width="{W}" height="{H}" fill="url(#dbg)"/>')
    out.append(f'    <rect width="{W}" height="{H}" fill="url(#dgrid)"/>')
    out.append(
        '    <circle cx="130" cy="40" r="280" fill="url(#dAuroraA)" opacity="0.5">'
        '<animateTransform attributeName="transform" type="translate" values="0 0; 30 16; 0 0" dur="15s" repeatCount="indefinite"/></circle>'
    )
    out.append(
        '    <circle cx="1090" cy="640" r="300" fill="url(#dAuroraB)" opacity="0.5">'
        '<animateTransform attributeName="transform" type="translate" values="0 0; -36 -20; 0 0" dur="18s" repeatCount="indefinite"/></circle>'
    )
    out.append('    <g fill="#d8f3ff">')
    for i, (cx, cy, r) in enumerate(
        [(300, 28, 1.1), (420, 54, 0.8), (520, 26, 1.3), (700, 42, 0.9), (820, 22, 1.1), (980, 48, 0.8), (1110, 24, 1.2)]
    ):
        out.append(
            f'      <circle class="tw" cx="{cx}" cy="{cy}" r="{r}" style="animation-delay:-{0.4 + i * 0.55:.2f}s;animation-duration:{3.6 + (i % 3) * 0.7:.1f}s"/>'
        )
    out.append("    </g>")
    out.append("    <g>")
    out.append(
        '      <rect x="40" y="22" width="146" height="22" rx="11" fill="#081a2c" stroke="#34d399" stroke-opacity="0.35"/>'
    )
    out.append('      <circle class="live" cx="54" cy="33" r="3.6" fill="#34d399"/>')
    out.append(
        f'      <text x="64" y="36.5" font-family="{MONO}" font-size="9.5" letter-spacing="1.4" fill="#6ee7b7">LIVE TELEMETRY</text>'
    )
    out.append(
        f'      <text x="1160" y="36" text-anchor="end" font-family="{MONO}" font-size="12" letter-spacing="2" fill="#7dd3fc">THARUNBABU-05</text>'
    )
    out.append(
        f'      <text x="1160" y="55" text-anchor="end" font-family="{MONO}" font-size="9.5" letter-spacing="1" fill="#5f718c">SYNCED {esc(stamp)}</text>'
    )
    out.append(
        f'      <text x="40" y="75" font-family="{SANS}" font-size="24" font-weight="800" letter-spacing="2.4" fill="url(#headGrad)">CONTRIBUTION MATRIX</text>'
    )
    out.append(
        f'      <text x="1160" y="74" text-anchor="end" font-family="{SANS}" font-size="12.5" fill="#8fa2bd">all authored pull requests · merged, open &amp; closed</text>'
    )
    out.append('      <line x1="40" y1="92" x2="1160" y2="92" stroke="#1b2f4a" stroke-width="1"/>')
    out.append(
        '      <rect x="0" y="91" width="180" height="2" fill="url(#flare)" opacity="0.8">'
        '<animate attributeName="x" values="-180;1200" dur="6s" repeatCount="indefinite"/></rect>'
    )
    out.append("    </g>")

    card_specs = [
        ("TOTAL PULL REQUESTS", "01", str(total), f"across {repo_count} repositories", "#e6edf3", "#38bdf8", 1.0 if total else 0.0),
        (
            "MERGED",
            "02",
            str(merged),
            f"{(merged / total * 100) if total else 0:.0f}% of authored PRs",
            "#3fb950",
            "#3fb950",
            merged / total if total else 0.0,
        ),
        ("OPEN / IN REVIEW", "03", str(open_count), "awaiting review or CI", "#fbbf24", "#fbbf24", open_count / total if total else 0.0),
        ("CLOSED UNMERGED", "04", str(closed), "closed without merge", "#94a3b8", "#64748b", closed / total if total else 0.0),
    ]
    for i, (label, idx, value, sub, accent, bar_color, ratio) in enumerate(card_specs):
        x = 40 + i * 284
        w = 268
        bar_w = w - 40
        fg_w = round(bar_w * max(0.0, min(1.0, ratio)), 2)
        out.append("    <g>")
        out.append(
            f'      <rect x="{x}" y="112" width="{w}" height="112" rx="16" fill="#081120" fill-opacity="0.92" stroke="#172a45"/>'
        )
        out.append(f'      <rect x="{x + 20}" y="112" width="46" height="2.5" rx="1.25" fill="{accent}" opacity="0.85"/>')
        out.append(
            f'      <text x="{x + 20}" y="137" font-family="{MONO}" font-size="10.5" letter-spacing="1.3" fill="#8b9bb4">{esc(label)}</text>'
        )
        out.append(
            f'      <text x="{x + w - 20}" y="137" text-anchor="end" font-family="{MONO}" font-size="9.5" letter-spacing="1" fill="#3d4f68">{idx}</text>'
        )
        out.append(
            f'      <text x="{x + 20}" y="182" font-family="{SANS}" font-size="46" font-weight="800" fill="{accent}">{value}</text>'
        )
        out.append(f'      <text x="{x + 20}" y="203" font-family="{SANS}" font-size="11.5" fill="#7f90aa">{esc(sub)}</text>')
        out.append(f'      <rect x="{x + 20}" y="212" width="{bar_w}" height="4" rx="2" fill="#122138"/>')
        if fg_w > 0:
            out.append(f'      <g transform="translate({x + 20},212)">')
            out.append(
                '        <g><animateTransform attributeName="transform" type="scale" from="0 1" to="1 1" dur="1.2s" begin="0s" fill="freeze"/>'
                f'<rect x="0" y="0" width="{fg_w}" height="4" rx="2" fill="{bar_color}"/></g>'
            )
            out.append("      </g>")
        out.append("    </g>")

    # Repository impact panel
    panel_x, panel_y, panel_w, panel_h = 40, 246, 690, 390
    out.append(
        f'    <rect x="{panel_x}" y="{panel_y}" width="{panel_w}" height="{panel_h}" rx="16" fill="#081120" fill-opacity="0.92" stroke="#172a45"/>'
    )
    out.append(
        f'    <text x="{panel_x + 20}" y="278" font-family="{MONO}" font-size="11" letter-spacing="1.6" fill="#8b9bb4">REPOSITORY IMPACT</text>'
    )
    out.append(
        f'    <text x="{panel_x + panel_w - 20}" y="278" text-anchor="end" font-family="{MONO}" font-size="9.5" letter-spacing="1" fill="#5f718c">TOTAL  |  MERGED \u00b7 OPEN \u00b7 CLOSED</text>'
    )
    bar_x, bar_w = 282, 318
    for i, (repo, rm, ro, rc, rtotal) in enumerate(rows):
        row_y = 300 + i * 42
        out.append("    <g>")
        label = repo if len(repo) <= 30 else repo[:29] + "\u2026"
        out.append(
            f'      <text x="{panel_x + 20}" y="{row_y + 19}" font-family="{SANS}" font-size="12.5" fill="#c7d5e8">{esc(label)}</text>'
        )
        out.append(f'      <rect x="{bar_x}" y="{row_y + 8}" width="{bar_w}" height="10" rx="5" fill="#0e1b2e"/>')
        out.append(f'      <g transform="translate({bar_x},{row_y + 8})">')
        out.append(
            f'        <g><animateTransform attributeName="transform" type="scale" from="0 1" to="1 1" dur="0.9s" begin="{0.15 + i * 0.08:.2f}s" fill="freeze"/>'
        )
        cursor = 0.0
        for count, color in ((rm, "#3fb950"), (ro, "#f59e0b"), (rc, "#64748b")):
            if count:
                seg = bar_w * count / max_total
                out.append(f'          <rect x="{cursor:.2f}" y="0" width="{seg:.2f}" height="10" fill="{color}"/>')
                cursor += seg
        out.append("        </g>")
        out.append("      </g>")
        out.append(
            f'      <text x="{panel_x + panel_w - 20}" y="{row_y + 19}" text-anchor="end" font-family="{MONO}" font-size="11.5" fill="#e6edf3">{rtotal}'
            f'<tspan fill="#3fb950"> {rm}</tspan><tspan fill="#3d4f68"> \u00b7</tspan>'
            f'<tspan fill="#fbbf24"> {ro}</tspan><tspan fill="#3d4f68"> \u00b7</tspan>'
            f'<tspan fill="#94a3b8"> {rc}</tspan></text>'
        )
        out.append("    </g>")

    # Signals panel
    sx, sy, sw, sh = 750, 246, 410, 390
    out.append(
        f'    <rect x="{sx}" y="{sy}" width="{sw}" height="{sh}" rx="16" fill="#081120" fill-opacity="0.92" stroke="#172a45"/>'
    )
    out.append(
        f'    <text x="{sx + 20}" y="278" font-family="{MONO}" font-size="11" letter-spacing="1.6" fill="#8b9bb4">STATUS MIX</text>'
    )
    cx, cy, radius = sx + 86, 342, 50
    circumference = 2 * 3.141592653589793 * radius
    segments = [("merged", merged, "#3fb950"), ("open", open_count, "#f59e0b"), ("closed", closed, "#64748b")]
    out.append(f'    <g transform="rotate(-90 {cx} {cy})">')
    out.append(f'      <circle cx="{cx}" cy="{cy}" r="{radius}" fill="none" stroke="#0e1b2e" stroke-width="13"/>')
    offset = 0.0
    for status_key, count, color in segments:
        if not count or not total:
            continue
        length = circumference * count / total
        gap = max(circumference - length, 0.0)
        out.append(
            f'      <circle cx="{cx}" cy="{cy}" r="{radius}" fill="none" stroke="{color}" stroke-width="13" '
            f'stroke-dasharray="{length:.2f} {gap:.2f}" stroke-dashoffset="{-offset:.2f}" stroke-linecap="butt">'
            f'<animate attributeName="stroke-dasharray" from="0 {circumference:.2f}" to="{length:.2f} {gap:.2f}" dur="1.1s" begin="0.2s" fill="freeze"/>'
            f"</circle>"
        )
        offset += length
    out.append("    </g>")
    out.append(
        f'    <circle cx="{cx}" cy="{cy}" r="{radius + 13}" fill="none" stroke="#38bdf8" stroke-opacity="0.16" stroke-width="1" stroke-dasharray="3 7">'
        f'<animateTransform attributeName="transform" type="rotate" from="0 {cx} {cy}" to="360 {cx} {cy}" dur="28s" repeatCount="indefinite"/></circle>'
    )
    out.append(
        f'    <text x="{cx}" y="{cy + 7}" text-anchor="middle" font-family="{SANS}" font-size="27" font-weight="800" fill="#e6edf3">{total}</text>'
    )
    out.append(
        f'    <text x="{cx}" y="{cy + 23}" text-anchor="middle" font-family="{MONO}" font-size="8.5" letter-spacing="1.4" fill="#6f819b">TOTAL PRS</text>'
    )
    legend_x = sx + 178
    for i, (status_key, count, color) in enumerate(segments):
        ly = 314 + i * 26
        pct = (count / total * 100) if total else 0.0
        meta = STATUS_META[status_key]
        out.append(f'    <circle cx="{legend_x + 5}" cy="{ly - 4}" r="4.5" fill="{color}"/>')
        out.append(
            f'    <text x="{legend_x + 18}" y="{ly}" font-family="{SANS}" font-size="12.5" fill="#c7d5e8">{meta["label"].title()}</text>'
        )
        out.append(
            f'    <text x="{sx + sw - 20}" y="{ly}" text-anchor="end" font-family="{MONO}" font-size="11.5" fill="{color}">{count} <tspan fill="#5f718c">({pct:.0f}%)</tspan></text>'
        )
    out.append(
        f'    <line x1="{sx + 20}" y1="408" x2="{sx + sw - 20}" y2="408" stroke="#172a45" stroke-width="1"/>'
    )
    out.append(
        f'    <text x="{sx + 20}" y="428" font-family="{MONO}" font-size="10" letter-spacing="1.5" fill="#6f819b">LATEST SIGNALS</text>'
    )
    latest = sorted(prs, key=lambda p: (p["created"], p["number"]), reverse=True)[:3]
    if not latest:
        out.append(
            f'    <text x="{sx + 20}" y="468" font-family="{SANS}" font-size="12.5" fill="#7f90aa">No authored pull requests found yet.</text>'
        )
    for i, pr in enumerate(latest):
        row_y = 438 + i * 60
        meta = STATUS_META[pr["status"]]
        color = meta["color"]
        out.append(f'    <g transform="translate({sx + 20},{row_y})">')
        out.append(
            f'      <rect x="0" y="0" width="66" height="20" rx="10" fill="{color}" fill-opacity="0.13" stroke="{color}" stroke-opacity="0.55"/>'
        )
        out.append(
            f'      <text x="33" y="13.5" text-anchor="middle" font-family="{MONO}" font-size="8.5" letter-spacing="0.9" fill="{color}">{meta["label"]}</text>'
        )
        repo_label = pr["repo"] if len(pr["repo"]) <= 34 else pr["repo"][:33] + "\u2026"
        out.append(
            f'      <text x="78" y="13.5" font-family="{MONO}" font-size="10.5" fill="#8fa2bd">{esc(repo_label)} #{pr["number"]}</text>'
        )
        title = pr["title"] if len(pr["title"]) <= 54 else pr["title"][:53] + "\u2026"
        out.append(
            f'      <text x="0" y="39" font-family="{SANS}" font-size="12.5" fill="#dbe7f5">{esc(title)}</text>'
        )
        if i < len(latest) - 1:
            out.append('      <line x1="0" y1="51" x2="370" y2="51" stroke="#122138" stroke-width="1"/>')
        out.append("    </g>")

    # Footer
    out.append(
        f'    <text x="42" y="660" font-family="{MONO}" font-size="9.5" letter-spacing="1.1" fill="#4f6280">AUTO-GENERATED FROM THE GITHUB API  //  scripts/update_profile.py</text>'
    )
    out.append(
        f'    <text x="1158" y="660" text-anchor="end" font-family="{MONO}" font-size="9.5" letter-spacing="1.1" fill="#4f6280">github.com/TharunBabu-05</text>'
    )
    out.append('    <g class="sheen" opacity="0"><rect x="0" y="-40" width="150" height="760" fill="url(#sheenGrad)" transform="skewX(-18)"/></g>')
    out.append('    <rect width="1200" height="680" fill="none" stroke="#38bdf8" stroke-opacity="0.2" stroke-width="1.5" rx="24"/>')
    out.append("  </g>")
    out.append(f"  <!-- fingerprint:{prs_fingerprint(prs)} -->")
    out.append("</svg>")
    return "\n".join(out) + "\n"


def prs_fingerprint(prs: list[dict]) -> str:
    import hashlib

    payload = sorted(
        (p["repo"], p["number"], p["status"], p["title"], p["created"][:10]) for p in prs
    )
    raw = json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def replace_section(readme_text: str, block: str) -> str:
    start = readme_text.find(START)
    end = readme_text.find(END)
    if start == -1 or end == -1 or end < start:
        raise SystemExit(f"README markers not found: {START} ... {END}")
    end += len(END)
    return readme_text[:start] + block + readme_text[end:]


def main() -> int:
    token = get_token()
    if not token:
        print("GITHUB_TOKEN (or GH_TOKEN) is required.", file=sys.stderr)
        return 2
    prs = fetch_prs(token)
    if not prs:
        print("No pull requests returned; refusing to overwrite profile telemetry.", file=sys.stderr)
        return 1
    fingerprint = prs_fingerprint(prs)
    readme_bytes = README.read_bytes()
    readme_text = README.read_text(encoding="utf-8")
    existing_svg = DASHBOARD.read_text(encoding="utf-8") if DASHBOARD.exists() else ""
    force = "--force" in sys.argv[1:]
    if (
        not force
        and f"<!-- fingerprint:{fingerprint} -->" in existing_svg
        and START in readme_text
        and END in readme_text
    ):
        print(f"No contribution changes detected ({len(prs)} PRs, fingerprint {fingerprint}).")
        return 0
    now = datetime.now(timezone.utc)
    readme_block = START + "\n" + render_readme_section(prs, now) + "\n" + END
    updated_readme = replace_section(readme_text, readme_block)
    svg = render_dashboard_svg(prs, now)
    DASHBOARD.parent.mkdir(parents=True, exist_ok=True)
    DASHBOARD.write_text(svg, encoding="utf-8", newline="\n")
    README.write_text(updated_readme, encoding="utf-8", newline="\r\n" if b"\r\n" in readme_bytes else "\n")
    totals = Counter(p["status"] for p in prs)
    print(
        f"Updated telemetry: {len(prs)} PRs "
        f"({totals['merged']} merged, {totals['open']} open, {totals['closed']} closed), fingerprint {fingerprint}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

