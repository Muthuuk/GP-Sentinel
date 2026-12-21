"""3D flip cards for the flu dashboard, drawn with HTML and CSS only (no plug-ins, no JavaScript,
no outside files), the same method as room3d.py in VirtualMDT-Rx, so it works on NHS Wi-Fi and offline.

Each card shows one flu group. The front has this season's uptake as a big number and two bars
(this season and last season) against the practice's own target. Hover, tap or tab to a card to turn
it round and read the counts behind the number.

Meaning never depends on colour alone: each verdict also has a shape (✓ ▲ ○).
"""
from __future__ import annotations

from html import escape

import pandas as pd

GREEN, AMBER, GREY = "#30A46C", "#F5A524", "#8B95A1"

CSS = """
<style>
.gs-room{background:radial-gradient(ellipse at 50% 0%,#24344d 0%,#141c2b 70%);border-radius:18px;padding:20px 14px 26px;
  perspective:1400px;overflow:hidden;color:#EEF2F7;font-family:inherit}
.gs-room .ttl{margin:0 0 4px 8px;font-size:1.3rem;color:#fff !important;font-weight:700}
.gs-room .sub{margin:0 0 16px 8px;font-size:1.02rem;color:#C9D3DF !important}
.gs-row{display:flex;flex-wrap:wrap;justify-content:center;gap:16px 14px;transform-style:preserve-3d}
.gc{width:210px;height:310px;position:relative;transform-style:preserve-3d;outline:none;cursor:pointer}
.gc .turn{position:absolute;inset:0;transform-style:preserve-3d;transition:transform .7s cubic-bezier(.2,.7,.2,1)}
.gc:hover .turn,.gc:focus .turn{transform:rotateY(180deg)}
.gc .face{position:absolute;inset:0;backface-visibility:hidden;-webkit-backface-visibility:hidden;border-radius:16px;
  background:linear-gradient(180deg,rgba(255,255,255,.10),rgba(255,255,255,.03));border:1px solid rgba(255,255,255,.16);
  border-top:5px solid var(--v);box-shadow:0 18px 30px rgba(0,0,0,.35);padding:12px 12px;text-align:left}
.gc .back{transform:rotateY(180deg);background:linear-gradient(180deg,#22304a,#18233a);font-size:14px;line-height:1.4;overflow-y:auto}
.gc .nm{font-size:16px;font-weight:700;color:#fff;min-height:2.6em;line-height:1.25}
.gc .big{font-size:36px;font-weight:800;color:#fff;margin:2px 0}
.gc .big small{font-size:14px;font-weight:600;color:#C9D3DF}
.gc .bar{position:relative;height:12px;border-radius:6px;background:rgba(255,255,255,.12);margin:6px 0 2px}
.gc .bar i{position:absolute;left:0;top:0;bottom:0;border-radius:6px}
.gc .bar b{position:absolute;top:-4px;bottom:-4px;width:3px;background:#fff;border-radius:2px}
.gc .lbl{font-size:13px;line-height:1.3;color:#C9D3DF}
.gc .verdict{display:inline-block;margin-top:8px;padding:2px 10px;border-radius:999px;font-size:14px;font-weight:700;
  background:var(--v);color:#101418}
.gc .back b{color:#fff !important}
.gc .back p{margin:2px 0;color:#DCE4EE}
.gs-legend{margin:14px 8px 0;font-size:.95rem;color:#C9D3DF !important}
@media (prefers-reduced-motion:reduce){.gc .turn{transition:none}}
</style>
"""


def verdict(uptake: float, last: float, target: float) -> tuple[str, str]:
    if uptake >= target:
        return GREEN, "✓ Target reached"
    if uptake >= last:
        return AMBER, "▲ Ahead of last season"
    return GREY, "○ Behind last season so far"


def render(up: pd.DataFrame, today_label: str, target: float) -> str:
    if up.empty:
        return CSS + '<div class="gs-room"><div class="ttl">Flu uptake</div><p class="sub">No eligible patients.</p></div>'
    cards = []
    for _, r in up.iterrows():
        colour, word = verdict(r.uptake, r.last_season, target)
        cards.append(f"""
<div class="gc" tabindex="0" style="--v:{colour}" aria-label="{escape(r.group)}: {r.uptake:.0f} percent vaccinated. {word}">
 <div class="turn">
  <div class="face">
   <div class="nm">{escape(r.group)}</div>
   <div class="big">{r.uptake:.0f}%<small> vaccinated</small></div>
   <div class="bar"><i style="width:{min(r.uptake,100):.0f}%;background:{colour}"></i><b style="left:{target:.0f}%"></b></div>
   <div class="lbl">This season</div>
   <div class="bar"><i style="width:{min(r.last_season,100):.0f}%;background:#6E7D90"></i><b style="left:{target:.0f}%"></b></div>
   <div class="lbl">Last season {r.last_season:.0f}% · white line = target {target:.0f}%</div>
   <div class="verdict">{word}</div>
  </div>
  <div class="face back">
   <b>{escape(r.group)}</b>
   <p>Eligible: {r.eligible}</p><p>Vaccinated: {r.vaccinated}</p><p>Booked: {r.booked}</p>
   <p>Messaged, not booked yet: {r.messaged}</p><p>Phone or letter list: {r.phone_or_letter}</p>
   <p>Home-visit list: {r.home_visit}</p><p>Said no: {r.declined}</p><p>Group opens: {r.opens:%d %b %Y}</p>
  </div>
 </div>
</div>""")
    total_n, total_g = int(up.eligible.sum()), int(up.vaccinated.sum())
    sub = f"Practice clock: {escape(today_label)}. {total_g} of {total_n} eligible patients vaccinated ({100 * total_g / max(total_n, 1):.0f}%)."
    return (CSS + f'<div class="gs-room"><div class="ttl">Flu uptake by group</div><p class="sub">{sub}</p>'
            f'<div class="gs-row">{"".join(cards)}</div>'
            '<div class="gs-legend">Hover, tap or tab to a card to turn it round and see the counts. '
            'Each person is counted once, in the first group that fits.</div></div>')
