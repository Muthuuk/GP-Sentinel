"""3D pictures and trend graphs for the health results screen (M8).

The 3D pictures use three.js, kept inside this app (static/three.min.js), so nothing is fetched from
another website and they work on NHS Wi-Fi. Each one runs in its own small frame. If a browser has no
3D support, the frame says so and lists the same results as text.

Meaning never depends on colour alone: every status also has a shape and words.
"""
from __future__ import annotations

import json
from html import escape
from pathlib import Path
from typing import List

import pandas as pd

from .results import COLOUR, DATES, OK, TESTS, WORD, latest, results_for, status, usual_band

ROOT = Path(__file__).resolve().parent.parent
STATIC, MEDIA = ROOT / "static", ROOT / "media"


def file_url(path: Path) -> str:
    """Address of a file served by this app (its folder is listed in gr.set_static_paths)."""
    return f"/gradio_api/file={path.as_posix()}"


def _frame(page: str, data, title: str, height: int) -> str:
    html = (STATIC / page).read_text(encoding="utf-8")
    safe = json.dumps(data).replace("<", "\\u003c")       # patient text can never close the script tag
    html = html.replace("__THREE__", file_url(STATIC / "three.min.js")).replace("__DATA__", safe)
    return (f'<iframe title="{escape(title)}" srcdoc="{escape(html, quote=True)}" loading="eager" '
            f'style="width:100%;height:{height}px;border:0;border-radius:18px;display:block"></iframe>')


def body(p: dict) -> str:
    """The turning 3D body: each organ takes the colour of its newest result."""
    items = [r | {"colour": COLOUR[r["status"]], "word": WORD[r["status"]],
                  "explain": next(t.explain for t in TESTS if t.key == r["key"])} for r in latest(p)]
    return _frame("body3d.html", dict(items=items), f"3D body with the newest results for {p['name']}", 660)


def towers(view: pd.DataFrame) -> str:
    """3D towers: share of each age band outside the usual range, one row of towers per age band."""
    data = dict(bands=list(view["age band"]), tests=[t.name.replace(" (HbA1c)", "").replace(" (eGFR)", "") for t in TESTS],
                values=[[int(r[t.key]) for t in TESTS] for _, r in view.iterrows()])
    return _frame("towers3d.html", data, "3D towers: share of patients outside the usual range by age band", 560)


# ------------------------------------------------------------------ trend graphs (plain SVG)
CSS = """
<style>
.hr-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:18px;padding:6px 2px 14px;perspective:1400px}
.hr-card{background:#fff;color:#1d2733;border-radius:16px;border-top:5px solid var(--v);padding:14px 16px 12px;
  box-shadow:0 8px 0 rgba(20,28,43,.12),0 16px 26px rgba(20,28,43,.18);transition:transform .25s}
.hr-card:hover{transform:rotateX(3deg) rotateY(-3deg) translateY(-3px)}
.hr-card .nm{font-size:17px;font-weight:700;color:#1d2733}
.hr-card .val{font-size:30px;font-weight:800;color:#1d2733;line-height:1.2}
.hr-card .val small{font-size:15px;font-weight:600;color:#52606d}
.hr-card .pill{display:inline-block;border-radius:999px;padding:2px 11px;font-size:14px;font-weight:700;background:var(--v);color:#101418}
.hr-card p{margin:6px 0 0;font-size:14.5px;line-height:1.45;color:#3b4754}
.hr-card svg{width:100%;height:auto;display:block;margin-top:6px}
.hr-card svg text{font-family:inherit;font-size:12px;fill:#52606d}
.hr-card svg .end{font-size:13px;font-weight:700;fill:#1d2733}
.hr-sum{background:#fff;color:#1d2733;border-left:6px solid var(--v);border-radius:12px;padding:14px 18px;font-size:17px;line-height:1.55;
  box-shadow:0 6px 18px rgba(20,28,43,.12)}
.hr-sum b,.hr-sum li,.hr-sum p{color:#1d2733}
.hr-sum ul{margin:6px 0 6px 20px}
/* The app's dark mode paints text near-white; these cards stay white, so their text must stay dark. */
.hr-card p,.hr-card div,.hr-card span,.hr-card small,.hr-sum,.hr-sum div,.hr-sum span,.hr-sum p,.hr-sum b,.hr-sum li,.hr-sum ul{color:#1d2733 !important}
@media (prefers-reduced-motion:reduce){.hr-card{transition:none}.hr-card:hover{transform:none}}
</style>
"""
W, H, L, R, T, B = 340, 176, 36, 44, 12, 26
FULL = {"bp": (50, 190), "spo2": (86, 100), "hb": (80, 170), "chol": (2, 7), "hba1c": (30, 80), "egfr": (15, 110)}


