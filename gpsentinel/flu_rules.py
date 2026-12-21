"""The flu season table and the eligibility rule (M2).

Eligibility is not guessed or learned: it is a small table that a named person checks against the
national annual flu letter once a year. Next season only SEASON changes; the code stays the same.

The table below follows the national flu immunisation programme 2026 to 2027 letter (published
26 February 2026, amended 9 June 2026), which made no changes to the eligible groups. It is
deliberately simplified for a teaching demonstrator: frontline health and care staff (vaccinated by
their employer) and school-aged children (vaccinated in school) are left out because the GP surgery
does not call them in.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List, Optional


@dataclass(frozen=True)
class Cohort:
    key: str
    label: str      # plain-English name shown on the dashboard
    opens: date     # first day this group can be invited


SEASON = {
    "name": "2026 to 2027",
    "source": "National flu immunisation programme 2026 to 2027 letter (UKHSA, DHSC, NHS England), 26 Feb 2026, amended 9 Jun 2026",
    "checked_by": "NOT YET SIGNED OFF - a named clinician must check this table against the letter",
    "checked_on": None,
    "children_age_date": date(2026, 8, 31),   # children aged 2 or 3 on this date are eligible
    "older_adult_age_date": date(2027, 3, 31),  # aged 65 or over by this date
    "most_done_by": date(2026, 11, 30),         # most vaccinations expected by the end of November
    "season_ends": date(2027, 3, 31),           # vaccinations still allowed until the end of March
    "valid_until": date(2027, 8, 31),           # after this the app warns that the table is out of date
}

S, O = date(2026, 9, 1), date(2026, 10, 1)
COHORTS: List[Cohort] = [
    # order matters: a patient is counted in the FIRST group that fits, so each person is counted once
    Cohort("pregnant", "Pregnant", S),
    Cohort("child_2_3", "Children aged 2 and 3", S),
    Cohort("child_risk", "Children at clinical risk", S),
    Cohort("care_home", "Care home residents", O),
    Cohort("age65", "Aged 65 and over", O),
    Cohort("adult_risk", "Under 65 at clinical risk", O),
    Cohort("carer", "Carers", O),
    Cohort("contact_immuno", "Household contacts of immunosuppressed people", O),
]
BY_KEY = {c.key: c for c in COHORTS}


def age_on(dob: date, on: date) -> int:
    """Whole years of age on a given day."""
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def cohort_for(p: dict) -> Optional[Cohort]:
    """The flu group a patient belongs to this season, or None if not eligible through the GP surgery.

    `p` is one row of the synthetic practice list (see synthetic.py).
    """
    dob = p["dob"]
    a_child = age_on(dob, SEASON["children_age_date"])
    a_old = age_on(dob, SEASON["older_adult_age_date"])
    a_now = age_on(dob, S)
    if p.get("pregnant"):
        return BY_KEY["pregnant"]
    if a_child in (2, 3):
        return BY_KEY["child_2_3"]
    # children from 6 months to under 18 in a clinical risk group (6 months taken as age 0 born before 1 March 2026)
    if a_now < 18 and p.get("clinical_risk") and (a_now >= 1 or dob <= date(2026, 3, 1)):
        return BY_KEY["child_risk"]
    if a_now < 18:
        return None   # healthy school-age children are vaccinated in school, not called by the surgery
    if p.get("care_home"):
        return BY_KEY["care_home"]
    if a_old >= 65:
        return BY_KEY["age65"]
    if p.get("clinical_risk"):
        return BY_KEY["adult_risk"]
    if p.get("carer"):
        return BY_KEY["carer"]
    if p.get("contact_immuno"):
        return BY_KEY["contact_immuno"]
    return None


def table_warning(today: date) -> str:
    """A plain-English warning when the season table is unchecked or out of date (hazard H9)."""
    msgs = []
    if not SEASON["checked_on"]:
        msgs.append("The flu season table has not been signed off by a named clinician yet.")
    if today > SEASON["valid_until"]:
        msgs.append("The flu season table is out of date: update it from the new annual flu letter.")
    return " ".join(msgs)
