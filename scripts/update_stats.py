"""Render assets/stats.svg (and a stacked stats-narrow.svg): total contributions, longest streak and top languages.

Reads GitHub's public contribution calendar and REST API. No token needed; GITHUB_TOKEN,
if set (as in Actions), only raises the API rate limit.
"""
import json
import os
import re
import urllib.parse
import urllib.request
from datetime import date
from html import escape
from pathlib import Path

USER = "yutonghe96"
OUT = Path(__file__).resolve().parent.parent / "assets" / "stats.svg"
OUT_NARROW = OUT.with_name("stats-narrow.svg")  # stacked layout for small screens
TOP_N = 5
EXCLUDE = set()  # language names to leave out, e.g. {"Jupyter Notebook"}



def get(url: str) -> bytes:
    headers = {"User-Agent": "profile-stats"}
    # In Actions, authenticate API calls: shared runner IPs exhaust the anonymous 60/hour limit
    if os.environ.get("GITHUB_TOKEN") and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req) as r:
        return r.read()


def contribution_days() -> list[tuple[date, int]]:
    created = json.loads(get(f"https://api.github.com/users/{USER}"))["created_at"]
    days = {}
    for year in range(int(created[:4]), date.today().year + 1):
        html = get(f"https://github.com/users/{USER}/contributions?from={year}-01-01&to={year}-12-31").decode()
        ids = dict(re.findall(r'data-date="([\d-]+)"[^>]*?id="([^"]+)"', html))
        tips = dict(re.findall(r'<tool-tip[^>]*?for="([^"]+)"[^>]*>([^<]*)</tool-tip>', html))
        for d, i in ids.items():
            m = re.match(r"(\d[\d,]*) contribution", tips.get(i, ""))
            day = date.fromisoformat(d)
            if day <= date.today():
                days[day] = int(m.group(1).replace(",", "")) if m else 0
    return sorted(days.items())


NOTEBOOK_LANGS = {"python": "Python", "r": "R", "julia": "Julia", "scala": "Scala"}


def notebook_code_sizes(repo: dict) -> dict[str, int]:
    """Bytes of code cells in the repo's notebooks, by kernel language (outputs and markdown skipped)."""
    full, branch = repo["full_name"], repo["default_branch"]
    tree = json.loads(get(f"https://api.github.com/repos/{full}/git/trees/{branch}?recursive=1"))
    sizes = {}
    for item in tree.get("tree", []):
        if item["type"] != "blob" or not item["path"].endswith(".ipynb"):
            continue
        raw = get(f"https://raw.githubusercontent.com/{full}/{branch}/{urllib.parse.quote(item['path'])}")
        try:
            nb = json.loads(raw)
        except ValueError:
            continue
        meta = nb.get("metadata", {})
        lang = (meta.get("kernelspec", {}).get("language") or meta.get("language_info", {}).get("name") or "python")
        lang = NOTEBOOK_LANGS.get(lang.lower(), lang.title())
        code = sum(
            len("".join(c["source"]) if isinstance(c["source"], list) else c["source"])
            for c in nb.get("cells", [])
            if c.get("cell_type") == "code"
        )
        sizes[lang] = sizes.get(lang, 0) + code
    return sizes


def top_languages():
    repos = json.loads(get(f"https://api.github.com/users/{USER}/repos?per_page=100&type=owner"))
    sizes = {}
    for r in repos:
        if r["fork"]:
            continue
        langs = json.loads(get(r["languages_url"]))
        if langs.pop("Jupyter Notebook", None):
            langs_nb = notebook_code_sizes(r)
            for name, size in langs_nb.items():
                langs[name] = langs.get(name, 0) + size
        for name, size in langs.items():
            if name not in EXCLUDE:
                sizes[name] = sizes.get(name, 0) + size
    colors = json.loads(get("https://raw.githubusercontent.com/ozh/github-colors/master/colors.json"))
    total = sum(sizes.values()) or 1
    top = sorted(sizes.items(), key=lambda kv: -kv[1])[:TOP_N]
    return [(n, sz / total, (colors.get(n) or {}).get("color") or "#8b949e") for n, sz in top]


