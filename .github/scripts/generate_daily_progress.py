#!/usr/bin/env python3
"""Generate self-hosted Daily Progress Pulse SVGs, Live Activity Pulse SVGs,
and update the rolling 7-day progress section inside README.md.

Uses only the Python standard library so it runs inside GitHub Actions with zero
installs and zero external PAT secrets (uses the built-in GITHUB_TOKEN).
Falls back gracefully to public HTML + REST APIs if GITHUB_TOKEN is not set.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

USERNAME = os.environ.get("GITHUB_USERNAME", "Gautam369-web")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
IST = timezone(timedelta(hours=5, minutes=30))

README_START = "<!-- DAILY-PROGRESS:START -->"
README_END = "<!-- DAILY-PROGRESS:END -->"

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    login
    name
    followers { totalCount }
    repositories(first: 25, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, orderBy: {field: PUSHED_AT, direction: DESC}) {
      totalCount
      nodes {
        name
        description
        isPrivate
        pushedAt
        defaultBranchRef { name }
        primaryLanguage { name }
        stargazerCount
        releases(first: 3, orderBy: {field: CREATED_AT, direction: DESC}) {
          nodes { tagName name publishedAt isDraft isPrerelease }
        }
      }
    }
    pullRequests(first: 10, orderBy: {field: CREATED_AT, direction: DESC}) {
      nodes {
        title
        number
        state
        createdAt
        mergedAt
        repository { name nameWithOwner isPrivate }
      }
    }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      totalRepositoryContributions
      restrictedContributionsCount
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
            contributionLevel
          }
        }
      }
    }
  }
}
"""

LEVEL_MAP = {
    "NONE": 0,
    "FIRST_QUARTILE": 1,
    "SECOND_QUARTILE": 2,
    "THIRD_QUARTILE": 3,
    "FOURTH_QUARTILE": 4,
}


