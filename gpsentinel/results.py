"""Health results for the invented patients (M8): test values over time and the fixed rules that read them.

Every value is made up. The same patient reference always gives the same results, so the demo, the
tests and the tour video agree. The rules are a visible table, not a trained model: a named clinician
must sign it off before anyone relies on it, and the screen says so until then.

The ranges are for adults who are not pregnant. Children and pregnant patients have different ranges,
so readable_by_rules() turns them away instead of showing a misleading colour.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date
from typing import Dict, List, Optional

import pandas as pd

OK, WATCH, ACT = 0, 1, 2
WORD = {OK: "✓ In usual range", WATCH: "▲ Outside usual range", ACT: "■ Needs prompt GP review"}
COLOUR = {OK: "#30A46C", WATCH: "#F5A524", ACT: "#E5484D"}
DATES = [date(2024, 2, 5), date(2024, 8, 5), date(2025, 2, 3), date(2025, 8, 4), date(2026, 2, 2), date(2026, 8, 3)]
SIGNED_OFF_BY: Optional[str] = None      # put the clinician's name here once the table below has been checked


@dataclass(frozen=True)
class Test:
    key: str
    name: str        # plain-English name
    organ: str       # part lit up on the 3D body
    unit: str
    explain: str     # what the test tells you, in everyday words
    source: str      # where the usual range comes from
    act_note: str    # what the red level is based on


TESTS: List[Test] = [
    Test("bp", "Blood pressure", "heart", "mmHg",
         "How hard the blood pushes on the artery walls. The top number is when the heart beats, the bottom number when it rests.",
         "NICE NG136: clinic reading below 140/90, or below 150/90 at age 80 and over",
         "180/120 or more, the NICE NG136 level for prompt assessment"),
    Test("spo2", "Oxygen level", "lungs", "%",
         "How much oxygen the blood is carrying, read with a clip on the finger. Some people with long-term lung disease "
         "have a lower personal target set by their team.",
         "NEWS2, Royal College of Physicians: 96% or more scores zero", "91% or less, the highest NEWS2 oxygen score"),
    Test("hb", "Haemoglobin", "blood", "g/L",
         "The part of red blood cells that carries oxygen. A low level is called anaemia and often causes tiredness.",
         "World Health Organization: 130 or more for men, 120 or more for women", "Below 100: demo level for the practice to set"),
    Test("chol", "Non-HDL cholesterol", "arteries", "mmol/L",
         "The 'bad' fats in the blood that can build up inside the arteries.",
         "NHS guide for healthy adults: below 4", "Above 7.5, the NICE NG238 level for specialist assessment"),
    Test("hba1c", "Average blood sugar (HbA1c)", "pancreas", "mmol/mol",
         "Average blood sugar over the last two to three months. 42 to 47 means a higher risk of diabetes; "
         "48 or more is in the diabetes range and needs confirming.",
         "WHO and NICE: below 42", "75 or more: demo level for the practice to set"),
    Test("egfr", "Kidney function (eGFR)", "kidneys", "mL/min",
         "Roughly how well the kidneys clean the blood. Higher is better. One low reading is repeated before anyone is told "
         "they have kidney disease.",
         "NICE NG203: 60 or more", "Below 30: demo level for the practice to set"),
]
BY_KEY = {t.key: t for t in TESTS}


def readable_by_rules(p: dict) -> str:
    """Empty when the adult ranges fit this patient, otherwise the plain-English reason they do not."""
    if p["age"] < 18:
        return "This patient is a child. Children have different usual ranges, so no colours are shown."
    if p.get("pregnant"):
        return "This patient is pregnant. Usual ranges change in pregnancy, so no colours are shown."
    return ""


def status(key: str, value, p: dict) -> int:
    """Read one result with the fixed table: OK, WATCH or ACT."""
    if key == "bp":
        s, d = value
        if s >= 180 or d >= 120:
            return ACT
        top = 150 if p["age"] >= 80 else 140
        return WATCH if s >= top or d >= 90 or s < 90 or d < 60 else OK
    if key == "spo2":
        return ACT if value <= 91 else WATCH if value < 96 else OK
    if key == "hb":
        return ACT if value < 100 else WATCH if value < (130 if p["sex"] == "M" else 120) else OK
    if key == "chol":
        return ACT if value > 7.5 else WATCH if value >= 4 else OK
    if key == "hba1c":
        return ACT if value >= 75 else WATCH if value >= 42 else OK
    if key == "egfr":
        return ACT if value < 30 else WATCH if value < 60 else OK
    raise KeyError(key)


def usual_band(key: str, p: dict) -> tuple:
    """(low, high) of the usual range for the graph; None means no limit on that side."""
    return {"bp": (90, 150 if p["age"] >= 80 else 140), "spo2": (96, 100),
            "hb": (130 if p["sex"] == "M" else 120, None), "chol": (None, 4), "hba1c": (None, 42), "egfr": (60, None)}[key]


def results_for(p: dict) -> Dict[str, list]:
    """Six readings, six months apart, for each test. Invented, and always the same for the same patient."""
    rng = random.Random(f"results-{p['nhs_ref']}")
    age, risk = p["age"], p["clinical_risk"]
    has = lambda base, extra: rng.random() < base + (extra if risk else 0)
    older = max(age - 40, 0) / 100
    high_bp, diabetes, kidney = has(older * .5, .25), has(older * .15, .25), has(max(age - 60, 0) / 160, .15 if age >= 50 else .02)
    anaemia, lung, fats = has(.03 + older * .12, .06), has(older * .06, .15 if age >= 50 else .02), has(.18 + older * .2, .08)

    def series(start, end, noise, places=0):
        out = [start + (end - start) * i / 5 + rng.gauss(0, noise) for i in range(6)]
        return [round(v, places) if places else int(round(v)) for v in out]

    sys0 = rng.uniform(112, 128) + older * 16
    syst = series(sys0 + (rng.uniform(14, 30) if high_bp else 0), sys0 + (rng.uniform(16, 56) if high_bp else 2), 3)
    dias = [int(round(s * .56 + 6 + rng.gauss(0, 1.5))) for s in syst]
    top_hb = 148 if p["sex"] == "M" else 134
    return {
        "bp": list(zip(syst, dias)),
        "spo2": [min(v, 100) for v in (series(95, rng.uniform(90, 95), .5) if lung else series(98, 97.6, .5))],
        "hb": series(top_hb - 8, rng.uniform(92, 118), 2) if anaemia else series(top_hb, top_hb - 1, 2),
        "chol": series(rng.uniform(4.6, 6.4), rng.uniform(3.6, 6.2), .15, 1) if fats else series(3.4, 3.3, .12, 1),
        "hba1c": series(rng.uniform(46, 60), rng.uniform(46, 82), 1.5) if diabetes else series(36, 37 + older * 4, 1),
        "egfr": series(rng.uniform(56, 68), rng.uniform(26, 56), 1.5) if kidney else series(98 - older * 40, 96 - older * 42, 2),
    }


def show(key: str, value) -> str:
    return f"{value[0]}/{value[1]}" if key == "bp" else f"{value}"


def latest(p: dict) -> List[dict]:
    """The newest reading of each test with its status, in the order the screen shows them."""
    res = results_for(p)
    return [dict(key=t.key, name=t.name, organ=t.organ, unit=t.unit, value=show(t.key, res[t.key][-1]),
                 first=show(t.key, res[t.key][0]), status=status(t.key, res[t.key][-1], p)) for t in TESTS]


def table(p: dict) -> pd.DataFrame:
    """The same numbers as the pictures, as a plain table (for screen readers and for checking)."""
    res = results_for(p)
    rows = []
    for t in TESTS:
        row = {"test": f"{t.name} ({t.unit})"}
        row |= {f"{d:%b %Y}": show(t.key, v) for d, v in zip(DATES, res[t.key])}
        rows.append(row | {"latest reading": WORD[status(t.key, res[t.key][-1], p)]})
    return pd.DataFrame(rows)


AGE_BANDS = [("18 to 39", 18, 39), ("40 to 64", 40, 64), ("65 to 79", 65, 79), ("80 and over", 80, 200)]


def practice_view(patients: List[dict]) -> pd.DataFrame:
    """For each age band, the share of patients whose latest reading is outside the usual range."""
    adults = [(p, {r["key"]: r["status"] for r in latest(p)}) for p in patients if not readable_by_rules(p)]
    rows = []
    for label, lo, hi in AGE_BANDS:
        grp = [s for p, s in adults if lo <= p["age"] <= hi]
        rows.append({"age band": label, "patients": len(grp)}
                    | {t.key: round(100 * sum(s[t.key] > OK for s in grp) / max(len(grp), 1)) for t in TESTS})
    return pd.DataFrame(rows)


def examples(patients: List[dict]) -> List[tuple]:
    """A few invented patients worth opening first, found by rule so they always exist."""
    found, used = [], set()

    def pick(label, test):
        for p in patients:
            if p["nhs_ref"] in used or readable_by_rules(p):
                continue
            if test(p, {r["key"]: r["status"] for r in latest(p)}):
                used.add(p["nhs_ref"])
                found.append((f"{label}: {p['name']}, {p['age']} ({p['nhs_ref']})", p["nhs_ref"]))
                return

    pick("Several results to review", lambda p, s: p["age"] >= 65 and s["bp"] and s["hba1c"] and s["egfr"] and s["spo2"] == 0)
    pick("Low oxygen", lambda p, s: p["age"] >= 50 and s["spo2"] == ACT)
    pick("Anaemia", lambda p, s: p["age"] >= 50 and s["hb"] == ACT and not s["hba1c"])
    pick("Raised cholesterol only", lambda p, s: s["chol"] == WATCH and sum(map(bool, s.values())) == 1)
    pick("Everything in usual range", lambda p, s: p["age"] >= 65 and not any(s.values()))
    return found
