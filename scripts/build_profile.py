"""Self-hosted GitHub profile SVG generator for kailasasiddartha.

Fetches live GitHub metrics (GraphQL contribution calendar + latest push) and probes
deployed app latency/status, saving a snapshot to data/stats.json, then generates
flat tactile editorial SVGs (dark & light pairs, zero gradients) into assets/.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import os
import pathlib
import sys
import textwrap
import time
import urllib.error
import urllib.request
from xml.sax.saxutils import escape

ROOT = pathlib.Path(__file__).resolve().parent.parent
MEDIA = ROOT / "scripts" / "media"
DATA_DIR = ROOT / "data"
OUT_DIR = ROOT / "assets"
STATS_PATH = DATA_DIR / "stats.json"

LOGIN = "kailasasiddartha"
FONT_SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"
FONT_MONO = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, 'Liberation Mono', monospace"

DEPLOYED_SITES = [
    ("siddarthakailasa.me", "https://siddarthakailasa.me"),
    ("earthlens", "https://earthlens-five.vercel.app"),
    ("healthgrid", "https://health-grid-smoky.vercel.app"),
    ("ghost-queue", "https://ghost-queue-4ddef.web.app/"),
    ("finteens", "https://fin-teens-app-demo.vercel.app"),
]

# Swiss editorial palette harmonized with siddarthakailasa.me (burnt vermilion, brass, forest green)
THEMES = {
    "dark": {
        "surface": "#15171c",
        "well": "#0f1115",
        "panel": "#1b1e24",
        "border": "#2a2e37",
        "divider": "#23262e",
        "img_border": "#323742",
        "bevel": "rgba(255,255,255,0.06)",
        "tick": "rgba(255,255,255,0.18)",
        "text": "#f2f1ed",
        "muted": "#a3a6ad",
        "subtle": "#898d96",
        "link": "#7caee8",
        # Signature vermilion (matches siddarthakailasa.me)
        "accent": "#e85d2a",
        "accent_soft": "#f28359",
        "accent_bg": "rgba(232,93,42,0.13)",
        "accent_b": "rgba(232,93,42,0.36)",
        "accent_ink": "#ffffff",
        # Trophy brass
        "brass": "#d4a23a",
        "brass_bg": "rgba(212,162,58,0.12)",
        "brass_b": "rgba(212,162,58,0.34)",
        # Live status green
        "live": "#34b362",
        "live_bg": "rgba(52,179,98,0.12)",
        "live_b": "rgba(52,179,98,0.32)",
        # Down/warn amber
        "warn": "#d97706",
        # Neutral chip
        "chip_bg": "#1e2128",
        "chip_b": "#2e333e",
        "chip_ink": "#c5c8cf",
        # Warm terracotta heatmap ramp
        "heat": ["#1d1f24", "#47281e", "#7a3822", "#b84a24", "#e85d2a"],
        "logo_bg": "#ffffff",
        "logo_b": "#343944",
    },
    "light": {
        "surface": "#faf9f6",
        "well": "#f1efe9",
        "panel": "#ffffff",
        "border": "#dfdcd4",
        "divider": "#e6e3db",
        "img_border": "#d6d2c9",
        "bevel": "rgba(255,255,255,0.92)",
        "tick": "rgba(24,23,21,0.20)",
        "text": "#181715",
        "muted": "#57534e",
        "subtle": "#706a64",
        "link": "#1f4fa3",
        # Signature vermilion
        "accent": "#c9461a",
        "accent_soft": "#b63e15",
        "accent_bg": "rgba(201,70,26,0.09)",
        "accent_b": "rgba(201,70,26,0.28)",
        "accent_ink": "#ffffff",
        # Trophy brass
        "brass": "#96680a",
        "brass_bg": "rgba(150,104,10,0.09)",
        "brass_b": "rgba(150,104,10,0.28)",
        # Live status green
        "live": "#1a7f37",
        "live_bg": "rgba(26,127,55,0.08)",
        "live_b": "rgba(26,127,55,0.25)",
        # Down/warn amber
        "warn": "#b45309",
        # Neutral chip
        "chip_bg": "#efede7",
        "chip_b": "#dcd8ce",
        "chip_ink": "#44403c",
        # Warm terracotta heatmap ramp
        "heat": ["#ebe8e1", "#f5cbb8", "#ec9773", "#d96436", "#b83d14"],
        "logo_bg": "#ffffff",
        "logo_b": "#dcd8ce",
    },
}


def save(name: str, svg: str) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / name).write_text(svg.strip() + "\n", encoding="utf-8")


def img_data_uri(filename: str) -> str:
    path = MEDIA / filename
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def crosshairs(x1: float, y1: float, x2: float, y2: float, color: str, s: float = 4.0) -> str:
    pts = [(x1, y1), (x2, y1), (x1, y2), (x2, y2)]
    return "".join(
        f'<line x1="{px - s}" y1="{py}" x2="{px + s}" y2="{py}" stroke="{color}" stroke-width="0.9"/>'
        f'<line x1="{px}" y1="{py - s}" x2="{px}" y2="{py + s}" stroke="{color}" stroke-width="0.9"/>'
        for px, py in pts
    )


def chip(x: float, y: float, label: str, fg: str, bg: str, bd: str, fs: float = 9.5, px: float = 8.5, h: float = 20, rx: float = 5, bold: bool = False) -> tuple[str, int]:
    w = int(round(len(label) * fs * 0.61 + px * 2))
    fw = "600" if bold else "500"
    el = (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{bg}" stroke="{bd}" stroke-width="1"/>'
        f'<text x="{x + w / 2:.1f}" y="{y + h / 2 + fs * 0.35:.1f}" text-anchor="middle" '
        f'font-family="{FONT_MONO}" font-size="{fs}" font-weight="{fw}" fill="{fg}">{escape(label)}</text>'
    )
    return el, w


def probe_sites() -> list[dict]:
    results = []
    for name, url in DEPLOYED_SITES:
        t0 = time.perf_counter()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "kailasasiddartha-profile-bot/1.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                ms = int((time.perf_counter() - t0) * 1000)
                results.append({"name": name, "url": url, "ok": 200 <= resp.status < 400, "status": resp.status, "ms": ms})
        except Exception:
            ms = int((time.perf_counter() - t0) * 1000)
            results.append({"name": name, "url": url, "ok": False, "status": 0, "ms": ms})
    return results


def fetch_github_stats(existing: dict) -> dict:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        return existing

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "User-Agent": "kailasasiddartha-profile-bot/1.0",
    }

    updated = dict(existing)

    # 1. GraphQL contributions & public repo count
    query = """
    query($login: String!) {
      user(login: $login) {
        repositories(first: 100, privacy: PUBLIC) { totalCount }
        contributionsCollection {
          totalCommitContributions
          totalPullRequestContributions
          contributionCalendar {
            totalContributions
            weeks { contributionDays { date contributionCount } }
          }
        }
      }
    }
    """
    try:
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            data=json.dumps({"query": query, "variables": {"login": LOGIN}}).encode("utf-8"),
            headers=headers,
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        user = payload.get("data", {}).get("user")
        if user:
            cc = user["contributionsCollection"]
            updated["public_repos"] = user["repositories"]["totalCount"]
            updated["total_contributions"] = cc["contributionCalendar"]["totalContributions"]
            updated["total_commits"] = cc["totalCommitContributions"]
            updated["total_prs"] = cc["totalPullRequestContributions"]
            updated["weeks"] = cc["contributionCalendar"]["weeks"]
    except Exception as exc:
        print(f"GraphQL fallback (keeping cached stats): {exc}", file=sys.stderr)

    # 2. Latest public push across user's repos
    try:
        req = urllib.request.Request(
            f"https://api.github.com/users/{LOGIN}/repos?sort=pushed&per_page=8&type=owner",
            headers=headers,
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            repos = json.loads(resp.read().decode("utf-8"))
        if repos:
            top = repos[0]
            repo_name = top["name"]
            branch = top.get("default_branch", "main")
            creq = urllib.request.Request(
                f"https://api.github.com/repos/{LOGIN}/{repo_name}/commits?per_page=1",
                headers=headers,
            )
            with urllib.request.urlopen(creq, timeout=12) as cresp:
                commits = json.loads(cresp.read().decode("utf-8"))
            if commits:
                c = commits[0]
                msg = (c["commit"]["message"] or "").splitlines()[0].strip()
                iso = c["commit"]["committer"]["date"]
                updated["latest_commit"] = {
                    "repo": repo_name,
                    "branch": branch,
                    "sha": c["sha"][:7],
                    "message": msg,
                    "date_iso": iso,
                }
    except Exception as exc:
        print(f"Latest commit fallback: {exc}", file=sys.stderr)

    return updated


def format_ist(iso_str: str) -> str:
    try:
        parsed = dt.datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        ist = parsed.astimezone(dt.timezone(dt.timedelta(hours=5, minutes=30)))
        return ist.strftime("%d %b %Y · %H:%M IST")
    except Exception:
        return iso_str[:10]


def load_stats(refresh: bool) -> dict:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if STATS_PATH.exists():
        stats = json.loads(STATS_PATH.read_text(encoding="utf-8"))
    else:
        stats = {
            "public_repos": 12,
            "total_contributions": 138,
            "total_commits": 128,
            "total_prs": 1,
            "weeks": [],
            "latest_commit": {
                "repo": "kailasasiddartha",
                "branch": "main",
                "sha": "2bb7e0d",
                "message": "feat: rotate Kavacha and AAVARTA covers to full-bleed banners",
                "date_iso": "2026-12-27T05:36:16Z",
            },
            "sites": [
                {"name": name, "url": url, "ok": True, "status": 200, "ms": 300}
                for name, url in DEPLOYED_SITES
            ],
            "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        }

    if refresh:
        stats = fetch_github_stats(stats)
        stats["sites"] = probe_sites()
        stats["updated_at"] = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
        STATS_PATH.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")

    return stats


def build_hero(stats: dict, t: dict) -> str:
    lc = stats["latest_commit"]
    repo = lc["repo"]
    msg = lc["message"]
    wrapped = textwrap.wrap(f'"{msg}"', width=34)[:2]
    if len(wrapped) == 2 and len(f'"{msg}"') > 66:
        wrapped[1] = wrapped[1][:31].rstrip() + '…"'
    msg_svg = "".join(
        f'<text x="634" y="{101 + i * 16}" font-family="{FONT_SANS}" font-size="11.5" fill="{t["muted"]}">{escape(line)}</text>'
        for i, line in enumerate(wrapped)
    )
    ist_label = format_ist(lc["date_iso"])

    cta_w = 178
    cta = (
        f'<rect x="30" y="168" width="{cta_w}" height="32" rx="8" fill="{t["accent"]}"/>'
        f'<text x="{30 + cta_w / 2:.1f}" y="188" text-anchor="middle" font-family="{FONT_MONO}" font-size="11" font-weight="600" fill="{t["accent_ink"]}">siddarthakailasa.me ↗</text>'
    )
    team_chip, tw = chip(30 + cta_w + 10, 171, "Team Klytos", t["chip_ink"], t["chip_bg"], t["chip_b"], fs=10, px=10, h=26, rx=7)

    m1, mw1 = chip(622, 171, f'{stats["public_repos"]} repos', t["text"], t["well"], t["divider"], fs=10, px=9.5, h=26, rx=7)
    m2, mw2 = chip(622 + mw1 + 6, 171, f'{stats["total_contributions"]} contrib', t["accent_soft"], t["accent_bg"], t["accent_b"], fs=10, px=9.5, h=26, rx=7, bold=True)
    m3, _ = chip(622 + mw1 + 6 + mw2 + 6, 171, f'{stats["total_commits"]} commits', t["chip_ink"], t["well"], t["divider"], fs=10, px=8.5, h=26, rx=7)

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="900" height="226" viewBox="0 0 900 226" role="img" aria-label="Siddartha Kailasa — Issue 01 / 2026">
  <defs>
    <style>
      @keyframes calmBlink {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.35; }} }}
      .liveDot {{ animation: calmBlink 2.5s ease-in-out infinite; }}
    </style>
  </defs>

  <!-- Left Masthead Plate -->
  <rect x="0.5" y="0.5" width="585" height="225" rx="14" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
  <line x1="16" y1="1.5" x2="569" y2="1.5" stroke="{t['bevel']}" stroke-width="1"/>
  {crosshairs(14, 14, 572, 212, t['tick'], 3.5)}

  <rect x="30" y="27" width="3" height="14" rx="1.5" fill="{t['accent']}"/>
  <text x="41" y="38" font-family="{FONT_MONO}" font-size="10.2" font-weight="600" letter-spacing="1.2" fill="{t['accent_soft']}">ISSUE 01 · 2026</text>
  <text x="166" y="38" font-family="{FONT_MONO}" font-size="10.2" fill="{t['subtle']}">/  BUILDER INDEX</text>
  <text x="556" y="38" text-anchor="end" font-family="{FONT_MONO}" font-size="10.2" fill="{t['subtle']}">GRIET · CSE (AI &amp; ML)</text>

  <line x1="30" y1="53" x2="556" y2="53" stroke="{t['divider']}" stroke-width="1"/>

  <text x="30" y="102" font-family="{FONT_SANS}" font-size="38" font-weight="800" letter-spacing="-1.2" fill="{t['text']}">Siddartha Kailasa</text>
  <text x="30" y="131" font-family="{FONT_SANS}" font-size="14" fill="{t['muted']}">Building multimodal AI tools, interactive web applications,</text>
  <text x="30" y="151" font-family="{FONT_SANS}" font-size="14" fill="{t['muted']}">and Linux security prototypes from Hyderabad, India.</text>

  {cta}
  {team_chip}
  <text x="{30 + cta_w + 10 + tw + 12}" y="188" font-family="{FONT_MONO}" font-size="10.5" fill="{t['subtle']}">2025–2029</text>

  <!-- Right Live Activity Plate -->
  <rect x="600.5" y="0.5" width="299" height="225" rx="14" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
  <line x1="616" y1="1.5" x2="884" y2="1.5" stroke="{t['bevel']}" stroke-width="1"/>

  <text x="622" y="38" font-family="{FONT_MONO}" font-size="10.2" font-weight="600" letter-spacing="1.2" fill="{t['subtle']}">LATEST ACTIVITY</text>
  <text x="862" y="38" text-anchor="end" font-family="{FONT_MONO}" font-size="9.5" fill="{t['live']}">AUTO</text>
  <circle cx="873" cy="34.5" r="3.4" fill="{t['live']}" class="liveDot"/>

  <line x1="622" y1="53" x2="878" y2="53" stroke="{t['divider']}" stroke-width="1"/>

  <!-- Recessed commit readout well -->
  <rect x="622" y="63" width="256" height="94" rx="9" fill="{t['well']}" stroke="{t['divider']}" stroke-width="1"/>
  <text x="634" y="82" font-family="{FONT_MONO}" font-size="10.2" fill="{t['subtle']}">▸ pushed  <tspan font-weight="600" fill="{t['link']}">{escape(repo)}</tspan></text>
  {msg_svg}
  <line x1="634" y1="129" x2="866" y2="129" stroke="{t['divider']}" stroke-width="1"/>
  <text x="634" y="146" font-family="{FONT_MONO}" font-size="9.5" fill="{t['subtle']}"><tspan fill="{t['accent_soft']}">{escape(lc["sha"])}</tspan> · {escape(ist_label)}</text>

  {m1}
  {m2}
  {m3}
</svg>'''


def build_nav_pill(label: str, icon_svg: str, t: dict, highlight: bool = False) -> str:
    bd = t["accent_b"] if highlight else t["border"]
    bg = t["panel"] if (highlight and t["surface"] == "#faf9f6") else t["surface"]
    arrow_c = t["accent"] if highlight else t["subtle"]
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="214" height="42" viewBox="0 0 214 42" role="img" aria-label="{escape(label)}">
  <rect x="0.5" y="0.5" width="213" height="41" rx="10" fill="{bg}" stroke="{bd}" stroke-width="1"/>
  <line x1="12" y1="1.5" x2="202" y2="1.5" stroke="{t['bevel']}" stroke-width="1"/>
  <g transform="translate(14, 12)">{icon_svg}</g>
  <text x="40" y="25.5" font-family="{FONT_SANS}" font-size="12.5" font-weight="600" fill="{t['text']}">{escape(label)}</text>
  <text x="198" y="25.5" text-anchor="end" font-family="{FONT_MONO}" font-size="11.5" fill="{arrow_c}">↗</text>
</svg>'''


def build_status_bar(stats: dict, t: dict) -> str:
    sites = stats["sites"]
    items_svg = []
    # Evenly spaced across x=186..886 (5 slots × 140px = 700px)
    slot_w = 140
    start_x = 186
    for i, s in enumerate(sites[:5]):
        cx = start_x + i * slot_w
        dot_c = t["live"] if s["ok"] else t["warn"]
        ms_txt = f'{s["ms"]}ms' if s["ok"] else "check"
        label = s["name"] if len(s["name"]) <= 12 else "portfolio"
        if i > 0:
            items_svg.append(f'<line x1="{cx}" y1="14" x2="{cx}" y2="30" stroke="{t["divider"]}" stroke-width="1"/>')
        items_svg.append(
            f'<circle cx="{cx + 15}" cy="22" r="2.9" fill="{dot_c}"/>'
            f'<text x="{cx + 24}" y="25.5" font-family="{FONT_MONO}" font-size="10" font-weight="600" fill="{t["text"]}">{escape(label)}</text>'
            f'<text x="{cx + slot_w - 13}" y="25.5" text-anchor="end" font-family="{FONT_MONO}" font-size="9.2" fill="{t["subtle"]}">{escape(ms_txt)}</text>'
        )
    all_ok = all(s["ok"] for s in sites)
    pip = t["live"] if all_ok else t["warn"]
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="900" height="44" viewBox="0 0 900 44" role="img" aria-label="Live deployment status">
  <rect x="0.5" y="0.5" width="899" height="43" rx="11" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
  <line x1="16" y1="1.5" x2="884" y2="1.5" stroke="{t['bevel']}" stroke-width="1"/>
  <rect x="18" y="18" width="8" height="8" rx="2" fill="{pip}"/>
  <text x="33" y="25.5" font-family="{FONT_MONO}" font-size="9.6" font-weight="600" letter-spacing="0.9" fill="{t['subtle']}">DEPLOYMENTS</text>
  <text x="172" y="25.5" text-anchor="end" font-family="{FONT_MONO}" font-size="9.2" font-weight="600" fill="{t['live'] if all_ok else t['warn']}">{"ALL UP" if all_ok else "CHECK"}</text>
  <line x1="186" y1="12" x2="186" y2="32" stroke="{t['divider']}" stroke-width="1"/>
  {"".join(items_svg)}
</svg>'''


def build_project_card(
    vol: str,
    category: str,
    title: str,
    desc_lines: list[str],
    status: str,
    tone: str,
    stack: str,
    footer_url: str,
    img_file: str,
    t: dict,
    img_x: int = 14,
    img_w: int = 262,
    par: str = "xMidYMid slice",
) -> str:
    if tone == "brass":
        s_fg, s_bg, s_bd, dot_c = t["brass"], t["brass_bg"], t["brass_b"], t["live"]
    elif tone == "live":
        s_fg, s_bg, s_bd, dot_c = t["live"], t["live_bg"], t["live_b"], t["live"]
    else:
        s_fg, s_bg, s_bd, dot_c = t["subtle"], t["chip_bg"], t["chip_b"], t["subtle"]

    st_w = int(round(len(status) * 9.0 * 0.61 + 14))
    st_x = 274 - st_w
    status_el = (
        f'<rect x="{st_x}" y="207" width="{st_w}" height="18.5" rx="4.5" fill="{s_bg}" stroke="{s_bd}" stroke-width="1"/>'
        f'<text x="{st_x + st_w / 2:.1f}" y="219.3" text-anchor="middle" font-family="{FONT_MONO}" font-size="9" font-weight="600" fill="{s_fg}">{escape(status)}</text>'
    )
    desc_svg = "\n  ".join(
        f'<text x="16" y="{241 + i * 16.5}" font-family="{FONT_SANS}" font-size="11.8" fill="{t["muted"]}">{escape(line)}</text>'
        for i, line in enumerate(desc_lines)
    )
    uri = img_data_uri(img_file)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="290" height="324" viewBox="0 0 290 324" role="img" aria-label="{escape(vol)} — {escape(title)}">
  <defs>
    <clipPath id="imgClip">
      <rect x="14" y="34" width="262" height="162" rx="9"/>
    </clipPath>
  </defs>

  <rect x="0.5" y="0.5" width="289" height="323" rx="14" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
  <line x1="16" y1="1.5" x2="274" y2="1.5" stroke="{t['bevel']}" stroke-width="1"/>

  <!-- Editorial Plate Index -->
  <text x="16" y="23" font-family="{FONT_MONO}" font-size="9.5" font-weight="600" letter-spacing="0.9" fill="{t['accent_soft']}">{escape(vol)}</text>
  <text x="274" y="23" text-anchor="end" font-family="{FONT_MONO}" font-size="9.2" letter-spacing="0.8" fill="{t['subtle']}">{escape(category)}</text>

  <!-- Recessed Real Image Frame -->
  <rect x="14" y="34" width="262" height="162" rx="9" fill="{t['well']}"/>
  <image href="{uri}" x="{img_x}" y="34" width="{img_w}" height="162" preserveAspectRatio="{par}" clip-path="url(#imgClip)"/>
  <rect x="14" y="34" width="262" height="162" rx="9" fill="none" stroke="{t['img_border']}" stroke-width="1"/>

  <!-- Title & Status -->
  <text x="16" y="221" font-family="{FONT_SANS}" font-size="15.5" font-weight="700" letter-spacing="-0.2" fill="{t['text']}">{escape(title)}</text>
  {status_el}

  <!-- Description & Stack -->
  {desc_svg}
  <text x="16" y="278" font-family="{FONT_MONO}" font-size="9.8" fill="{t['subtle']}">{escape(stack)}</text>

  <!-- Footer -->
  <line x1="16" y1="291" x2="274" y2="291" stroke="{t['divider']}" stroke-width="1"/>
  <circle cx="21" cy="308" r="2.6" fill="{dot_c}"/>
  <text x="30" y="311.5" font-family="{FONT_MONO}" font-size="9.6" fill="{t['link']}">{escape(footer_url)}</text>
  <text x="274" y="311.5" text-anchor="end" font-family="{FONT_MONO}" font-size="11" fill="{t['subtle']}">↗</text>
</svg>'''


def build_lab_card(tag: str, title: str, desc: str, url: str, badge_color: str, badge_bg: str, badge_b: str, live: bool, t: dict) -> str:
    dot_c = t["live"] if live else t["subtle"]
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="290" height="96" viewBox="0 0 290 96" role="img" aria-label="{escape(title)}">
  <rect x="0.5" y="0.5" width="289" height="95" rx="12" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
  <line x1="14" y1="1.5" x2="276" y2="1.5" stroke="{t['bevel']}" stroke-width="1"/>
  <rect x="16" y="16" width="32" height="32" rx="8" fill="{badge_bg}" stroke="{badge_b}" stroke-width="1"/>
  <text x="32" y="35.5" text-anchor="middle" font-family="{FONT_MONO}" font-size="9.5" font-weight="700" fill="{badge_color}">{escape(tag)}</text>
  <text x="58" y="30" font-family="{FONT_SANS}" font-size="13.5" font-weight="700" fill="{t['text']}">{escape(title)}</text>
  <text x="58" y="46" font-family="{FONT_SANS}" font-size="11.2" fill="{t['muted']}">{escape(desc)}</text>
  <line x1="16" y1="62" x2="274" y2="62" stroke="{t['divider']}" stroke-width="1"/>
  <circle cx="21" cy="78.5" r="2.5" fill="{dot_c}"/>
  <text x="30" y="82" font-family="{FONT_MONO}" font-size="9.6" fill="{t['link']}">{escape(url)}</text>
  <text x="274" y="82" text-anchor="end" font-family="{FONT_MONO}" font-size="10.5" fill="{t['subtle']}">↗</text>
</svg>'''


def build_timeline(t: dict) -> str:
    milestones = [
        ("JUN '25", "Launchpad", "Microsoft HYD", "neutral"),
        ("LATE '25", "Pragnya '25", "FinTeens", "neutral"),
        ("JAN '26", "TechSprint", "Top 10 · Earth Lens", "brass"),
        ("MAR '26", "COSMOS '26", "Hawkins Lab", "neutral"),
        ("APR '26", "CodeStorm", "8h Hackathon", "neutral"),
        ("SEP '26", "Convergence", "2nd · HealthGrid", "brass"),
        ("OCT '26", "Tech Horizon", "AAVARTA", "neutral"),
        ("OCT '26", "SIH & DevFest", "Kavacha · HYD", "neutral"),
        ("2026", "Bit N Build", "State Winner", "accent"),
    ]
    n = len(milestones)
    x_start, x_end = 60, 840
    rail_y = 92
    step = (x_end - x_start) / (n - 1)
    els = []
    for i, (date, title, note, kind) in enumerate(milestones):
        cx = x_start + i * step
        above = (i % 2 == 0)
        if kind == "accent":
            dot = (
                f'<circle cx="{cx:.1f}" cy="{rail_y}" r="8" fill="{t["accent_bg"]}" stroke="{t["accent_b"]}" stroke-width="1"/>'
                f'<circle cx="{cx:.1f}" cy="{rail_y}" r="4" fill="{t["accent"]}"/>'
            )
            note_c = t["accent_soft"]
        elif kind == "brass":
            dot = (
                f'<circle cx="{cx:.1f}" cy="{rail_y}" r="7" fill="{t["brass_bg"]}" stroke="{t["brass_b"]}" stroke-width="1"/>'
                f'<circle cx="{cx:.1f}" cy="{rail_y}" r="3.4" fill="{t["brass"]}"/>'
            )
            note_c = t["brass"]
        else:
            dot = (
                f'<circle cx="{cx:.1f}" cy="{rail_y}" r="5" fill="{t["surface"]}" stroke="{t["border"]}" stroke-width="1.2"/>'
                f'<circle cx="{cx:.1f}" cy="{rail_y}" r="2.2" fill="{t["subtle"]}"/>'
            )
            note_c = t["muted"]

        if above:
            els.append(f'<line x1="{cx:.1f}" y1="{rail_y - 8}" x2="{cx:.1f}" y2="{rail_y - 18}" stroke="{t["divider"]}" stroke-width="1"/>')
            els.append(f'<text x="{cx:.1f}" y="44" text-anchor="middle" font-family="{FONT_MONO}" font-size="8.6" fill="{t["subtle"]}">{escape(date)}</text>')
            els.append(f'<text x="{cx:.1f}" y="58" text-anchor="middle" font-family="{FONT_SANS}" font-size="11" font-weight="700" fill="{t["text"]}">{escape(title)}</text>')
            els.append(f'<text x="{cx:.1f}" y="71" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.5" font-weight="600" fill="{note_c}">{escape(note)}</text>')
        else:
            els.append(f'<line x1="{cx:.1f}" y1="{rail_y + 8}" x2="{cx:.1f}" y2="{rail_y + 18}" stroke="{t["divider"]}" stroke-width="1"/>')
            els.append(f'<text x="{cx:.1f}" y="121" text-anchor="middle" font-family="{FONT_MONO}" font-size="8.6" fill="{t["subtle"]}">{escape(date)}</text>')
            els.append(f'<text x="{cx:.1f}" y="135" text-anchor="middle" font-family="{FONT_SANS}" font-size="11" font-weight="700" fill="{t["text"]}">{escape(title)}</text>')
            els.append(f'<text x="{cx:.1f}" y="148" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.5" font-weight="600" fill="{note_c}">{escape(note)}</text>')
        els.append(dot)

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="900" height="164" viewBox="0 0 900 164" role="img" aria-label="2025 to 2026 Builder Timeline">
  <rect x="0.5" y="0.5" width="899" height="163" rx="14" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
  <line x1="16" y1="1.5" x2="884" y2="1.5" stroke="{t['bevel']}" stroke-width="1"/>
  {crosshairs(14, 14, 886, 150, t['tick'], 3)}

  <rect x="24" y="18" width="3" height="11" rx="1.5" fill="{t['accent']}"/>
  <text x="34" y="27.5" font-family="{FONT_MONO}" font-size="10" font-weight="600" letter-spacing="1.2" fill="{t['subtle']}">BUILDER TIMELINE · 2025 → 2026</text>
  <text x="876" y="27.5" text-anchor="end" font-family="{FONT_MONO}" font-size="9.5" fill="{t['subtle']}">9 MILESTONES</text>

  <!-- Main Rail -->
  <line x1="{x_start}" y1="{rail_y}" x2="{x_end}" y2="{rail_y}" stroke="{t['border']}" stroke-width="1.5"/>
  {"".join(els)}
</svg>'''


def heat_level(count: int) -> int:
    if count <= 0:
        return 0
    if count == 1:
        return 1
    if count <= 3:
        return 2
    if count <= 6:
        return 3
    return 4


def build_rhythm(stats: dict, t: dict) -> str:
    weeks = stats.get("weeks") or []
    # Fit 53 weeks cleanly across x=27..872 (13px cell + 3px gap = 16px pitch)
    weeks = weeks[-53:]
    cell = 13
    gap = 3
    pitch = cell + gap
    start_x = 27
    start_y = 54
    rects = []
    months_seen: list[tuple[int, str]] = []
    prev_month = ""
    for wi, week in enumerate(weeks):
        days = week.get("contributionDays", [])
        if days:
            d0 = days[0].get("date", "")
            if len(d0) >= 7:
                mo = dt.date.fromisoformat(d0).strftime("%b")
                if mo != prev_month:
                    if not months_seen or (wi - months_seen[-1][0]) >= 3:
                        months_seen.append((wi, mo))
                    prev_month = mo
        for di, day in enumerate(days[:7]):
            lvl = heat_level(int(day.get("contributionCount", 0)))
            x = start_x + wi * pitch
            y = start_y + di * pitch
            rects.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="3" fill="{t["heat"][lvl]}"/>')

    month_labels = "".join(
        f'<text x="{start_x + wi * pitch}" y="47" font-family="{FONT_MONO}" font-size="8.6" fill="{t["subtle"]}">{mo}</text>'
        for wi, mo in months_seen
    )
    legend = "".join(
        f'<rect x="{780 + i * 14}" y="172" width="10" height="10" rx="2.5" fill="{c}"/>'
        for i, c in enumerate(t["heat"])
    )
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="900" height="194" viewBox="0 0 900 194" role="img" aria-label="Contribution Rhythm Heatmap">
  <rect x="0.5" y="0.5" width="899" height="193" rx="14" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
  <line x1="16" y1="1.5" x2="884" y2="1.5" stroke="{t['bevel']}" stroke-width="1"/>

  <rect x="27" y="16" width="3" height="11" rx="1.5" fill="{t['accent']}"/>
  <text x="37" y="25.5" font-family="{FONT_MONO}" font-size="10" font-weight="600" letter-spacing="1.2" fill="{t['subtle']}">CONTRIBUTION RHYTHM · 53 WEEKS</text>
  <text x="873" y="25.5" text-anchor="end" font-family="{FONT_MONO}" font-size="10.2" fill="{t['muted']}"><tspan font-weight="700" fill="{t['accent_soft']}">{stats["total_contributions"]}</tspan> contributions  ·  <tspan font-weight="700" fill="{t['text']}">{stats["total_commits"]}</tspan> commits  ·  <tspan font-weight="700" fill="{t['text']}">{stats["total_prs"]}</tspan> PR</text>

  {month_labels}
  {"".join(rects)}

  <text x="27" y="180.5" font-family="{FONT_MONO}" font-size="9" fill="{t['subtle']}">Auto-rendered every 6h via GitHub Actions · zero third-party APIs</text>
  <text x="772" y="180.5" text-anchor="end" font-family="{FONT_MONO}" font-size="9" fill="{t['subtle']}">Less</text>
  {legend}
  <text x="857" y="180.5" font-family="{FONT_MONO}" font-size="9" fill="{t['subtle']}">More</text>
</svg>'''


def build_honors_edu(t: dict) -> str:
    wins = [
        ("Bit N Build '26 (International)", "STATE WINNER", "accent"),
        ("VNR VJIET Convergence 2K26", "2ND PLACE", "brass"),
        ("GDGoC GRIET TechSprint", "TOP 10 / 75+", "brass"),
        ("Hack'Ober 2026 · GDGoC GRIET", "ORGANISING", "neutral"),
        ("SIH 2026 · Kavacha (Klytos)", "INTERNAL", "neutral"),
        ("Tech Horizon 2.0 · DevFest '26", "2026", "neutral"),
    ]
    rows = []
    for i, (name, badge, kind) in enumerate(wins):
        y = 69 + i * 28.5
        if i > 0:
            rows.append(f'<line x1="24" y1="{y - 18}" x2="478" y2="{y - 18}" stroke="{t["divider"]}" stroke-width="1"/>')
        if kind == "accent":
            b_fg, b_bg, b_bd = t["accent_ink"], t["accent"], t["accent"]
        elif kind == "brass":
            b_fg, b_bg, b_bd = t["brass"], t["brass_bg"], t["brass_b"]
        else:
            b_fg, b_bg, b_bd = t["chip_ink"], t["chip_bg"], t["chip_b"]
        bw = int(round(len(badge) * 8.6 * 0.61 + 14))
        bx = 478 - bw
        rows.append(
            f'<text x="24" y="{y}" font-family="{FONT_SANS}" font-size="12.6" font-weight="500" fill="{t["text"]}">{escape(name)}</text>'
            f'<rect x="{bx}" y="{y - 12.5}" width="{bw}" height="18" rx="4.5" fill="{b_bg}" stroke="{b_bd}" stroke-width="1"/>'
            f'<text x="{bx + bw / 2:.1f}" y="{y - 0.5}" text-anchor="middle" font-family="{FONT_MONO}" font-size="8.6" font-weight="600" fill="{b_fg}">{escape(badge)}</text>'
        )

    logo_uri = img_data_uri("griet-seal.png")

    # Compute B.Tech progress bar (Aug 2025 -> May 2029)
    today = dt.date.today()
    start = dt.date(2025, 8, 1)
    end = dt.date(2029, 5, 31)
    frac = max(0.05, min(1.0, (today - start).days / (end - start).days))
    bar_w = 274
    fill_w = int(round(bar_w * frac))

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="900" height="238" viewBox="0 0 900 238" role="img" aria-label="Highlights, Recognition &amp; Education">
  <!-- Left Plate: Highlights -->
  <rect x="0.5" y="0.5" width="501" height="237" rx="14" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
  <line x1="16" y1="1.5" x2="486" y2="1.5" stroke="{t['bevel']}" stroke-width="1"/>
  <rect x="24" y="20" width="3" height="11" rx="1.5" fill="{t['brass']}"/>
  <text x="34" y="29.5" font-family="{FONT_MONO}" font-size="10" font-weight="600" letter-spacing="1.2" fill="{t['subtle']}">HIGHLIGHTS &amp; RECOGNITION</text>
  <line x1="24" y1="42" x2="478" y2="42" stroke="{t['divider']}" stroke-width="1"/>
  {"".join(rows)}

  <!-- Right Plate: Education -->
  <rect x="515.5" y="0.5" width="384" height="237" rx="14" fill="{t['surface']}" stroke="{t['border']}" stroke-width="1"/>
  <line x1="531" y1="1.5" x2="884" y2="1.5" stroke="{t['bevel']}" stroke-width="1"/>
  <rect x="539" y="20" width="3" height="11" rx="1.5" fill="{t['accent']}"/>
  <text x="549" y="29.5" font-family="{FONT_MONO}" font-size="10" font-weight="600" letter-spacing="1.2" fill="{t['subtle']}">EDUCATION</text>
  <line x1="539" y1="42" x2="876" y2="42" stroke="{t['divider']}" stroke-width="1"/>

  <rect x="539" y="58" width="60" height="60" rx="12" fill="{t['logo_bg']}" stroke="{t['logo_b']}" stroke-width="1"/>
  <clipPath id="logoClip"><rect x="543" y="62" width="52" height="52" rx="9"/></clipPath>
  <image href="{logo_uri}" x="543" y="62" width="52" height="52" preserveAspectRatio="xMidYMid meet" clip-path="url(#logoClip)"/>

  <text x="613" y="77" font-family="{FONT_SANS}" font-size="18" font-weight="800" letter-spacing="-0.3" fill="{t['text']}">GRIET</text>
  <text x="613" y="96" font-family="{FONT_SANS}" font-size="11.8" fill="{t['muted']}">Gokaraju Rangaraju Institute of</text>
  <text x="613" y="112" font-family="{FONT_SANS}" font-size="11.8" fill="{t['muted']}">Engineering &amp; Technology</text>

  <!-- Recessed Degree Block -->
  <rect x="539" y="134" width="337" height="44" rx="9" fill="{t['well']}" stroke="{t['divider']}" stroke-width="1"/>
  <text x="553" y="153" font-family="{FONT_SANS}" font-size="12" font-weight="600" fill="{t['text']}">B.Tech · CSE (AI &amp; ML)</text>
  <text x="553" y="169" font-family="{FONT_MONO}" font-size="9.5" fill="{t['subtle']}">Hyderabad, India  ·  GDGoC GRIET</text>

  <!-- Degree Progress Rail -->
  <text x="539" y="202" font-family="{FONT_MONO}" font-size="9.5" fill="{t['subtle']}">2025</text>
  <rect x="572" y="195" width="{bar_w}" height="6" rx="3" fill="{t['well']}" stroke="{t['divider']}" stroke-width="0.8"/>
  <rect x="572" y="195" width="{fill_w}" height="6" rx="3" fill="{t['accent']}"/>
  <text x="876" y="202" text-anchor="end" font-family="{FONT_MONO}" font-size="9.5" fill="{t['subtle']}">2029</text>
  <text x="709" y="220" text-anchor="middle" font-family="{FONT_MONO}" font-size="9" fill="{t['subtle']}">{int(round(frac * 100))}% through undergraduate degree</text>
</svg>'''


def generate_all(stats: dict) -> int:
    for old in OUT_DIR.glob("*.svg"):
        old.unlink()

    for mode, t in THEMES.items():
        save(f"masthead-{mode}.svg", build_hero(stats, t))

        globe = f'<circle cx="9" cy="9" r="7.2" fill="none" stroke="{t["accent"]}" stroke-width="1.6"/><ellipse cx="9" cy="9" rx="3.2" ry="7.2" fill="none" stroke="{t["accent"]}" stroke-width="1.2"/><line x1="2" y1="9" x2="16" y2="9" stroke="{t["accent"]}" stroke-width="1.2"/>'
        gh = f'<path d="M9 1.5a7.5 7.5 0 0 0-2.37 14.62c.38.07.52-.16.52-.36v-1.27c-2.1.46-2.54-1.01-2.54-1.01-.34-.87-.84-1.1-.84-1.1-.69-.47.05-.46.05-.46.76.05 1.16.78 1.16.78.68 1.16 1.77.82 2.2.63.07-.49.26-.82.48-1.01-1.67-.19-3.43-.84-3.43-3.72 0-.82.3-1.49.78-2.02-.08-.19-.34-.96.07-2 0 0 .64-.2 2.08.78a7.2 7.2 0 0 1 3.79 0c1.44-.98 2.08-.78 2.08-.78.41 1.04.15 1.81.07 2 .49.53.78 1.2.78 2.02 0 2.89-1.76 3.53-3.44 3.71.27.24.51.7.51 1.41v2.09c0 .2.14.44.52.36A7.5 7.5 0 0 0 9 1.5Z" fill="{t["muted"]}"/>'
        li = f'<rect x="1.8" y="1.8" width="14.4" height="14.4" rx="2.8" fill="none" stroke="{t["muted"]}" stroke-width="1.5"/><line x1="5.6" y1="7.5" x2="5.6" y2="12.6" stroke="{t["muted"]}" stroke-width="1.6" stroke-linecap="round"/><circle cx="5.6" cy="5.2" r="0.95" fill="{t["muted"]}"/><path d="M9 12.6V7.5M9 9.6c0-1.2.9-2 2.1-2s1.8.8 1.8 2.1v2.9" fill="none" stroke="{t["muted"]}" stroke-width="1.5" stroke-linecap="round"/>'
        mail = f'<rect x="1.8" y="3.4" width="14.4" height="11.2" rx="2.2" fill="none" stroke="{t["muted"]}" stroke-width="1.5"/><path d="M2.4 4.5L9 9.5l6.6-5" fill="none" stroke="{t["muted"]}" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/>'

        save(f"nav-portfolio-{mode}.svg", build_nav_pill("siddarthakailasa.me", globe, t, highlight=True))
        save(f"nav-github-{mode}.svg", build_nav_pill("GitHub", gh, t))
        save(f"nav-linkedin-{mode}.svg", build_nav_pill("LinkedIn", li, t))
        save(f"nav-email-{mode}.svg", build_nav_pill("Email", mail, t))

        save(f"deployments-{mode}.svg", build_status_bar(stats, t))

        # 6 Flagship Anthology Plates (award winners first)
        save(f"vol-01-earthlens-{mode}.svg", build_project_card(
            "VOL. 01", "GEO + AI", "Earth Lens",
            ["Multimodal AI for environmental", "and infrastructure hazards."],
            "TOP 10", "brass", "TS · Firebase · Maps · Gemini", "earthlens-five.vercel.app",
            "earth-lens.png", t, img_x=14, img_w=267, par="xMinYMid slice"
        ))
        save(f"vol-02-healthgrid-{mode}.svg", build_project_card(
            "VOL. 02", "HEALTH AI", "HealthGrid",
            ["Synthetic healthcare data &", "clinical cohort exploration."],
            "2ND PLACE", "brass", "React · TS · Causal SCM", "health-grid-smoky.vercel.app",
            "healthgrid.png", t
        ))
        save(f"vol-03-ghostqueue-{mode}.svg", build_project_card(
            "VOL. 03", "REALTIME", "GHOST-QUEUE",
            ["Contactless virtual queuing &", "live store ticket platform."],
            "LIVE", "live", "React · Firebase · Firestore", "ghost-queue-4ddef.web.app",
            "ghost-queue.png", t, img_x=14, img_w=265, par="xMinYMin slice"
        ))
        save(f"vol-04-finteens-{mode}.svg", build_project_card(
            "VOL. 04", "FINTECH", "FinTeens",
            ["Financial education for teenagers", "through interactive workflows."],
            "LIVE", "live", "React · JavaScript · Vite", "fin-teens-app-demo.vercel.app",
            "finteens.jpg", t
        ))
        save(f"vol-05-aavarta-{mode}.svg", build_project_card(
            "VOL. 05", "WEBGL2", "AAVARTA",
            ["Coastal Mission Observatory with", "Three.js & GPU drift model."],
            "FORK", "neutral", "TS · Three.js · WebGL2", "upstream: Koushikktech/TechHorizon",
            "aavarta.jpg", t
        ))
        save(f"vol-06-kavacha-{mode}.svg", build_project_card(
            "VOL. 06", "SECURITY", "Kavacha",
            ["Linux host-defense & containment", "toolkit with kernel actions."],
            "FORK", "neutral", "TS · Python · Linux · Security", "upstream: Koushikktech/Kavacha",
            "kavacha.jpg", t
        ))

        # Campus & Utility Lab (3 individually clickable compact cards)
        save(f"lab-oracle-{mode}.svg", build_lab_card(
            "SQL", "oracle", "In-browser SQL & PL/SQL runner", "kailasasiddartha/oracle",
            t["accent_soft"], t["accent_bg"], t["accent_b"], False, t
        ))
        save(f"lab-grietlab-{mode}.svg", build_lab_card(
            "LAB", "grietlab (SL)", "Campus lab companion web app", "grietlab.vercel.app",
            t["live"], t["live_bg"], t["live_b"], True, t
        ))
        save(f"lab-studysphere-{mode}.svg", build_lab_card(
            "DOC", "StudySphere", "Collaborative GRIET study fork", "GRIET.StudySphere",
            t["brass"], t["brass_bg"], t["brass_b"], False, t
        ))

        save(f"timeline-{mode}.svg", build_timeline(t))
        save(f"rhythm-{mode}.svg", build_rhythm(stats, t))
        save(f"honors-edu-{mode}.svg", build_honors_edu(t))

    return len(list(OUT_DIR.glob("*.svg")))


def main() -> None:
    refresh = "--offline" not in sys.argv
    stats = load_stats(refresh=refresh)
    count = generate_all(stats)
    print(f"Generated {count} SVGs | repos={stats['public_repos']} contrib={stats['total_contributions']} sites_up={sum(s['ok'] for s in stats['sites'])}/{len(stats['sites'])}")


if __name__ == "__main__":
    main()
