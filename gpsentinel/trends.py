"""M7: local and national health trends from open data.

Published figures for whole populations only, never patient records. The figures sit in
data/open_health_data.json, each with its source and date, so the page works when a government website
is down. Weekly flu admissions are the one fast-moving series: the app asks the UKHSA open data service
for the newest weeks and falls back to the stored copy, always saying which one is on screen.

Fixed rules, not the AI, decide every label:
  above / below England   England's figure lies outside the 99.8% range around the practice's figure
  rising faster           the practice's rise is bigger than England's AND bigger than chance alone
"""
from __future__ import annotations

import json
import time
import urllib.request
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path

import pandas as pd

from .view3d import CSS as CARD_CSS
from .view3d import _frame

DATA = json.loads((Path(__file__).resolve().parent.parent / "data" / "open_health_data.json").read_text(encoding="utf-8"))
AREAS = [("practice", "Alwoodley"), ("leeds", "Leeds"), ("west_yorkshire", "West Yorkshire"), ("england", "England")]
PRACTICE, ENGLAND, SOFT = "#2E75B6", "#1d2733", "#9FB3C8"
FLAG, HIGH, SAME, LOW = "flag", "above", "similar", "below"
LOOK = {FLAG: ("#E5834B", "▲▲ Above England and rising faster"), HIGH: ("#F5A524", "▲ Above England"),
        SAME: ("#9FB3C8", "● Similar to England"), LOW: ("#30A46C", "▼ Below England")}


# ------------------------------------------------------------------ the fixed rules
def first(series: list) -> int:
    """Position of the first year with a figure (some years were not published)."""
    return next(i for i, v in enumerate(series) if v is not None)


def change(series: list) -> float:
    """Percentage points gained or lost between the first and last published year."""
    return series[-1] - series[first(series)]


def verdict(c: dict) -> str:
    england = c["england"][-1]
    if england > c["high"]:
        return LOW
    if england >= c["low"]:
        return SAME
    real_rise = c["low"] > c["practice"][first(c["practice"])]       # more than chance movement
    return FLAG if real_rise and change(c["practice"]) > change(c["england"]) else HIGH


def ordered() -> list[dict]:
    """Flagged conditions first, then the most common."""
    rank = {FLAG: 0, HIGH: 1, SAME: 2, LOW: 3}
    return sorted(DATA["conditions"], key=lambda c: (rank[verdict(c)], -c["practice"][-1]))


# ------------------------------------------------------------------ drawing
CSS = CARD_CSS + """
<style>
.tr-key{display:flex;flex-wrap:wrap;gap:6px 18px;font-size:14px;color:#3b4754;margin-top:6px}
.tr-key i{display:inline-block;width:20px;height:0;border-top:3px solid;vertical-align:middle;margin-right:6px}
.tr-bar{display:grid;grid-template-columns:116px 1fr 52px;gap:8px;align-items:center;font-size:14.5px;color:#1d2733;margin-top:7px}
.tr-bar b{display:block;height:13px;border-radius:0 4px 4px 0}.tr-bar span:last-child{text-align:right;font-weight:700;color:#1d2733}
.hr-card .src{font-size:13px}.hr-card .src a{color:#1F4E79 !important;text-decoration:underline;padding:0;margin:0}
</style>
"""


def bars(values: dict, unit: str = "%", places: int = 1) -> str:
    top = max(v for v in values.values() if v is not None)
    out = []
    for key, name in AREAS:
        v = values.get(key)
        if v is None:
            out.append(f'<div class="tr-bar"><span>{name}</span><span>not published</span><span></span></div>')
        else:
            out.append(f'<div class="tr-bar"><span>{name}</span><span><b style="width:{100 * v / top:.1f}%;'
                       f'background:{PRACTICE if key == "practice" else SOFT}"></b></span><span>{v:.{places}f}{unit}</span></div>')
    return "".join(out)