def _svg(t, vals: list, p: dict) -> str:
    lines = [("top", [v[0] for v in vals]), ("bottom", [v[1] for v in vals])] if t.key == "bp" else [("", vals)]
    flat = [v for _, s in lines for v in s]
    lo, hi = min(FULL[t.key][0], *flat), max(FULL[t.key][1], *flat)
    x = lambda i: L + i * (W - L - R) / (len(vals) - 1)
    y = lambda v: T + (hi - v) * (H - T - B) / (hi - lo)
    a, b = usual_band(t.key, p)
    a, b = lo if a is None else a, hi if b is None else b
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{escape(t.name)} over time">']
    if t.key != "bp":
        out.append(f'<rect x="{L}" y="{y(b):.1f}" width="{W-L-R}" height="{y(a)-y(b):.1f}" fill="#30A46C" opacity=".13"/>')
    else:       # two numbers, two limits: draw each upper limit instead of one band
        for lim in (b, 90):
            out.append(f'<line x1="{L}" x2="{W-R}" y1="{y(lim):.1f}" y2="{y(lim):.1f}" stroke="#30A46C" stroke-width="1.5" stroke-dasharray="5 4"/>'
                       f'<text x="{L-5}" y="{y(lim)+4:.1f}" text-anchor="end">{lim}</text>')
    if t.key != "bp":
        for v in sorted({a, b}):
            out.append(f'<text x="{L-5}" y="{y(v)+4:.1f}" text-anchor="end">{v:g}</text>')
    out.append(f'<line x1="{L}" x2="{W-R}" y1="{H-B}" y2="{H-B}" stroke="#cbd3dc"/>')
    for i in (0, 5):
        out.append(f'<text x="{x(i):.1f}" y="{H-8}" text-anchor="{"start" if i == 0 else "end"}">{DATES[i]:%b %Y}</text>')
    for name, s in lines:
        out.append(f'<polyline fill="none" stroke="#2E75B6" stroke-width="2" stroke-linejoin="round" points="'
                   + " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(s)) + '"/>')
        for i, v in enumerate(s):
            tip = f"{DATES[i]:%d %b %Y}: {name + ' number ' if name else ''}{v} {t.unit}"
            out.append(f'<g><title>{tip}</title><circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="12" fill="transparent"/>'
                       f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="4" fill="#2E75B6" stroke="#fff" stroke-width="2"/></g>')
        out.append(f'<text class="end" x="{x(5)+9:.1f}" y="{y(s[-1])+4:.1f}">{s[-1]}</text>')
    return "".join(out) + "</svg>"


def graphs(p: dict) -> str:
    """One card per test: newest value, status in words, three-year graph and a plain explanation."""
    res, cards = results_for(p), []
    for t, r in zip(TESTS, latest(p)):
        key = "dashed green lines = upper limits" if t.key == "bp" else "green band = usual range"
        cards.append(f'<div class="hr-card" style="--v:{COLOUR[r["status"]]}"><div class="nm">{escape(t.name)}</div>'
                     f'<div class="val">{r["value"]} <small>{t.unit}</small></div><span class="pill">{WORD[r["status"]]}</span>'
                     f'{_svg(t, res[t.key], p)}<p style="font-size:13px;margin-top:0">{key}</p>'
                     f'<p>{escape(t.explain)}</p></div>')
    return CSS + f'<div class="hr-grid">{"".join(cards)}</div>'


def summary(p: dict) -> str:
    """A short plain-English reading of the newest results, worst first. It suggests a review, never a diagnosis."""
    rs: List[dict] = sorted(latest(p), key=lambda r: -r["status"])
    flagged = [r for r in rs if r["status"] != OK]
    worst = rs[0]["status"]
    if flagged:
        items = "".join(f'<li><b>{escape(r["name"])}: {r["value"]} {r["unit"]}</b> · {WORD[r["status"]]} '
                        f'(was {r["first"]} in {DATES[0]:%B %Y})</li>' for r in flagged)
        text = f'<b>{len(flagged)} of {len(rs)} results are outside the usual range.</b><ul>{items}</ul>' \
               'A GP or nurse should look at these with the patient. A result outside the range is a reason to check, not a diagnosis.'
    else:
        text = f'<b>All {len(rs)} results are in the usual range.</b> Carry on with routine checks.'
    who = f'{escape(p["name"])}, aged {p["age"]} ({p["nhs_ref"]}, invented patient)'
    return CSS + f'<div class="hr-sum" style="--v:{COLOUR[worst]}"><p style="margin:0 0 6px">{who}</p>{text}</div>'


def local_video(name: str, title: str) -> str:
    """A video stored inside the app, because many NHS networks block YouTube."""
    vtt = MEDIA / f"{name}.vtt"
    captions = f'<track kind="captions" srclang="en" label="English" src="{file_url(vtt)}">' if vtt.exists() else ""
    return ('<div style="max-width:860px;margin:0 auto"><video controls playsinline preload="metadata" '
            f'poster="{file_url(MEDIA / (name + "-poster.jpg"))}" aria-label="{escape(title)}" '
            'style="width:100%;border-radius:12px;background:#141c2b;display:block">'
            f'<source src="{file_url(MEDIA / (name + ".mp4"))}" type="video/mp4">{captions}'
            'Your browser cannot play this video.</video></div>')
