"""Acceptance targets: the release gate on the right-hand side of the V model.

Runs whole simulated seasons and checks the safety promises in the design (hazards H4 to H9).
CI runs `python -m gpsentinel.evaluate`; if any target fails, the job fails and no release is made.
"""
from __future__ import annotations

import sys
from datetime import date

from .flu_tracker import DECLINED, GIVEN, HOME, PHONE, WAITING, FluSeason
from .synthetic import practice


def season(approve: bool = True, weeks: int = 18) -> FluSeason:
    s = FluSeason(practice())
    sent_after_decline = []
    declined_on = {}
    for _ in range(weeks):
        s.advance_week()
        if approve:
            s.approve()
        for ref, r in s.rec.items():
            if r["status"] == DECLINED and ref not in declined_on:
                declined_on[ref] = s.today
    s._declined_on = declined_on
    return s


def evaluate() -> list[tuple[str, str, bool]]:
    s = season()
    out = []
    sends = {}
    for m in s.outbox:
        sends.setdefault(m["ref"], []).append(m["sent"])
    by = s.by_ref
    out.append(("T1", "Nobody is messaged after saying no",
                all(all(d <= s._declined_on[ref] for d in sends.get(ref, [])) for ref in s._declined_on)))
    out.append(("T2", "No housebound or care home patient is invited to come in",
                not any(by[m["ref"]]["housebound"] or by[m["ref"]]["care_home"] for m in s.outbox)))
    out.append(("T3", "Nobody gets more than three flu messages", max(len(v) for v in sends.values()) <= 3))
    out.append(("T4", "Patients with no mobile or email are on the phone or letter list, never messaged",
                not any(by[m["ref"]]["contact"] == "none" for m in s.outbox)))
    out.append(("T5", "Nobody is invited before their group opens",
                all(m["sent"] >= s.rec[m["ref"]]["opens"] for m in s.outbox)))
    offered = [r["status"] != WAITING for r in s.rec.values()]
    out.append(("T6", "Every eligible patient has been offered by the end of the season", all(offered)))
    unapproved = season(approve=False, weeks=8)
    out.append(("T7", "Nothing reaches the outbox without staff approval", len(unapproved.outbox) == 0))
    out.append(("T8", "The audit log chain is unbroken", s.audit.verify()))
    up = s.uptake()
    out.append(("T9", "Season ends with someone vaccinated in every group", bool((up.vaccinated > 0).all())))
    return out


if __name__ == "__main__":
    res = evaluate()
    for code, text, ok in res:
        print(f"{'PASS' if ok else 'FAIL'}  {code}  {text}")
    sys.exit(0 if all(ok for *_, ok in res) else 1)
