#!/usr/bin/env python3
"""Render public GitHub activity into local, self-contained SVG illustrations."""
import datetime as dt
import html
import json
import math
import os
from pathlib import Path
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

BG, PANEL, LINE = "#111321", "#1a1e30", "#2b3147"
INK, MUTED, CYAN, PINK, PURPLE = "#f3f5ff", "#a8b3ca", "#67e8f9", "#f472b6", "#a78bfa"
LEVELS = (
    ("#263449", "#1b2535", "#202d40"),
    ("#275f76", "#164759", "#1c5067"),
    ("#2a9db0", "#1f6e83", "#247f93"),
    ("#8270d9", "#524294", "#6554ad"),
    ("#ed67ae", "#9d3977", "#bf498d"),
)
NS = "{http://www.w3.org/2000/svg}"

def request(url, token, body=None):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "profile-insights", "Authorization": f"Bearer {token}"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    req = urllib.request.Request(url, headers=headers, data=data)
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub API returned HTTP {exc.code}") from None

def calendar(token, username):
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks { contributionDays { date weekday contributionCount } }
          }
        }
      }
    }
    """
    result = request("https://api.github.com/graphql", token, {"query": query, "variables": {"login": username}})
    if result.get("errors") or not result.get("data", {}).get("user"):
        raise RuntimeError("GitHub contribution calendar unavailable")
    cal = result["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    entries = [(dt.date.fromisoformat(day["date"]), int(day["contributionCount"]))
               for week in cal["weeks"] for day in week["contributionDays"]]
    entries = sorted(dict(entries).items())
    if not entries or len(entries) > 380 or any(count < 0 for _, count in entries):
        raise RuntimeError("Invalid contribution calendar")
    if sum(count for _, count in entries) != int(cal["totalContributions"]):
        raise RuntimeError("Contribution calendar total did not match daily data")
    return entries

def esc(value):
    return html.escape(str(value), quote=True)

def txt(x, y, value, size=14, fill=INK, weight=400, anchor="start"):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{esc(value)}</text>')

def rect(x, y, w, h, fill, stroke="none", rx=8):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}"/>'

def poly(points, fill):
    return '<polygon points="' + " ".join(f"{x:.1f},{y:.1f}" for x, y in points) + f'" fill="{fill}"/>'

def svg(width, height, title, desc, parts):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title description">'
            f'<title id="title">{esc(title)}</title><desc id="description">{esc(desc)}</desc>'
            f'<g font-family="system-ui,-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif">'
            + rect(0.5, 0.5, width - 1, height - 1, BG, LINE, 14)
            + "".join(parts) + "</g></svg>\n")

def skyline(days):
    start, end = days[0][0], days[-1][0]
    sunday = start - dt.timedelta(days=(start.weekday() + 1) % 7)
    values = dict(days)
    max_count = max(values.values()) or 1
    weeks = (end - sunday).days // 7 + 1
    parts = [
        txt(28, 35, "Contribution skyline", 23, INK, 700),
        txt(28, 57, f"{start:%b %d, %Y}  –  {end:%b %d, %Y}  ·  GitHub contribution calendar", 12, MUTED),
        txt(972, 35, f"{sum(values.values()):,} contributions", 20, CYAN, 700, "end"),
    ]
    # Small isometric prisms: draw back to front, placing taller days above their cells.
    def project(w, d, z=0):
        return 105 + w * 15.9 - d * 9.6, 149 + w * 2.05 + d * 10.0 - z
    cells = []
    for date, count in days:
        n = (date - sunday).days
        w, d = divmod(n, 7)
        cells.append((w, d, date, count))
    for w, d, date, count in sorted(cells, key=lambda v: (v[0] * 2.05 + v[1] * 10, v[0])):
        level = 0 if count == 0 else min(4, 1 + int(3 * math.log1p(count) / math.log1p(max_count)))
        height = 2 if count == 0 else 7 + 48 * math.log1p(count) / math.log1p(max_count)
        x, y = project(w, d)
        top, left, right = LEVELS[level]
        a = (x, y-height); b = (x+14, y+1.8-height)
        c = (x+5.7, y+10.2-height); e = (x-8.3, y+8.4-height)
        parts.append(f"<g><title>{date.isoformat()}: {count} contributions</title>"
                     + poly([e,c,(c[0],c[1]+height),(e[0],e[1]+height)], left)
                     + poly([b,c,(c[0],c[1]+height),(b[0],b[1]+height)], right)
                     + poly([a,b,c,e], top) + "</g>")
    shown = set()
    for w, d, date, count in cells:
        key = (date.year, date.month)
        if key in shown: continue
        shown.add(key)
        if w < weeks - 1:
            x, y = project(w, 6)
            parts.append(txt(x-1, y+27, date.strftime("%b"), 10, MUTED, 500, "middle"))
    parts.append(txt(28, 355, "Less", 11, MUTED))
    for i, (c, _, _) in enumerate(LEVELS):
        parts.append(rect(65+i*16, 345, 12, 12, c, rx=2))
    parts.append(txt(150, 355, "More", 11, MUTED))
    parts.append(txt(972, 355, "One column = one week  ·  Height scales with daily contributions", 11, MUTED, anchor="end"))
    return svg(1000, 376, "Contribution skyline", "Isometric visualization of GitHub contributions by day.", parts)

def metrics(days):
    total = sum(c for _, c in days)
    active = sum(c > 0 for _, c in days)
    run = longest = 0
    prev = None
    by_weekday = [0] * 7
    for date, count in days:
        by_weekday[date.weekday()] += count
        run = (run + 1 if prev and date == prev + dt.timedelta(days=1) else 1) if count else 0
        longest = max(longest, run)
        prev = date
    values = [
        ("Contributions", f"{total:,}", CYAN),
        ("Active days", f"{active}/{len(days)}", PURPLE),
        ("Most active day", f"{max(c for _, c in days):,}", PINK),
        ("Longest streak", f"{longest}d", CYAN),
    ]
    parts = [txt(26, 37, "Engineering activity", 22, INK, 700),
             txt(26, 57, "Contribution patterns across the GitHub calendar", 12, MUTED)]
    for i, (label, value, color) in enumerate(values):
        x = 26 + i*238
        parts += [rect(x, 78, 226, 78, PANEL, LINE), txt(x+16, 100, label, 12, MUTED),
                  txt(x+16, 137, value, 26, color, 700)]
    parts.append(txt(26, 190, "Contributions by weekday", 14, INK, 600))
    largest = max(by_weekday) or 1
    for i, label in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")):
        x = 26 + i*137
        parts += [txt(x, 218, label, 12, MUTED), rect(x, 229, 115, 7, LINE, rx=3),
                  rect(x, 229, 115*by_weekday[i]/largest, 7, PURPLE if i >= 5 else CYAN, rx=3),
                  txt(x, 258, str(by_weekday[i]), 15, INK, 600)]
    parts.append(txt(26, 286, "Calendar counts contributions, not hours worked; private project details are not shown.", 11, MUTED))
    return svg(1000, 306, "Engineering activity", "Contribution totals, active days, longest streak, and weekday distribution.", parts)

def activity(token, username):
    url = f"https://api.github.com/users/{urllib.parse.quote(username, safe='')}/events/public?per_page=50"
    events = request(url, token)
    if not isinstance(events, list):
        raise RuntimeError("Invalid public event response")
    selected = []
    types = {
        "PushEvent": "Pushed changes", "PullRequestEvent": "Pull request",
        "IssuesEvent": "Issue", "IssueCommentEvent": "Issue comment",
        "ReleaseEvent": "Release", "CreateEvent": "Created branch or tag",
    }
    seen = set()
    for event in events:
        if not event.get("public"):
            continue
        repo = event.get("repo", {}).get("name", "")
        typ = event.get("type")
        if typ not in types or repo.lower() == f"{username}/{username}".lower() or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
            continue
        date = dt.datetime.fromisoformat(event["created_at"].replace("Z", "+00:00")).strftime("%Y-%m-%d")
        key = (repo, typ, date)
        if key in seen:
            continue
        seen.add(key)
        selected.append((types[typ], repo, date))
        if len(selected) == 5:
            break
    return selected

def activity_card(rows):
    parts = [txt(26, 37, "Latest public activity", 22, INK, 700),
             txt(26, 57, "Recent events reported by GitHub • profile maintenance excluded", 12, MUTED)]
    if not rows:
        parts.append(txt(26, 112, "No recent public events returned by GitHub.", 15, MUTED))
    for i, (label, repo, date) in enumerate(rows):
        y = 77 + i*42
        parts += [rect(26, y, 948, 36, PANEL, LINE, 6),
                  txt(40, y+23, label, 13, CYAN, 600),
                  txt(225, y+23, repo if len(repo) <= 72 else repo[:69]+"...", 13, INK, 500),
                  txt(957, y+23, date, 12, MUTED, anchor="end")]
    return svg(1000, max(155, 94+len(rows)*42), "Latest public activity", "Recent public GitHub events and repositories.", parts)

def write_assets(days, rows, output):
    assets = {"contributions-3d.svg": skyline(days),
              "engineering-metrics.svg": metrics(days),
              "latest-public-activity.svg": activity_card(rows)}
    output.mkdir(parents=True, exist_ok=True)
    for name, content in assets.items():
        assert ET.fromstring(content).tag == NS + "svg"
        target = output / name
        temporary = target.with_suffix(".svg.tmp")
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(target)
    print(f"Rendered {len(assets)} SVG assets from {len(days)} calendar days and {len(rows)} public events.")

if __name__ == "__main__":
    user = os.environ["PROFILE_USERNAME"]
    token = os.environ["GITHUB_TOKEN"]
    if not re.fullmatch(r"[A-Za-z0-9-]+", user) or not token:
        raise RuntimeError("Missing or invalid GitHub credentials")
    write_assets(calendar(token, user), activity(token, user), Path("profile"))