def longest_streak(days):
    best = (0, None, None)
    run, run_start = 0, None
    for d, n in days:
        if n:
            run_start = d if run == 0 else run_start
            run += 1
            if run > best[0]:
                best = (run, run_start, d)
        else:
            run = 0
    return best



def fmt(d: date) -> str:
    return d.strftime("%b %-d, %Y")


def render(total, first_day, streak, langs, narrow=False) -> str:
    """One panel with three sections: side by side, or stacked in rows when narrow."""
    bg, border, fg, muted, accent = "#0d1117", "#30363d", "#c9d1d9", "#8b949e", "#58a6ff"
    if narrow:
        W, rows = 360, (120, 120, 180)
        tops = [sum(rows[:i]) for i in range(3)]
        boxes = [(0, t, W, h) for t, h in zip(tops, rows)]
        H = sum(rows)
        dividers = [(30, t, W - 30, t) for t in tops[1:]]
    else:
        W, H = 840, 180
        col = W / 3
        boxes = [(i * col, 0, col, H) for i in range(3)]
        dividers = [(col * i, 35, col * i, H - 35) for i in (1, 2)]

    def stat(box, value, label, sub):
        x, y, w, h = box
        cx, cy = x + w / 2, y + h / 2
        return (
            f'<text x="{cx}" y="{cy - 12}" class="big">{escape(value)}</text>'
            f'<text x="{cx}" y="{cy + 20}" class="label">{escape(label)}</text>'
            f'<text x="{cx}" y="{cy + 44}" class="sub">{escape(sub)}</text>'
        )

    n, s, e = streak
    streak_sub = f"{fmt(s)} – {fmt(e)}" if n else "—"
    parts = [
        stat(boxes[0], f"{total:,}", "Total Contributions", f"{fmt(first_day)} – Present"),
        stat(boxes[1], f"{n:,}", "Longest Streak", streak_sub),
    ]
    parts += [f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{border}"/>' for x1, y1, x2, y2 in dividers]

    # Top languages: stacked bar plus legend
    bx, by, bw, _ = boxes[2]
    x0, bar_w = bx + 25, bw - 50
    parts.append(f'<text x="{x0}" y="{by + 38}" class="label left">Top Languages</text>')
    parts.append(f'<clipPath id="bar"><rect x="{x0}" y="{by + 50}" width="{bar_w}" height="8" rx="4"/></clipPath>')
    x, segs = x0, []
    share_total = sum(p for _, p, _ in langs) or 1
    for name, p, color in langs:
        w = bar_w * p / share_total
        segs.append(f'<rect x="{x:.1f}" y="{by + 50}" width="{w:.1f}" height="8" fill="{color}"/>')
        x += w
    parts.append(f'<g clip-path="url(#bar)">{"".join(segs)}</g>')
    for i, (name, p, color) in enumerate(langs):
        y = by + 80 + i * 18
        parts.append(
            f'<circle cx="{x0 + 5}" cy="{y - 4}" r="5" fill="{color}"/>'
            f'<text x="{x0 + 16}" y="{y}" class="lang">{escape(name)}</text>'
            f'<text x="{x0 + bar_w}" y="{y}" class="pct">{p * 100:.1f}%</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
<style>
  text {{ font-family: 'Segoe UI', Ubuntu, 'Helvetica Neue', sans-serif; }}
  .big {{ font-size: 30px; font-weight: 700; fill: {accent}; text-anchor: middle; }}
  .label {{ font-size: 14px; font-weight: 600; fill: {fg}; text-anchor: middle; }}
  .left {{ text-anchor: start; }}
  .sub {{ font-size: 12px; fill: {muted}; text-anchor: middle; }}
  .lang {{ font-size: 12px; fill: {fg}; }}
  .pct {{ font-size: 12px; fill: {muted}; text-anchor: end; }}
</style>
<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="6" fill="{bg}" stroke="{border}"/>
{''.join(parts)}
</svg>
"""


if __name__ == "__main__":
    days = contribution_days()
    total = sum(n for _, n in days)
    first = next((d for d, n in days if n), days[0][0])
    OUT.parent.mkdir(exist_ok=True)
    streak, langs = longest_streak(days), top_languages()
    OUT.write_text(render(total, first, streak, langs))
    OUT_NARROW.write_text(render(total, first, streak, langs, narrow=True))
    print(f"wrote {OUT} and {OUT_NARROW}")