def api_request(url: str, method: str = "GET", payload: dict | None = None) -> Any:
    headers = {
        "User-Agent": f"{USERNAME}-daily-progress",
        "Accept": "application/vnd.github+json",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_contributions_html_fallback() -> list[dict]:
    req = urllib.request.Request(
        f"https://github.com/users/{USERNAME}/contributions",
        headers={"User-Agent": f"{USERNAME}-daily-progress"},
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        page = resp.read().decode("utf-8")

    tooltip_counts: dict[str, int] = {}
    for m in re.finditer(
        r'for="([^"]+)"[^>]*class="sr-only position-absolute">([^<]+)</tool-tip>',
        page,
    ):
        txt = m.group(2).strip()
        if re.match(r"^No contributions", txt, re.I):
            tooltip_counts[m.group(1)] = 0
        else:
            num = re.match(r"^(\d[\d,]*)", txt)
            tooltip_counts[m.group(1)] = int(num.group(1).replace(",", "")) if num else 1

    days: list[dict] = []
    for m in re.finditer(r"<td[^>]*ContributionCalendar-day[^>]*>", page):
        tag = m.group(0)
        id_m = re.search(r'\bid="([^"]+)"', tag)
        date_m = re.search(r'\bdata-date="(\d{4}-\d{2}-\d{2})"', tag)
        level_m = re.search(r'\bdata-level="(\d)"', tag)
        if not (id_m and date_m and level_m):
            continue
        level = int(level_m.group(1))
        count = tooltip_counts.get(id_m.group(1), level if level > 0 else 0)
        days.append({"date": date_m.group(1), "count": count, "level": level})
    days.sort(key=lambda d: d["date"])
    return days


def fetch_live_data() -> dict[str, Any]:
    if TOKEN:
        res = api_request(
            "https://api.github.com/graphql",
            method="POST",
            payload={"query": GRAPHQL_QUERY, "variables": {"login": USERNAME}},
        )
        if "errors" in res and not res.get("data"):
            raise RuntimeError(f"GraphQL error: {res['errors']}")
        return res

    days = fetch_contributions_html_fallback()
    try:
        repos = api_request(
            f"https://api.github.com/users/{USERNAME}/repos?per_page=25&type=owner&sort=pushed"
        )
        if not isinstance(repos, list):
            repos = []
    except Exception:
        repos = []
    return {
        "data": {
            "user": {
                "login": USERNAME,
                "repositories": {
                    "totalCount": len([r for r in repos if not r.get("fork")]),
                    "nodes": [
                        {
                            "name": r["name"],
                            "description": r.get("description"),
                            "isPrivate": bool(r.get("private")),
                            "pushedAt": r.get("pushed_at"),
                            "primaryLanguage": {"name": r["language"]} if r.get("language") else None,
                            "stargazerCount": r.get("stargazers_count", 0),
                            "releases": {"nodes": []},
                        }
                        for r in repos
                        if not r.get("fork") and not r.get("private")
                    ],
                },
                "pullRequests": {"nodes": []},
                "contributionsCollection": {
                    "totalCommitContributions": 0,
                    "totalPullRequestContributions": 0,
                    "totalIssueContributions": 0,
                    "totalRepositoryContributions": 0,
                    "restrictedContributionsCount": 0,
                    "contributionCalendar": {
                        "totalContributions": sum(d["count"] for d in days),
                        "weeks": [
                            {
                                "contributionDays": [
                                    {
                                        "date": d["date"],
                                        "contributionCount": d["count"],
                                        "contributionLevel": list(LEVEL_MAP.keys())[min(d["level"], 4)],
                                    }
                                    for d in days
                                ]
                            }
                        ],
                    },
                },
            }
        }
    }


def compute_metrics(raw: dict[str, Any], now_utc: datetime) -> dict[str, Any]:
    user = raw["data"]["user"]
    cc = user["contributionsCollection"]
    cal = cc["contributionCalendar"]

    days: list[dict[str, Any]] = []
    for week in cal.get("weeks", []):
        for d in week.get("contributionDays", []):
            lvl_raw = d.get("contributionLevel", "NONE")
            level = LEVEL_MAP.get(lvl_raw, 0) if isinstance(lvl_raw, str) else int(lvl_raw)
            days.append(
                {
                    "date": d["date"],
                    "count": int(d.get("contributionCount", 0)),
                    "level": level,
                }
            )
    days.sort(key=lambda d: d["date"])
    if not days:
        raise RuntimeError("Contribution calendar is empty.")

    now_ist = now_utc.astimezone(IST)
    # Trim any future dates beyond IST/UTC calendar edge just in case
    max_date = max(now_utc.strftime("%Y-%m-%d"), now_ist.strftime("%Y-%m-%d"))
    days = [d for d in days if d["date"] <= max_date]

    total_year = int(cal.get("totalContributions") or sum(d["count"] for d in days))
    longest_streak = 0
    run = 0
    for d in days:
        if d["count"] > 0:
            run += 1
            longest_streak = max(longest_streak, run)
        else:
            run = 0

    current_streak = 0
    for idx in range(len(days) - 1, -1, -1):
        if days[idx]["count"] > 0:
            current_streak += 1
        elif idx < len(days) - 1:
            break

    today = days[-1]
    yesterday = days[-2] if len(days) >= 2 else {"date": today["date"], "count": 0, "level": 0}
    last_7 = days[-7:]
    prev_7 = days[-14:-7] if len(days) >= 14 else days[: max(0, len(days) - 7)]
    last_30 = days[-30:]

    sum_7 = sum(d["count"] for d in last_7)
    sum_prev_7 = sum(d["count"] for d in prev_7)
    if sum_prev_7 > 0:
        week_delta_pct = ((sum_7 - sum_prev_7) / sum_prev_7) * 100.0
    elif sum_7 > 0:
        week_delta_pct = 100.0
    else:
        week_delta_pct = 0.0

    sum_30 = sum(d["count"] for d in last_30)
    active_30 = sum(1 for d in last_30 if d["count"] > 0)
    avg_30 = sum_30 / max(1, len(last_30))
    peak_30_day = max(last_30, key=lambda d: d["count"])

    active_12m = sum(1 for d in days if d["count"] > 0)

    # 12-month contribution mix (from GraphQL)
    public_commits = int(cc.get("totalCommitContributions", 0))
    private_commits = int(cc.get("restrictedContributionsCount", 0))
    prs = int(cc.get("totalPullRequestContributions", 0))
    new_repos = int(cc.get("totalRepositoryContributions", 0))
    issues = int(cc.get("totalIssueContributions", 0))

    # Year progress in IST
    year = now_ist.year
    day_of_year = now_ist.timetuple().tm_yday
    is_leap = (year % 4 == 0 and year % 100 != 0) or (year % 400 == 0)
    days_in_year = 366 if is_leap else 365
    year_pct = (day_of_year / days_in_year) * 100.0

    # Public shipping log events (strictly public repos, never leak private repo names!)
    events: list[dict[str, str]] = []
    seen_keys: set[tuple[str, str]] = set()
    profile_repo_lower = USERNAME.lower()

    for repo in user.get("repositories", {}).get("nodes", []):
        if repo.get("isPrivate"):
            continue
        rname = repo.get("name", "")
        lang = (repo.get("primaryLanguage") or {}).get("name") or ""
        is_profile_repo = rname.lower() == profile_repo_lower

        for rel in (repo.get("releases") or {}).get("nodes", []):
            if rel.get("isDraft") or not rel.get("publishedAt"):
                continue
            date_iso = rel["publishedAt"][:10]
            key = ("release", f"{rname}:{rel['tagName']}")
            if key in seen_keys:
                continue
            seen_keys.add(key)
            events.append(
                {
                    "sort": rel["publishedAt"],
                    "date": date_iso,
                    "kind": "RELEASE",
                    "prefix": "Released ",
                    "highlight": rel["tagName"],
                    "middle": " on ",
                    "repo": rname,
                    "badge": "RELEASE",
                }
            )

        pushed_at = repo.get("pushedAt") or ""
        if pushed_at and not is_profile_repo:
            date_iso = pushed_at[:10]
            # Skip redundant push row when a release was already logged on the exact same repo+day
            if any(e["kind"] == "RELEASE" and e["repo"] == rname and e["date"] == date_iso for e in events):
                continue
            key = ("push", f"{rname}:{date_iso}")
            if key in seen_keys:
                continue
            seen_keys.add(key)
            events.append(
                {
                    "sort": pushed_at,
                    "date": date_iso,
                    "kind": "PUSH",
                    "prefix": "Updated ",
                    "highlight": rname,
                    "middle": "",
                    "repo": rname,
                    "badge": lang.upper() if lang else "REPO",
                }
            )

    for pr in (user.get("pullRequests") or {}).get("nodes", []):
        repo_info = pr.get("repository") or {}
        if repo_info.get("isPrivate"):
            continue
        if pr.get("state") != "MERGED" or not pr.get("mergedAt"):
            continue
        rname = repo_info.get("name", "")
        title = pr.get("title", "").strip()
        if rname.lower() == profile_repo_lower and title.lower().startswith("chore:"):
            continue
        if len(title) <= 34:
            short_title = title
        else:
            trimmed = title[:32].rsplit(" ", 1)[0].rstrip(" ,;:-")
            short_title = (trimmed if trimmed else title[:31]) + "..."
        events.append(
            {
                "sort": pr["mergedAt"],
                "date": pr["mergedAt"][:10],
                "kind": "PR",
                "prefix": f"Merged #{pr['number']} ({short_title}) in ",
                "highlight": rname,
                "middle": "",
                "repo": rname,
                "badge": "MERGED",
            }
        )

    events.sort(key=lambda e: e["sort"], reverse=True)
    # Cap at 6 crisp public milestones
    timeline = events[:6]

    return {
        "login": user.get("login") or USERNAME,
        "now_ist_date": now_ist.strftime("%Y-%m-%d"),
        "now_ist_stamp": now_ist.strftime("%Y-%m-%d %H:%M IST"),
        "year": year,
        "day_of_year": day_of_year,
        "days_in_year": days_in_year,
        "year_pct": year_pct,
        "total_year": total_year,
        "active_12m": active_12m,
        "total_days_12m": len(days),
        "longest_streak": longest_streak,
        "current_streak": current_streak,
        "today": today,
        "yesterday": yesterday,
        "last_7": last_7,
        "sum_7": sum_7,
        "sum_prev_7": sum_prev_7,
        "week_delta_pct": week_delta_pct,
        "last_30": last_30,
        "sum_30": sum_30,
        "active_30": active_30,
        "avg_30": avg_30,
        "peak_30_day": peak_30_day,
        "mix": {
            "private_commits": private_commits,
            "public_commits": public_commits,
            "new_repos": new_repos,
            "prs": prs,
            "issues": issues,
        },
        "timeline": timeline,
    }


def palette(theme: str) -> dict[str, Any]:
    if theme == "light":
        return {
            "bg": "#faf8f3",
            "surface": "#f3eee2",
            "border": "#9e7416",
            "border_op": "0.48",
            "card_border": "#d9cfb8",
            "title": "#8c6511",
            "accent": "#9e7416",
            "accent_hi": "#c99b2a",
            "text": "#17171a",
            "text_sec": "#3f3f46",
            "muted": "#52525b",
            "faint": "#71717a",
            "divider": "#d6cbb2",
            "track": "#e7e1d3",
            "up": "#15803d",
            "down": "#b45309",
            "bars": ["#e7e1d3", "#edd99b", "#dfb851", "#b8891f", "#78560d"],
            "mix_private": "#8c6511",
            "mix_public": "#c99b2a",
            "mix_repos": "#0284c7",
            "mix_prs": "#16a34a",
            "mix_issues": "#7c3aed",
            "node_release_top": "#8c6511",
            "node_release": "#b8891f",
            "node_pr": "#0284c7",
            "node_push": "#9e7416",
            "badge_bg": "#eee7d5",
        }
    return {
        "bg": "#0c0c0e",
        "surface": "#121216",
        "border": "#d4af37",
        "border_op": "0.42",
        "card_border": "#26231a",
        "title": "#fde68a",
        "accent": "#d4af37",
        "accent_hi": "#fde68a",
        "text": "#f5f5f0",
        "text_sec": "#d4d4d8",
        "muted": "#a3a3a3",
        "faint": "#737373",
        "divider": "#2a261b",
        "track": "#1a1a20",
        "up": "#4ade80",
        "down": "#fbbf24",
        "bars": ["#1b1b21", "#574618", "#8c6f1d", "#c49c2c", "#fde68a"],
        "mix_private": "#d4af37",
        "mix_public": "#fde68a",
        "mix_repos": "#38bdf8",
        "mix_prs": "#4ade80",
        "mix_issues": "#a78bfa",
        "node_release_top": "#fde68a",
        "node_release": "#d4af37",
        "node_pr": "#38bdf8",
        "node_push": "#a07c1f",
        "badge_bg": "#181611",
    }


def fmt_short_date(iso: str) -> str:
    dt = datetime.strptime(iso, "%Y-%m-%d")
    return dt.strftime("%b %d")


def render_daily_progress_svg(m: dict[str, Any], theme: str = "dark") -> str:
    p = palette(theme)
    w, h = 880, 456
    today_cnt = m["today"]["count"]
    yest_cnt = m["yesterday"]["count"]
    delta_7 = m["week_delta_pct"]
    delta_sign = "+" if delta_7 >= 0 else ""
    delta_color = p["up"] if delta_7 > 0 else (p["muted"] if delta_7 == 0 else p["down"])

    # 4 KPI Cards
    kpis = [
        (
            "TODAY · " + fmt_short_date(m["today"]["date"]).upper(),
            f"+{today_cnt}" if today_cnt > 0 else "0",
            f"vs {yest_cnt} yesterday",
            p["up"] if today_cnt > 0 else p["muted"],
            today_cnt > 0,
        ),
        (
            "LAST 7 DAYS",
            f"{m['sum_7']:,}",
            f"{delta_sign}{delta_7:.1f}% vs prior 7d ({m['sum_prev_7']})",
            delta_color,
            False,
        ),
        (
            "CURRENT STREAK",
            f"{m['current_streak']} {'day' if m['current_streak'] == 1 else 'days'}",
            f"Best {m['longest_streak']}d · {m['active_12m']} active/12mo",
            p["title"] if m["current_streak"] > 0 else p["muted"],
            False,
        ),
        (
            "LAST 30 DAYS",
            f"{m['sum_30']:,}",
            f"avg {m['avg_30']:.1f}/day · {m['active_30']}/30 active",
            p["muted"],
            False,
        ),
    ]

    kpi_svg = []
    card_w, card_h, gap = 190, 74, 13.33
    for i, (lbl, val, sub, sub_col, show_dot) in enumerate(kpis):
        kx = 40 + i * (card_w + gap)
        ky = 74
        dot = ""
        if show_dot:
            dot = (
                f'<circle cx="{kx + card_w - 16:.1f}" cy="{ky + 17}" r="3.5" fill="{p["up"]}">'
                f'<animate attributeName="opacity" values="1;0.35;1" dur="2.4s" repeatCount="indefinite"/>'
                f"</circle>"
            )
        kpi_svg.append(
            f'<rect x="{kx:.1f}" y="{ky}" width="{card_w}" height="{card_h}" rx="8" '
            f'fill="{p["surface"]}" stroke="{p["card_border"]}" stroke-width="0.9"/>'
            f'{dot}'
            f'<text x="{kx + 14:.1f}" y="{ky + 20}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="9.2" letter-spacing="1.4" fill="{p["muted"]}">{html.escape(lbl)}</text>'
            f'<text x="{kx + 14:.1f}" y="{ky + 47}" font-family="Georgia, \'Times New Roman\', serif" '
            f'font-size="24" font-weight="600" fill="{p["text"]}">{html.escape(val)}</text>'
            f'<text x="{kx + 14:.1f}" y="{ky + 63}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="9.2" fill="{sub_col}">{html.escape(sub)}</text>'
        )

    # 30-day velocity bar chart
    last_30 = m["last_30"]
    max_30 = max(1, max(d["count"] for d in last_30))
    chart_x, chart_y_top, chart_y_base, chart_w = 40, 206, 286, 800
    chart_h = chart_y_base - chart_y_top
    n_bars = len(last_30)
    step = chart_w / max(1, n_bars)
    bar_w = min(19.0, step * 0.68)

    avg_y = chart_y_base - (m["avg_30"] / max_30) * chart_h
    avg_line = (
        f'<line x1="{chart_x}" y1="{avg_y:.1f}" x2="{chart_x + chart_w}" y2="{avg_y:.1f}" '
        f'stroke="{p["accent"]}" stroke-opacity="0.34" stroke-width="0.9" stroke-dasharray="4 4"/>'
    )

    peak_idx = max(range(n_bars), key=lambda idx: last_30[idx]["count"])
    bars_svg = []
    for idx, d in enumerate(last_30):
        cnt = d["count"]
        lvl = d["level"]
        bx = chart_x + idx * step + (step - bar_w) / 2
        if cnt == 0:
            bh = 4.0
            by = chart_y_base - bh
            col = p["bars"][0]
            bars_svg.append(
                f'<rect x="{bx:.2f}" y="{by:.2f}" width="{bar_w:.2f}" height="{bh:.2f}" rx="2" fill="{col}"/>'
            )
        else:
            bh = max(7.0, (cnt / max_30) * chart_h)
            by = chart_y_base - bh
            col = p["bars"][min(max(lvl, 1), 4)]
            bars_svg.append(
                f'<rect x="{bx:.2f}" y="{by:.2f}" width="{bar_w:.2f}" height="{bh:.2f}" rx="3" fill="{col}"/>'
            )
            if idx == peak_idx:
                bars_svg.append(
                    f'<text x="{bx + bar_w / 2:.2f}" y="{by - 6:.2f}" text-anchor="middle" '
                    f'font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9" font-weight="600" '
                    f'fill="{p["title"]}">{cnt}</text>'
                )
        if idx == n_bars - 1:
            # Today marker dot above final bar
            marker_y = (chart_y_base - max(7.0, (cnt / max_30) * chart_h) - 8) if cnt > 0 else (chart_y_base - 11)
            if idx != peak_idx:
                bars_svg.append(
                    f'<circle cx="{bx + bar_w / 2:.2f}" cy="{marker_y:.2f}" r="2.8" fill="{p["up"] if cnt > 0 else p["faint"]}">'
                    f'<animate attributeName="opacity" values="1;0.35;1" dur="2.2s" repeatCount="indefinite"/>'
                    f"</circle>"
                )

    tick_indices = sorted(set([0, n_bars // 3, (2 * n_bars) // 3, n_bars - 1]))
    ticks_svg = []
    for idx in tick_indices:
        tx = chart_x + idx * step + step / 2
        anchor = "start" if idx == 0 else ("end" if idx == n_bars - 1 else "middle")
        tx_adj = chart_x if idx == 0 else (chart_x + chart_w if idx == n_bars - 1 else tx)
        lbl = "TODAY" if idx == n_bars - 1 else fmt_short_date(last_30[idx]["date"]).upper()
        ticks_svg.append(
            f'<text x="{tx_adj:.1f}" y="{chart_y_base + 16}" text-anchor="{anchor}" '
            f'font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="8.8" '
            f'letter-spacing="0.8" fill="{p["title"] if idx == n_bars - 1 else p["faint"]}">{lbl}</text>'
        )

    # Bottom left: 12-month contribution mix
    mix = m["mix"]
    mix_items = [
        ("Private commits", mix["private_commits"], p["mix_private"]),
        ("Public commits", mix["public_commits"], p["mix_public"]),
        ("New repos", mix["new_repos"], p["mix_repos"]),
        ("Pull requests", mix["prs"], p["mix_prs"]),
    ]
    if mix["issues"] > 0:
        mix_items.append(("Issues", mix["issues"], p["mix_issues"]))

    mix_total = sum(v for _, v, _ in mix_items)
    if mix_total > 0:
        bar_x, bar_y, bar_w_mix, bar_h_mix = 40, 350, 388, 10
        cur_x = float(bar_x)
        seg_svg = []
        nonzero = [(lbl, val, col) for lbl, val, col in mix_items if val > 0]
        for idx, (_, val, col) in enumerate(nonzero):
            sw = (bar_w_mix * val / mix_total) if idx < len(nonzero) - 1 else (bar_x + bar_w_mix - cur_x)
            seg_svg.append(
                f'<rect x="{cur_x:.2f}" y="{bar_y}" width="{max(0.0, sw):.2f}" height="{bar_h_mix}" fill="{col}"/>'
            )
            cur_x += sw
        mix_legend = []
        for idx, (lbl, val, col) in enumerate(mix_items[:4]):
            lx = 40 + (idx % 2) * 198
            ly = 381 + (idx // 2) * 26
            pct = (val / mix_total) * 100.0
            pct_str = f"{pct:.1f}%" if 0 < pct < 1 else f"{pct:.0f}%"
            mix_legend.append(
                f'<circle cx="{lx + 4}" cy="{ly - 3.5}" r="3.8" fill="{col}"/>'
                f'<text x="{lx + 14}" y="{ly}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
                f'font-size="9.6" fill="{p["text_sec"]}">{html.escape(lbl)}</text>'
                f'<text x="{lx + 184}" y="{ly}" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
                f'font-size="9.6" fill="{p["muted"]}">{val} ({pct_str})</text>'
            )
        mix_block = (
            f'<text x="40" y="338" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="9.5" letter-spacing="1.6" fill="{p["muted"]}">12-MONTH CONTRIBUTION MIX</text>'
            f'<text x="428" y="338" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="9.5" fill="{p["title"]}">{mix_total:,} TOTAL</text>'
            f'<rect x="{bar_x}" y="{bar_y}" width="{bar_w_mix}" height="{bar_h_mix}" rx="5" fill="{p["track"]}"/>'
            f'<g clip-path="url(#dp-mix-clip-{theme})">{"".join(seg_svg)}</g>'
            f'{"".join(mix_legend)}'
        )
    else:
        # Unauthenticated fallback: display 12m active days bar
        act_pct = (m["active_12m"] / max(1, m["total_days_12m"])) * 100.0
        mix_block = (
            f'<text x="40" y="338" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="9.5" letter-spacing="1.6" fill="{p["muted"]}">12-MONTH OUTPUT</text>'
            f'<text x="40" y="372" font-family="Georgia, \'Times New Roman\', serif" font-size="24" font-weight="600" '
            f'fill="{p["text"]}">{m["total_year"]:,} contributions</text>'
            f'<text x="40" y="394" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="9.6" fill="{p["muted"]}">{m["active_12m"]} / {m["total_days_12m"]} active days ({act_pct:.1f}%)</text>'
        )

    # Bottom right: Year & Cadence progress bars
    cons_pct = (m["active_30"] / max(1, len(last_30))) * 100.0
    streak_ratio = min(1.0, m["current_streak"] / max(1, m["longest_streak"]))
    streak_status = "ON TRACK" if today_cnt > 0 else "LOG PENDING"
    streak_col = p["up"] if today_cnt > 0 else p["down"]

    def prog_row(y: int, label: str, right: str, pct: float, fill_col: str, right_col: str) -> str:
        bw = 378.0
        fw = max(2.5 if pct > 0 else 0.0, bw * min(1.0, max(0.0, pct / 100.0)))
        return (
            f'<text x="462" y="{y}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="9.0" letter-spacing="1.2" fill="{p["muted"]}">{html.escape(label)}</text>'
            f'<text x="840" y="{y}" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="9.0" fill="{right_col}">{html.escape(right)}</text>'
            f'<rect x="462" y="{y + 6}" width="{bw:.0f}" height="6.5" rx="3.2" fill="{p["track"]}"/>'
            f'<rect x="462" y="{y + 6}" width="{fw:.2f}" height="6.5" rx="3.2" fill="{fill_col}"/>'
        )

    right_block = "".join(
        [
            prog_row(
                338,
                f"{m['year']} YEAR PROGRESS",
                f"Day {m['day_of_year']}/{m['days_in_year']} · {m['year_pct']:.1f}%",
                m["year_pct"],
                p["accent"],
                p["title"],
            ),
            prog_row(
                372,
                "30-DAY CONSISTENCY",
                f"{m['active_30']}/30 active · {cons_pct:.0f}%",
                cons_pct,
                p["accent_hi"],
                p["text_sec"],
            ),
            prog_row(
                406,
                "DAILY CADENCE (1+/DAY)",
                f"{streak_status} · {m['current_streak']}/{m['longest_streak']}d best",
                streak_ratio * 100.0,
                streak_col,
                streak_col,
            ),
        ]
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="Daily Progress Pulse for {html.escape(m['login'])}">
  <defs>
    <radialGradient id="dp-glow-{theme}" cx="0.82" cy="0.14" r="0.52">
      <stop offset="0" stop-color="{p['accent']}" stop-opacity="{'0.11' if theme == 'dark' else '0.07'}"/>
      <stop offset="1" stop-color="{p['bg']}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="dp-rule-{theme}" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="{p['accent']}" stop-opacity="0.9"/>
      <stop offset="1" stop-color="{p['accent_hi']}" stop-opacity="0.18"/>
    </linearGradient>
    <clipPath id="dp-mix-clip-{theme}">
      <rect x="40" y="350" width="388" height="10" rx="5"/>
    </clipPath>
  </defs>

  <rect width="{w}" height="{h}" rx="12" fill="{p['bg']}"/>
  <rect width="{w}" height="{h}" rx="12" fill="url(#dp-glow-{theme})"/>
  <rect x="8" y="8" width="{w - 16}" height="{h - 16}" rx="8" fill="none" stroke="{p['border']}" stroke-width="0.9" stroke-opacity="{p['border_op']}"/>
  <g stroke="{p['title']}" stroke-width="1.4" fill="none" opacity="0.85">
    <path d="M 8 24 L 8 8 L 24 8"/>
    <path d="M {w - 24} 8 L {w - 8} 8 L {w - 8} 24"/>
    <path d="M {w - 8} {h - 24} L {w - 8} {h - 8} L {w - 24} {h - 8}"/>
    <path d="M 24 {h - 8} L 8 {h - 8} L 8 {h - 24}"/>
  </g>

  <text x="40" y="45" font-family="Georgia, 'Times New Roman', serif" font-size="19" font-style="italic" fill="{p['title']}">Daily Progress Pulse</text>
  <text x="840" y="45" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.5" letter-spacing="2.0" fill="{p['muted']}">@{html.escape(m['login'].upper())} · {html.escape(m['now_ist_date'])} · IST</text>
  <line x1="40" y1="59" x2="840" y2="59" stroke="url(#dp-rule-{theme})" stroke-width="0.9"/>

  {''.join(kpi_svg)}

  <text x="40" y="182" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.5" letter-spacing="1.8" fill="{p['muted']}">30-DAY DAILY VELOCITY</text>
  <text x="840" y="182" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.2" letter-spacing="1.2" fill="{p['faint']}">PEAK {m['peak_30_day']['count']} ({html.escape(fmt_short_date(m['peak_30_day']['date']).upper())}) · AVG {m['avg_30']:.1f}/DAY</text>
  <line x1="40" y1="{chart_y_base}" x2="840" y2="{chart_y_base}" stroke="{p['divider']}" stroke-width="0.9"/>
  {avg_line}
  {''.join(bars_svg)}
  {''.join(ticks_svg)}

  <line x1="40" y1="316" x2="840" y2="316" stroke="{p['divider']}" stroke-width="0.8"/>
  {mix_block}
  <line x1="444" y1="328" x2="444" y2="418" stroke="{p['divider']}" stroke-width="0.8"/>
  {right_block}

  <text x="440" y="438" text-anchor="middle" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="8.6" letter-spacing="1.3" fill="{p['faint']}">AUTO-UPDATED TWICE DAILY · GITHUB ACTIONS · ZERO-PAT GRAPHQL TELEMETRY</text>
</svg>
"""


def render_activity_svg(m: dict[str, Any], theme: str = "dark") -> str:
    p = palette(theme)
    w, h = 880, 316
    timeline = m["timeline"]

    rows_svg = []
    start_y = 94
    row_step = 34
    rail_end = start_y + max(0, len(timeline) - 1) * row_step - 4

    for idx, ev in enumerate(timeline):
        ry = start_y + idx * row_step
        is_top = idx == 0
        if ev["kind"] == "RELEASE":
            node_col = p["node_release_top"] if is_top else p["node_release"]
        elif ev["kind"] == "PR":
            node_col = p["node_pr"]
        else:
            node_col = p["accent"] if is_top else p["node_push"]

        date_col = p["accent"] if idx < 2 else p["muted"]
        txt_col = p["text"] if idx < 2 else p["text_sec"]
        if ev["kind"] == "RELEASE":
            msg = (
                f'{html.escape(ev["prefix"])}'
                f'<tspan fill="{p["title"]}" font-weight="600">{html.escape(ev["highlight"])}</tspan>'
                f'{html.escape(ev["middle"])}'
                f'<tspan fill="{p["title"]}">{html.escape(ev["repo"])}</tspan>'
            )
        else:
            msg = (
                f'{html.escape(ev["prefix"])}'
                f'<tspan fill="{p["title"]}">{html.escape(ev["highlight"])}</tspan>'
            )

        badge = html.escape(ev["badge"][:12])
        badge_w = max(58, len(badge) * 6.5 + 16)
        badge_x = 840 - badge_w
        rows_svg.append(
            f'<text x="148" y="{ry}" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="10.2" fill="{date_col}">{html.escape(ev["date"])}</text>'
            f'<circle cx="168" cy="{ry - 3.5}" r="{4.2 if is_top else 3.5}" fill="{node_col}"/>'
            f'<text x="190" y="{ry}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="11" fill="{txt_col}">{msg}</text>'
            f'<rect x="{badge_x:.1f}" y="{ry - 13}" width="{badge_w:.1f}" height="18" rx="4" '
            f'fill="{p["badge_bg"]}" stroke="{p["card_border"]}" stroke-width="0.7"/>'
            f'<text x="{badge_x + badge_w / 2:.1f}" y="{ry - 1}" text-anchor="middle" '
            f'font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="8.2" letter-spacing="0.9" '
            f'fill="{p["muted"]}">{badge}</text>'
        )

    if not rows_svg:
        rows_svg.append(
            f'<text x="440" y="170" text-anchor="middle" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="11" fill="{p["muted"]}">No recent public repository events yet.</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="Activity Pulse — Live Shipping Log for {html.escape(m['login'])}">
  <defs>
    <linearGradient id="pulse-line-{theme}" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="{p['accent']}" stop-opacity="0.9"/>
      <stop offset="1" stop-color="{p['accent_hi']}" stop-opacity="0.18"/>
    </linearGradient>
  </defs>

  <rect width="{w}" height="{h}" rx="12" fill="{p['bg']}"/>
  <rect x="8" y="8" width="{w - 16}" height="{h - 16}" rx="8" fill="none" stroke="{p['border']}" stroke-width="0.9" stroke-opacity="{p['border_op']}"/>
  <g stroke="{p['title']}" stroke-width="1.4" fill="none" opacity="0.85">
    <path d="M 8 24 L 8 8 L 24 8"/>
    <path d="M {w - 24} 8 L {w - 8} 8 L {w - 8} 24"/>
    <path d="M {w - 8} {h - 24} L {w - 8} {h - 8} L {w - 24} {h - 8}"/>
    <path d="M 24 {h - 8} L 8 {h - 8} L 8 {h - 24}"/>
  </g>

  <text x="40" y="44" font-family="Georgia, 'Times New Roman', serif" font-size="17.5" font-style="italic" fill="{p['title']}">Activity Pulse · Live Shipping Log</text>
  <text x="840" y="44" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.5" letter-spacing="1.8" fill="{p['muted']}">@{html.escape(m['login'].upper())} · IST (ASIA/KOLKATA)</text>
  <line x1="40" y1="58" x2="840" y2="58" stroke="url(#pulse-line-{theme})" stroke-width="0.9"/>

  <line x1="168" y1="86" x2="168" y2="{rail_end}" stroke="{p['divider']}" stroke-width="1.2"/>
  {''.join(rows_svg)}

  <text x="440" y="294" text-anchor="middle" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="8.8" letter-spacing="1.2" fill="{p['faint']}">Live public feed · Refreshed {html.escape(m['now_ist_stamp'])} via GitHub Actions (zero-PAT)</text>
</svg>
"""


def unicode_bar(val: int, peak: int, width: int = 12) -> str:
    if val <= 0 or peak <= 0:
        return "░" * width
    filled = max(1, round((val / peak) * width))
    return "█" * filled + "░" * (width - filled)


def render_readme_block(m: dict[str, Any]) -> str:
    year_bar = unicode_bar(m["day_of_year"], m["days_in_year"], width=16)
    last_7 = list(reversed(m["last_7"]))
    peak_7 = max(1, max(d["count"] for d in last_7))
    delta_sign = "+" if m["week_delta_pct"] >= 0 else ""

    rows = []
    for idx, d in enumerate(last_7):
        dt = datetime.strptime(d["date"], "%Y-%m-%d")
        date_lbl = f"**{d['date']}**" if idx == 0 else d["date"]
        day_lbl = "Today" if idx == 0 else dt.strftime("%a")
        bar = f"`{unicode_bar(d['count'], peak_7, width=14)}`"
        if d["count"] >= 15:
            status = "Heavy Sprint"
        elif d["count"] >= 5:
            status = "Shipped"
        elif d["count"] > 0:
            status = "Active"
        else:
            status = "Rest / Deep Study"
        rows.append(f"| {date_lbl} | {day_lbl} | {bar} | `{d['count']}` | {status} |")

    lines = [
        README_START,
        f"<div align=\"center\"><sub><strong>{m['year']} YEAR PROGRESS:</strong> <code>{year_bar}</code> <strong>{m['year_pct']:.1f}%</strong> (Day {m['day_of_year']}/{m['days_in_year']}) &nbsp;·&nbsp; <strong>7D:</strong> <code>{m['sum_7']}</code> ({delta_sign}{m['week_delta_pct']:.1f}%) &nbsp;·&nbsp; <strong>30D:</strong> <code>{m['sum_30']}</code> &nbsp;·&nbsp; <strong>STREAK:</strong> <code>{m['current_streak']}d</code> (best <code>{m['longest_streak']}d</code>)</sub></div>",
        "",
        "| Date | Day | Activity Pulse | Commits | Status |",
        "| :--- | :--- | :--- | :---: | :--- |",
        *rows,
        "",
        f"<sub>*Auto-updated twice daily from live GitHub contributions · Last sync: `{m['now_ist_stamp']}`*</sub>",
        README_END,
    ]
    return "\n".join(lines)


def update_readme(readme_path: Path, block: str) -> bool:
    if not readme_path.exists():
        return False
    original = readme_path.read_text(encoding="utf-8")
    pattern = re.compile(
        re.escape(README_START) + r".*?" + re.escape(README_END),
        re.DOTALL,
    )
    if not pattern.search(original):
        return False
    updated = pattern.sub(block, original, count=1)
    if updated == original:
        return False
    readme_path.write_text(updated, encoding="utf-8")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate daily progress SVGs and README ledger.")
    parser.add_argument("--data-file", type=Path, help="Optional GraphQL JSON snapshot for local testing.")
    parser.add_argument("--main-dir", type=Path, default=Path("."), help="Profile repository root.")
    parser.add_argument("--skip-activity-svg", action="store_true", help="Skip metrics.activity*.svg generation.")
    parser.add_argument("--now", type=str, help="Override UTC timestamp (ISO 8601) for reproducible runs.")
    args = parser.parse_args()

    now_utc = (
        datetime.fromisoformat(args.now.replace("Z", "+00:00"))
        if args.now
        else datetime.now(timezone.utc)
    )

    if args.data_file:
        raw = json.loads(args.data_file.read_text(encoding="utf-8"))
    else:
        raw = fetch_live_data()

    metrics = compute_metrics(raw, now_utc)
    main_dir = args.main_dir.resolve()
    assets_dir = main_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    (assets_dir / "daily-progress.svg").write_text(
        render_daily_progress_svg(metrics, "dark"), encoding="utf-8"
    )
    (assets_dir / "daily-progress-light.svg").write_text(
        render_daily_progress_svg(metrics, "light"), encoding="utf-8"
    )

    skip_act = args.skip_activity_svg or os.environ.get("SKIP_ACTIVITY_SVG", "").lower() == "true"
    if not skip_act and metrics["timeline"]:
        (main_dir / "metrics.activity.svg").write_text(
            render_activity_svg(metrics, "dark"), encoding="utf-8"
        )
        (main_dir / "metrics.activity-light.svg").write_text(
            render_activity_svg(metrics, "light"), encoding="utf-8"
        )
        act_status = "updated"
    elif skip_act:
        act_status = "skipped"
    else:
        act_status = "kept-existing"

    readme_changed = update_readme(main_dir / "README.md", render_readme_block(metrics))
    print(
        f"Updated daily progress for @{metrics['login']}: "
        f"today={metrics['today']['count']}, 7d={metrics['sum_7']} ({metrics['week_delta_pct']:+.1f}%), "
        f"30d={metrics['sum_30']}, streak={metrics['current_streak']}/{metrics['longest_streak']}d, "
        f"activity_svg={act_status}, readme={'updated' if readme_changed else 'unchanged'}"
    )


if __name__ == "__main__":
    main()
