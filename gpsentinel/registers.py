"""Practice registers (M1): who is flu-eligible and who is vulnerable.

The vulnerable register feeds the check-ins (checkins.py). Its tiers are set by fixed, visible rules
that a practice can change, never by the AI:
  Tier 1 (weekly check-in):      care home, housebound, severe frailty, or out of hospital in the last 30 days
  Tier 2 (fortnightly check-in): moderate frailty, or lives alone with a long-term condition
  Tier 3 (monthly check-in):     aged 75+ living alone, or mild frailty and living alone
"""
from __future__ import annotations

from typing import List, Optional

import pandas as pd

from .flu_rules import cohort_for

TIER_RHYTHM = {1: "weekly", 2: "fortnightly", 3: "monthly"}


def vulnerable_tier(p: dict) -> Optional[int]:
    """1, 2 or 3 for a vulnerable patient (1 = most at risk), otherwise None."""
    recent = p.get("discharged_days_ago") is not None and p["discharged_days_ago"] <= 30
    if p.get("care_home") or p.get("housebound") or p.get("frailty") == "severe" or recent:
        return 1
    if p.get("frailty") == "moderate" or (p.get("lives_alone") and p.get("clinical_risk") and p["age"] >= 18):
        return 2
    if p.get("lives_alone") and (p["age"] >= 75 or p.get("frailty") == "mild"):
        return 3
    return None


def why_vulnerable(p: dict) -> str:
    """Short plain-English reasons, shown to staff next to each name."""
    r = []
    if p.get("care_home"):
        r.append("lives in a care home")
    if p.get("housebound"):
        r.append("housebound")
    if p.get("frailty") in ("mild", "moderate", "severe"):
        r.append(f"{p['frailty']} frailty")
    if p.get("discharged_days_ago") is not None and p["discharged_days_ago"] <= 30:
        r.append(f"left hospital {p['discharged_days_ago']} days ago")
    if p.get("lives_alone"):
        r.append("lives alone")
    if p.get("clinical_risk"):
        r.append("long-term condition")
    return ", ".join(r)


def flu_register(patients: List[dict]) -> pd.DataFrame:
    rows = []
    for p in patients:
        c = cohort_for(p)
        if c:
            rows.append(dict(ref=p["nhs_ref"], name=p["name"], age=p["age"], group=c.label, opens=c.opens,
                             contact=p["contact"], housebound=p["housebound"], care_home=p["care_home"]))
    return pd.DataFrame(rows)


def vulnerable_register(patients: List[dict]) -> pd.DataFrame:
    rows = []
    for p in patients:
        t = vulnerable_tier(p)
        if t:
            rows.append(dict(ref=p["nhs_ref"], name=p["name"], age=p["age"], tier=t, check_in=TIER_RHYTHM[t],
                             why=why_vulnerable(p), contact=p["contact"]))
    return pd.DataFrame(rows).sort_values(["tier", "age"], ascending=[True, False]).reset_index(drop=True)
