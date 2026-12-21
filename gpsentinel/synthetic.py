"""A made-up GP practice list (M1). No real person is in it.

The same seed always gives the same 2,000 patients, so the demo, the tests and the tour video all
show the same numbers. The mix of ages and conditions is roughly like a suburban English practice,
but it is invented for teaching and is not taken from any real practice's figures.
"""
from __future__ import annotations

import random
from datetime import date, timedelta
from typing import List

FIRST = ["Alex", "Sam", "Jo", "Chris", "Pat", "Ravi", "Aisha", "Tom", "Mei", "Olu", "Hannah", "Priya", "Jack", "Zara",
         "Leon", "Grace", "Imran", "Ruth", "Noah", "Amara", "Ewan", "Fatima", "Kofi", "Lily", "Owen", "Sofia"]
LAST = ["Ashby", "Brook", "Carver", "Dale", "Ellery", "Finch", "Garth", "Holt", "Irwin", "Jessop", "Kerr", "Lomax",
        "Marsh", "Nolan", "Orme", "Penn", "Quill", "Rook", "Shaw", "Thorne", "Underhill", "Vance", "Wren", "Yates"]
FRAILTY = ["fit", "mild", "moderate", "severe"]


def practice(n: int = 2000, seed: int = 2026) -> List[dict]:
    """Return `n` invented patients as plain dictionaries."""
    rng = random.Random(seed)
    out = []
    for i in range(n):
        # age bands weighted roughly like an English practice list (0-4, 5-17, 18-44, 45-64, 65-79, 80-99)
        lo, hi = rng.choices([(0, 4), (5, 17), (18, 44), (45, 64), (65, 79), (80, 99)], weights=[5.5, 15, 34, 25.5, 14, 6])[0]
        age = rng.randint(lo, hi)
        dob = date(2026, 9, 1) - timedelta(days=age * 365 + rng.randint(0, 364))
        sex = rng.choice("FM")
        old = age >= 65
        risk = rng.random() < (0.45 if old else 0.15 if age >= 18 else 0.05)
        frail = "fit"
        if old:
            frail = rng.choices(FRAILTY, weights=[50, 28, 15, 7] if age < 80 else [25, 30, 28, 17])[0]
        care_home = old and frail == "severe" and rng.random() < 0.35
        housebound = (not care_home) and old and frail in ("moderate", "severe") and rng.random() < 0.4
        contact = rng.choices(["mobile", "email", "none"], weights=[78, 12, 10] if not old else [62, 10, 28])[0]
        p = dict(
            nhs_ref=f"SYN-{i + 1:05d}",                      # a made-up reference, not an NHS number
            name=f"{rng.choice(FIRST)} {rng.choice(LAST)}",
            sex=sex, dob=dob, age=age,
            pregnant=(sex == "F" and 18 <= age <= 44 and rng.random() < 0.04),
            clinical_risk=risk,
            carer=(18 <= age < 65 and rng.random() < 0.06),
            contact_immuno=(18 <= age < 65 and rng.random() < 0.02),
            care_home=care_home, housebound=housebound, frailty=frail,
            lives_alone=(age >= 18 and rng.random() < (0.35 if old else 0.12)),
            discharged_days_ago=(rng.randint(1, 60) if old and rng.random() < 0.06 else None),
            contact=contact,
            flu_last_season=None,   # filled in below for those who were eligible last season
            keenness=rng.random(),  # how readily this invented person books after a message (demo behaviour only)
        )
        out.append(p)
    # last season's vaccination, so the dashboard can compare this season with last
    for p in out:
        p["flu_last_season"] = p["keenness"] < (0.78 if p["age"] >= 65 else 0.45)
    return out