def _lines(c: dict) -> str:
    """Practice (solid blue) against England (dashed), with a gap where a year was not published."""
    w, h, left, right, top, bottom = 340, 150, 12, 58, 14, 26
    a, b, years = c["practice"], c["england"], DATA["years"]
    flat = [v for v in a + b if v is not None]
    pad = (max(flat) - min(flat)) * .15 or .1
    lo, hi = min(flat) - pad, max(flat) + pad
    x = lambda i: left + i * (w - left - right) / (len(years) - 1)
    y = lambda v: top + (hi - v) * (h - top - bottom) / (hi - lo)
    out = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{escape(c["name"])}: Alwoodley and England by year">'
           f'<line x1="{left}" x2="{w - right}" y1="{h - bottom}" y2="{h - bottom}" stroke="#cbd3dc"/>']
    s = first(a)
    for i, anchor in ((s, "start"), (len(years) - 1, "end")):
        out.append(f'<text x="{x(i):.1f}" y="{h - 8}" text-anchor="{anchor}">{years[i]}</text>')
    for name, series, colour, dash in (("England", b, ENGLAND, ' stroke-dasharray="5 4"'), ("Alwoodley", a, PRACTICE, "")):
        pts = [(i, v) for i, v in enumerate(series) if v is not None]
        out.append(f'<polyline fill="none" stroke="{colour}" stroke-width="2"{dash} points="'
                   + " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in pts) + '"/>')
        for i, v in pts:
            out.append(f'<g><title>{name}, {years[i]}: {v:.1f}%</title><circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="11" fill="transparent"/>'
                       f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="3.5" fill="{colour}" stroke="#fff" stroke-width="1.5"/></g>')
    # end labels, pushed apart when the two lines finish close together
    ya, yb = y(a[-1]), y(b[-1])
    if abs(ya - yb) < 15:
        mid, up = (ya + yb) / 2, -1 if a[-1] >= b[-1] else 1
        ya, yb = mid + up * 7.5, mid - up * 7.5
    out.append(f'<text class="end" style="fill:{PRACTICE}" x="{x(4) + 9:.1f}" y="{ya + 4:.1f}">{a[-1]:.1f}%</text>'
               f'<text class="end" x="{x(4) + 9:.1f}" y="{yb + 4:.1f}">{b[-1]:.1f}%</text>')
    return "".join(out) + "</svg>"


def _source(key: str) -> str:
    s = DATA["sources"][key]
    return f'<p class="src">Source: <a href="{s["url"]}" target="_blank" rel="noopener">{escape(s["name"])}</a>. Published {s["published"]}.</p>'


def summary() -> str:
    flags = [c for c in ordered() if verdict(c) == FLAG]
    items = "".join(f'<li><b>{escape(c["name"])}</b>: {c["practice"][-1]:.1f}% at the practice, {c["england"][-1]:.1f}% in England</li>' for c in flags)
    old = DATA["age65"]
    return CSS + (f'<div class="hr-sum" style="--v:{LOOK[FLAG][0]}"><b>{len(flags)} of {len(DATA["conditions"])} conditions are above '
                  f'England and rising faster</b><ul>{items}</ul><p style="margin:0">A higher figure does not mean worse care. This practice '
                  f'has more people aged 65 and over ({old["practice"]:.0f}% against {old["england"]:.0f}% in England), these figures are '
                  'not adjusted for age, and good checking finds more cases.</p></div>')


def cards() -> str:
    out = []
    for c in ordered():
        colour, word = LOOK[verdict(c)]
        start = DATA["years"][first(c["practice"])]
        note = ("<p>Most of this rise came in one year, 2022/23. A jump like that often means a change in how cases were recorded, "
                "so check it before acting on it.</p>" if c["key"] == "ckd" else "")
        out.append(f'<div class="hr-card" style="--v:{colour}"><div class="nm">{escape(c["name"])}</div>'
                   f'<div class="val">{c["practice"][-1]:.1f}% <small>of patients, {c["ages"]}</small></div><span class="pill">{word}</span>'
                   f'<p>{escape(c["plain"])}</p>{_lines(c)}'
                   f'<div class="tr-key"><span><i style="border-color:{PRACTICE}"></i>Alwoodley</span>'
                   f'<span><i style="border-color:{ENGLAND};border-top-style:dashed"></i>England</span></div>'
                   + bars({k: (c[k][-1] if isinstance(c[k], list) else c[k]) for k, _ in AREAS})
                   + f'<p>Since {start}: Alwoodley {change(c["practice"]):+.1f} points, England {change(c["england"]):+.1f} points.</p>{note}</div>')
    return CSS + f'<div class="hr-grid">{"".join(out)}</div>'


def towers() -> str:
    """3D towers for the six most common conditions in the four areas."""
    six = sorted(DATA["conditions"], key=lambda c: -c["practice"][-1])[:6]
    short = dict(bp="BP", dep="Depr.", ndh="Pre-diab", ob="Obese", dm="Diab.", smk="Smoking", ast="Asthma", ckd="Kidney", can="Cancer")
    data = dict(bands=[n for _, n in AREAS], tests=[c["name"] for c in six], short=[short.get(c["key"], c["name"]) for c in six],
                values=[[round(c[k][-1] if isinstance(c[k], list) else c[k], 1) for c in six] for k, _ in AREAS],
                tip="Taller tower = more people with the condition (%), 2025/26. Alwoodley is at the front. Drag to turn.")
    return _frame("towers3d.html", data, "3D towers: the six most common conditions in Alwoodley, Leeds, West Yorkshire and England", 560)


READERS = ["Patient or carer", "GP or practice team"]
RISK = {"ndh", "ob", "smk"}          # risks rather than illnesses, so the wording differs


def explore(key: str, reader: str) -> str:
    """One condition, explained for the person asking. General information only, never personal advice."""
    c = next(x for x in DATA["conditions"] if x["key"] == key)
    now, eng, n = c["practice"][-1], c["england"][-1], c["practice_count"][-1]
    colour, word = LOOK[verdict(c)]
    if reader == READERS[0]:
        what = "Being at risk is not the same as being ill, and it can often be changed." if key in RISK else "Many people live well with it when it is checked and treated."
        body = (f"<p>{escape(c['plain'])} {what}</p><p>At Alwoodley Medical Centre about <b>{round(now)} in every 100</b> patients ({c['ages']}) have this on their "
                f"record. In England it is about {round(eng)} in 100.</p>" if now >= 1.5 else
                f"<p>{escape(c['plain'])} {what}</p><p>At Alwoodley Medical Centre about <b>{round(now * 10)} in every 1,000</b> patients ({c['ages']}) have this on "
                f"their record. In England it is about {round(eng * 10)} in 1,000.</p>")
        body += ("<p><b>Questions you could ask your surgery</b></p><ul><li>Should I be checked for this?</li><li>If I already have it, when is my next review?</li>"
                 "<li>What can I do myself that would help most?</li></ul><p>These figures say nothing about your own health. "
                 '<a href="https://www.nhs.uk/conditions/" target="_blank" rel="noopener">Read about conditions on the NHS website</a>.</p>')
    else:
        gap = round(n - n * eng / now)
        body = (f"<p><b>{n:,} patients</b> are on this register ({now:.1f}%, {c['ages']}). At England's rate it would be about {n - gap:,}, "
                f"so the register is about <b>{abs(gap):,} {'larger' if gap >= 0 else 'smaller'}</b>. This is not adjusted for age.</p>"
                "<p><b>Questions for the practice team</b></p><ul>"
                + ("<li>Is this more illness, better case finding, or a change in recording?</li>" if verdict(c) in (FLAG, HIGH) else
                   "<li>Is this less illness, or are some patients not yet found or recorded?</li>" if verdict(c) == LOW else
                   "<li>Are any groups of patients missing from this register?</li>")
                + "<li>Who on the register has not had a review this year?</li><li>Which of them are also on the vulnerable-patient list?</li></ul>")
    return CSS + f'<div class="hr-sum" style="--v:{colour}"><b style="font-size:19px">{escape(c["name"])}</b> · {word}{body}</div>'


def table() -> pd.DataFrame:
    rows = [(c["name"], c["ages"], *(f'{(c[k][-1] if isinstance(c[k], list) else c[k]):.1f}' for k, _ in AREAS),
             f'{change(c["practice"]):+.1f}', f'{change(c["england"]):+.1f}', DATA["years"][first(c["practice"])], LOOK[verdict(c)][1]) for c in ordered()]
    return pd.DataFrame(rows, columns=["condition", "ages counted", *(f"{n} %" for _, n in AREAS),
                                       "Alwoodley change (points)", "England change (points)", "change since", "reading"])


def other_cards() -> str:
    """Antibiotics and deprivation."""
    a, d = DATA["antibiotics"], DATA["deprivation"]
    return CSS + ('<div class="hr-grid">'
        f'<div class="hr-card" style="--v:{PRACTICE}"><div class="nm">Antibiotic prescriptions</div><p>Items for every 1,000 patients, {a["period"]}.</p>'
        + bars(a["per_1000"], "", 1) + '<p>Fewer is usually better, because overuse helps germs become resistant.</p>' + _source("antibiotics") + '</div>'
        f'<div class="hr-card" style="--v:{PRACTICE}"><div class="nm">Broad-spectrum antibiotics</div><p>Share of antibiotic items, {a["period"]}. '
        'These kill many kinds of germ and are best kept for when they are really needed.</p>'
        + bars(a["broad_percent"]) + _source("antibiotics") + '</div>'
        f'<div class="hr-card" style="--v:{PRACTICE}"><div class="nm">Deprivation score</div><p>A higher score means a poorer area '
        '(income, work, health, housing and more).</p>'
        + bars({k: d[k] for k, _ in AREAS}, "", 1) + _source("deprivation") + '</div></div>')


# ------------------------------------------------------------------ winter flu (England)
API = ("https://api.ukhsa-dashboard.data.gov.uk/themes/infectious_disease/sub_themes/respiratory/topics/Influenza/geography_types/"
       "Nation/geographies/England/metrics/influenza_healthcare_hospitalAdmissionRateByWeek?age=all&year={year}&page_size=60&format=json")
_CACHE: dict = {"at": 0.0, "weeks": None}


def season_start(today: date) -> date:
    return date(today.year if today.month >= 8 else today.year - 1, 8, 31)


def parse(payload: dict) -> list[dict]:
    """Keep only complete weekly England figures; anything odd raises, so the stored copy is used instead."""
    weeks = []
    for r in payload["results"]:
        if r["age"] == "all" and r["geography"] == "England" and not r["in_reporting_delay_period"]:
            rate = float(r["metric_value"])
            if not 0 <= rate < 200:
                raise ValueError("flu rate out of range")
            weeks.append(dict(week=date.fromisoformat(r["date"]).isoformat(), rate=rate))
    return weeks


def _download(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "GP-Sentinel research demonstrator", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=6) as r:
        return json.loads(r.read(2_000_000))


def flu_weeks(today: date, download=None) -> tuple[list[dict], bool]:
    """(weekly figures this season, True when they came from UKHSA just now). Asks at most twice a day."""
    stored = DATA["flu_admissions"]
    if time.time() - _CACHE["at"] > 12 * 3600:
        _CACHE.update(at=time.time(), weeks=None)
        try:
            start, got = season_start(today), []
            for year in range(start.year, today.year + 1):
                got += parse((download or _download)(API.format(year=year)))
            got = sorted((w for w in got if w["week"] >= start.isoformat()), key=lambda w: w["week"])
            if got and got[-1]["week"] >= stored[-1]["week"]:      # never replace the stored copy with something older
                _CACHE["weeks"] = got
        except Exception:                                          # no internet, a changed service, bad data: stored copy
            pass
    return (_CACHE["weeks"], True) if _CACHE["weeks"] else (stored, False)


def flu(today: date | None = None, download=None) -> str:
    today = today or datetime.now().date()
    weeks, live = flu_weeks(today, download)
    w, h, left, right, top, bottom = 340, 170, 28, 46, 14, 26
    hi = max(k["rate"] for k in weeks) * 1.1 or 1
    n = max(len(weeks) - 1, 1)
    x = lambda i: left + i * (w - left - right) / n
    y = lambda v: top + (hi - v) * (h - top - bottom) / hi
    day = lambda iso: date.fromisoformat(iso)
    svg = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Weekly flu hospital admissions in England">'
           f'<line x1="{left}" x2="{w - right}" y1="{y(0):.1f}" y2="{y(0):.1f}" stroke="#cbd3dc"/>']
    svg.append(f'<text x="{left}" y="{h - 8}">{day(weeks[0]["week"]):%d %b}</text>'
               f'<text x="{w - right}" y="{h - 8}" text-anchor="end">{day(weeks[-1]["week"]):%d %b}</text>')
    svg.append(f'<polyline fill="none" stroke="{PRACTICE}" stroke-width="2" points="' + " ".join(f"{x(i):.1f},{y(k['rate']):.1f}" for i, k in enumerate(weeks)) + '"/>')
    for i, k in enumerate(weeks):
        svg.append(f'<g><title>Week from {day(k["week"]):%d %b %Y}: {k["rate"]:.1f} per 100,000</title><circle cx="{x(i):.1f}" cy="{y(k["rate"]):.1f}" r="9" fill="transparent"/>'
                   f'<circle cx="{x(i):.1f}" cy="{y(k["rate"]):.1f}" r="3" fill="{PRACTICE}"/></g>')
    svg.append(f'<text class="end" x="{x(len(weeks) - 1) + 7:.1f}" y="{y(weeks[-1]["rate"]) + 4:.1f}">{weeks[-1]["rate"]:.1f}</text></svg>')
    last, prev = weeks[-1]["rate"], weeks[-2]["rate"] if len(weeks) > 1 else weeks[-1]["rate"]
    way = "▲ Up" if last > prev else "▼ Down" if last < prev else "● No change"
    end = day(weeks[-1]["week"]) + timedelta(days=6)
    where = "Newest figures, read from UKHSA by this app." if live else f"Stored copy, read on {day(DATA['read_on']):%d %B %Y}."
    stale = (f"<p><b>⚠️ These weekly figures are more than {(today - end).days // 7} weeks old.</b> Open the source for the newest.</p>"
             if (today - end).days > 21 else "")
    u = DATA["flu_uptake"]
    rows = "".join(f'<div class="tr-bar" style="grid-template-columns:1fr 62px 62px"><span>{escape(g)}</span><span style="text-align:right;font-weight:700">{now:.1f}%</span>'
                   f'<span style="font-weight:400">{then:.1f}%</span></div>' for g, now, then in u["groups"])
    return CSS + ('<div class="hr-grid">'
        f'<div class="hr-card" style="--v:{PRACTICE}"><div class="nm">Flu hospital admissions, England</div>'
        f'<div class="val">{last:.1f} <small>per 100,000 people, week ending {end:%d %b %Y}</small></div>'
        f'<span class="pill" style="background:#BFD7EE">{way} from {prev:.1f} the week before</span>{"".join(svg)}{stale}<p>{where}</p>{_source("admissions")}</div>'
        f'<div class="hr-card" style="--v:{PRACTICE}"><div class="nm">Flu vaccine uptake, England</div>'
        f'<p>Share of each group vaccinated by {day(u["up_to"]):%d %B %Y}, against the same week last season. Early figures that can change.</p>'
        '<div class="tr-bar" style="grid-template-columns:1fr 62px 62px;font-weight:600"><span></span><span style="text-align:right">Now</span><span style="font-weight:600">Last year</span></div>'
        f'{rows}<p>UKHSA does not publish flu uptake for single surgeries.</p>{_source("uptake")}</div></div>')
