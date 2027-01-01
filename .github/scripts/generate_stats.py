#!/usr/bin/env python3
"""Generate self-hosted Onyx & Gold (dark) and Ivory & Bronze (light) GitHub stats SVGs.

Uses only the Python standard library so it runs with zero installs inside GitHub Actions.
Replaces third-party stats cards that can suffer outages or rate limits.
"""

from __future__ import annotations

import html
import json
import os
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "Gautam369-web")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
OUT_DIR = Path(os.environ.get("STATS_OUT_DIR", "assets"))

LANG_COLORS = {
    "TypeScript": "#38bdf8",
    "JavaScript": "#facc15",
    "Java": "#e07a5f",
    "HTML": "#f97316",
    "CSS": "#a78bfa",
    "Python": "#4ade80",
    "C++": "#f472b6",
    "C": "#94a3b8",
    "Rust": "#fb923c",
    "Shell": "#34d399",
}


def api_request(url: str, method: str = "GET", payload: dict | None = None) -> dict | list:
    headers = {
        "User-Agent": f"{USERNAME}-profile-stats",
        "Accept": "application/vnd.github+json",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_contributions_graphql() -> dict[str, int]:
    """Fetch contribution totals via GitHub GraphQL (requires GITHUB_TOKEN)."""
    if not TOKEN:
        return {}
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          totalCommitContributions
          totalPullRequestContributions
          totalIssueContributions
          restrictedContributionsCount
          contributionCalendar {
            totalContributions
          }
        }
      }
    }
    """
    try:
        res = api_request(
            "https://api.github.com/graphql",
            method="POST",
            payload={"query": query, "variables": {"login": USERNAME}},
        )
        cc = (
            res.get("data", {})
            .get("user", {})
            .get("contributionsCollection", {})
        )
        return {
            "total_contributions": int(
                cc.get("contributionCalendar", {}).get("totalContributions", 0)
            ),
            "commits": int(cc.get("totalCommitContributions", 0))
            + int(cc.get("restrictedContributionsCount", 0)),
            "prs": int(cc.get("totalPullRequestContributions", 0)),
            "issues": int(cc.get("totalIssueContributions", 0)),
        }
    except Exception:
        return {}


def fetch_stats() -> dict:
    user = api_request(f"https://api.github.com/users/{USERNAME}")
    repos: list[dict] = []
    page = 1
    while True:
        batch = api_request(
            f"https://api.github.com/users/{USERNAME}/repos?per_page=100&page={page}&type=owner"
        )
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    own_repos = [r for r in repos if not r.get("fork")]
    stars = sum(int(r.get("stargazers_count", 0)) for r in own_repos)
    forks = sum(int(r.get("forks_count", 0)) for r in own_repos)
    langs = Counter(r["language"] for r in own_repos if r.get("language"))
    total_lang_repos = sum(langs.values()) or 1
    top_langs = [
        (name, count, round(count * 100.0 / total_lang_repos, 1))
        for name, count in langs.most_common(6)
    ]

    contrib = fetch_contributions_graphql()
    created_year = (user.get("created_at") or "2023")[:4]

    return {
        "name": user.get("name") or USERNAME,
        "login": user.get("login") or USERNAME,
        "public_repos": int(user.get("public_repos", len(own_repos))),
        "stars": stars,
        "forks": forks,
        "followers": int(user.get("followers", 0)),
        "created_year": created_year,
        "top_langs": top_langs,
        "total_contributions": contrib.get("total_contributions", 0),
        "commits": contrib.get("commits", 0),
        "prs": contrib.get("prs", 0),
        "issues": contrib.get("issues", 0),
        "updated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
    }


def render_svg(stats: dict, theme: str = "dark") -> str:
    if theme == "light":
        bg = "#faf8f3"
        border = "#9e7416"
        border_op = "0.52"
        title = "#8c6511"
        text = "#18181b"
        muted = "#52525b"
        track = "#e7e1d3"
        accent = "#9e7416"
        accent_hi = "#c99b2a"
        divider = "#d6cbb2"
    else:
        bg = "#0c0c0e"
        border = "#d4af37"
        border_op = "0.45"
        title = "#fde68a"
        text = "#f5f5f0"
        muted = "#a3a3a3"
        track = "#1e1e24"
        accent = "#d4af37"
        accent_hi = "#fde68a"
        divider = "#2a261b"

    # Left column metrics
    metric_rows = [
        ("PUBLIC REPOSITORIES", f"{stats['public_repos']}"),
        ("STARS EARNED", f"{stats['stars']}"),
        ("FOLLOWERS", f"{stats['followers']}"),
        ("FORKS", f"{stats['forks']}"),
    ]
    if stats["total_contributions"] > 0:
        metric_rows.append(("YEARLY CONTRIBUTIONS", f"{stats['total_contributions']:,}"))
    else:
        metric_rows.append(("ACTIVE SINCE", stats["created_year"]))

    left_items = []
    for idx, (label, val) in enumerate(metric_rows):
        y = 104 + idx * 34
        left_items.append(
            f'<text x="44" y="{y}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="10.5" letter-spacing="1.6" fill="{muted}">{html.escape(label)}</text>'
            f'<text x="356" y="{y}" text-anchor="end" font-family="Georgia, \'Times New Roman\', serif" '
            f'font-size="18" font-weight="600" fill="{text}">{html.escape(val)}</text>'
        )
        if idx < len(metric_rows) - 1:
            left_items.append(
                f'<line x1="44" y1="{y + 11}" x2="356" y2="{y + 11}" stroke="{divider}" stroke-width="0.7"/>'
            )

    # Stacked bar + legend for top languages (by repo share)
    bar_x, bar_y, bar_w, bar_h = 416, 92, 340, 12
    bar_segs = []
    cur_x = bar_x
    total_pct = sum(pct for _, _, pct in stats["top_langs"]) or 100.0
    for idx, (lang, _, pct) in enumerate(stats["top_langs"]):
        seg_w = (bar_w * pct / total_pct) if idx < len(stats["top_langs"]) - 1 else (bar_x + bar_w - cur_x)
        color = LANG_COLORS.get(lang, accent)
        bar_segs.append(
            f'<rect x="{cur_x:.2f}" y="{bar_y}" width="{max(seg_w, 0):.2f}" height="{bar_h}" fill="{color}"/>'
        )
        cur_x += seg_w

    legend_items = []
    for idx, (lang, count, pct) in enumerate(stats["top_langs"]):
        col = idx % 2
        row = idx // 2
        lx = 416 + col * 176
        ly = 136 + row * 38
        color = LANG_COLORS.get(lang, accent)
        legend_items.append(
            f'<circle cx="{lx + 5}" cy="{ly - 4}" r="4.5" fill="{color}"/>'
            f'<text x="{lx + 17}" y="{ly}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="11.5" font-weight="600" fill="{text}">{html.escape(lang)}</text>'
            f'<text x="{lx + 17}" y="{ly + 15}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="9.5" fill="{muted}">{pct:.1f}% · {count} {"repo" if count == 1 else "repos"}</text>'
        )

    # Corner accents + clean clip path for stacked bar
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 286" width="800" height="286" role="img" aria-label="GitHub Stats for {html.escape(stats['login'])}">
  <defs>
    <clipPath id="lang-bar-clip-{theme}">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="6"/>
    </clipPath>
    <linearGradient id="accent-line-{theme}" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="{accent}" stop-opacity="0.9"/>
      <stop offset="1" stop-color="{accent_hi}" stop-opacity="0.25"/>
    </linearGradient>
  </defs>

  <rect width="800" height="286" rx="12" fill="{bg}"/>
  <rect x="8" y="8" width="784" height="270" rx="8" fill="none" stroke="{border}" stroke-width="0.9" stroke-opacity="{border_op}"/>
  <g stroke="{accent_hi}" stroke-width="1.4" fill="none" opacity="0.8">
    <path d="M 8 24 L 8 8 L 24 8"/>
    <path d="M 776 8 L 792 8 L 792 24"/>
    <path d="M 792 262 L 792 278 L 776 278"/>
    <path d="M 24 278 L 8 278 L 8 262"/>
  </g>

  <!-- Header -->
  <text x="44" y="46" font-family="Georgia, 'Times New Roman', serif" font-size="18" font-style="italic" fill="{title}">GitHub Telemetry</text>
  <text x="756" y="46" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10" letter-spacing="2.2" fill="{muted}">@{html.escape(stats['login'].upper())} · UPDATED {stats['updated_utc']}</text>
  <line x1="44" y1="60" x2="756" y2="60" stroke="url(#accent-line-{theme})" stroke-width="0.9"/>

  <!-- Left column: core stats -->
  {''.join(left_items)}

  <!-- Center divider -->
  <line x1="386" y1="80" x2="386" y2="248" stroke="{divider}" stroke-width="0.9"/>

  <!-- Right column: language share by owned public repos -->
  <text x="416" y="80" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10" letter-spacing="2" fill="{muted}">LANGUAGE SHARE (PUBLIC REPOS)</text>
  <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="6" fill="{track}"/>
  <g clip-path="url(#lang-bar-clip-{theme})">
    {''.join(bar_segs)}
  </g>
  {''.join(legend_items)}
</svg>
"""


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stats = fetch_stats()
    (OUT_DIR / "github-stats.svg").write_text(render_svg(stats, "dark"), encoding="utf-8")
    (OUT_DIR / "github-stats-light.svg").write_text(render_svg(stats, "light"), encoding="utf-8")
    print(
        f"Generated stats SVGs for @{stats['login']}: "
        f"{stats['public_repos']} repos, {stats['stars']} stars, {stats['followers']} followers, "
        f"{stats['total_contributions']} yearly contribs"
    )


if __name__ == "__main__":
    main()
