"""Flu vaccine tracker (M2) on a simulated practice clock.

A real service would run every day. Free hosting goes to sleep, so the demo moves a practice clock
forward a week at a time and plays out everything that would have happened in that week.

The fixed reminder sequence (visible to staff, design section 3.1):
  day 0   invite, on the day the patient's group opens
  day 14  first reminder if not booked
  day 28  second reminder if still not booked
  day 42  no more messages: the patient moves to the "phone or letter" list
Anyone who replies NO is marked declined and is never messaged again this season. Housebound and care
home patients go straight to the home-visit list; patients with no mobile or email go straight to the
phone or letter list ("digital-first must not mean digital-only").

Nothing is ever sent. Each week's messages are drafts until a staff member approves them, and approved
messages go to an on-screen demo outbox only (hazard H7).
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, List

import pandas as pd

from .audit import AuditLog
from .flu_rules import COHORTS, SEASON, cohort_for

REMINDER_GAP = 14          # days between messages
MAX_MESSAGES = 3           # invite + two reminders, never more (hazard H4)
SEASON_START = date(2026, 8, 24)   # the Monday before the first groups open

# Statuses shown to staff, in plain English
WAITING, INVITED, REMINDED1, REMINDED2 = "waiting for group to open", "invited", "1st reminder sent", "2nd reminder sent"
BOOKED, GIVEN, DECLINED = "booked", "vaccinated", "declined"
PHONE, HOME = "phone or letter list", "home-visit list"
NEXT_KIND = {"invite": INVITED, "reminder 1": REMINDED1, "reminder 2": REMINDED2}


def message_text(p: dict, kind: str, group_key: str) -> str:
    """The plain-English text message. Short, no links, and always says how to opt out."""
    first = p["name"].split()[0]
    who = {"child_2_3": "your child", "child_risk": "your child"}.get(group_key, "you")
    lead = "Reminder: " if kind != "invite" else ""
    extra = " It is safe at any stage of pregnancy." if group_key == "pregnant" else ""
    return (f"{lead}Dear {first}, {who} can have a free NHS flu vaccine at the surgery this autumn.{extra} "
            "Please call the surgery or book online. If you do not want flu reminders this season, reply NO. "
            "[Demo message from GP-Sentinel: not sent]")


@dataclass
class Draft:
    ref: str
    kind: str        # invite, reminder 1, reminder 2
    text: str
    drafted_on: date


@dataclass
class FluSeason:
    patients: List[dict]
    seed: int = 7
    today: date = SEASON_START
    rec: Dict[str, dict] = field(default_factory=dict)
    pending: List[Draft] = field(default_factory=list)
    outbox: List[dict] = field(default_factory=list)
    audit: AuditLog = field(default_factory=AuditLog)

    def __post_init__(self):
        self.rng = random.Random(self.seed)
        self.by_ref = {p["nhs_ref"]: p for p in self.patients}
        for p in self.patients:
            c = cohort_for(p)
            if c:
                self.rec[p["nhs_ref"]] = dict(group=c.key, label=c.label, opens=c.opens, status=WAITING,
                                              messages=0, last_sent=None, booked_for=None, note="")
        self.audit.add(self.today, "system", "season loaded", f"{len(self.rec)} eligible patients; {SEASON['name']} table")

    # ------------------------------------------------------------------ the clock
    def advance_week(self) -> None:
        for _ in range(7):
            self.today += timedelta(days=1)
            self._day(self.today)

    def _day(self, d: date) -> None:
        drafted = {x.ref for x in self.pending}
        for ref, r in self.rec.items():
            p = self.by_ref[ref]
            st = r["status"]
            if st == WAITING and d >= r["opens"]:
                if p["care_home"] or p["housebound"]:
                    self._move(d, ref, HOME, "housebound or in a care home: vaccinate at home, do not invite in")
                elif p["contact"] == "none":
                    self._move(d, ref, PHONE, "no mobile or email on record")
                elif ref not in drafted:
                    self._draft(d, ref, "invite")
            elif st in (INVITED, REMINDED1, REMINDED2):
                self._patient_replies(d, ref, r, p)
                if r["status"] == st and ref not in drafted and (d - r["last_sent"]).days >= REMINDER_GAP:
                    if r["messages"] >= MAX_MESSAGES:
                        self._move(d, ref, PHONE, "not booked after two reminders")
                    else:
                        self._draft(d, ref, f"reminder {r['messages']}")
            elif st == BOOKED and d >= r["booked_for"]:
                self._move(d, ref, GIVEN, "given at the surgery clinic", actor="nurse")
            elif st in (PHONE, HOME) and r.get("visit_on") and d >= r["visit_on"]:
                # staff phone calls, letters and home visits, played out by the demo
                willing = p["keenness"] < (0.80 if p["age"] >= 65 else 0.50)
                if self.rng.random() < (0.85 if st == HOME else 0.6 if willing else 0.08):
                    self._move(d, ref, GIVEN, "given at home" if st == HOME else "booked by phone or letter and given", actor="nurse")
                r["visit_on"] = None

    def _patient_replies(self, d: date, ref: str, r: dict, p: dict) -> None:
        """How the invented patient reacts to a message (demo behaviour only, not a prediction)."""
        days = (d - r["last_sent"]).days
        if days > 6:
            return
        willing = p["keenness"] < (0.80 if p["age"] >= 65 else 0.50)   # roughly last season's pattern
        if self.rng.random() < (0.004 if willing else 0.020):
            r["status"] = DECLINED
            r["note"] = "replied NO: no more flu messages this season"
            self.audit.add(d, "patient (demo)", "declined", r["note"], ref)
        elif self.rng.random() < (0.22 if willing else 0.01):
            r["status"] = BOOKED
            r["booked_for"] = d + timedelta(days=self.rng.randint(3, 10))
            r["note"] = f"booked for {r['booked_for']:%d %b}"

    # ------------------------------------------------------------------ messages
    def _draft(self, d: date, ref: str, kind: str) -> None:
        r = self.rec[ref]
        assert r["status"] not in (DECLINED, HOME, GIVEN, BOOKED), "safety: never message these patients"
        self.pending.append(Draft(ref, kind, message_text(self.by_ref[ref], kind, r["group"]), d))

    def approve(self, by: str = "care coordinator") -> int:
        """A staff member approves this week's drafts. Only then do they reach the demo outbox."""
        n = 0
        for x in self.pending:
            r = self.rec[x.ref]
            if r["status"] in (DECLINED, BOOKED, GIVEN, HOME, PHONE):
                continue  # things changed since drafting (e.g. the patient booked): drop the draft
            r["messages"] += 1
            r["last_sent"] = self.today
            r["status"] = NEXT_KIND[x.kind]
            self.outbox.append(dict(sent=self.today, ref=x.ref, name=self.by_ref[x.ref]["name"], kind=x.kind, text=x.text))
            n += 1
        if n:
            self.audit.add(self.today, by, "approved message batch", f"{n} messages to the demo outbox (nothing really sent)")
        self.pending = []
        return n

    def _move(self, d: date, ref: str, status: str, note: str, actor: str = "system") -> None:
        r = self.rec[ref]
        r["status"], r["note"] = status, note
        if status in (PHONE, HOME):
            r["visit_on"] = d + timedelta(days=self.rng.randint(3, 21))
        self.audit.add(d, actor, f"moved to {status}", note, ref)

    def record_decline(self, ref: str, by: str = "receptionist") -> None:
        """Staff record a patient's 'no' (for example said on the phone)."""
        r = self.rec[ref]
        r["status"], r["note"] = DECLINED, "said no: no more flu messages this season"
        self.pending = [x for x in self.pending if x.ref != ref]
        self.audit.add(self.today, by, "declined", r["note"], ref)

    # ------------------------------------------------------------------ views
    def uptake(self) -> pd.DataFrame:
        rows = []
        for c in COHORTS:
            rs = [(ref, r) for ref, r in self.rec.items() if r["group"] == c.key]
            if not rs:
                continue
            n = len(rs)
            count = lambda s: sum(1 for _, r in rs if r["status"] == s)
            last = sum(1 for ref, _ in rs if self.by_ref[ref]["flu_last_season"])
            rows.append(dict(group=c.label, key=c.key, opens=c.opens, eligible=n, vaccinated=count(GIVEN),
                             booked=count(BOOKED), declined=count(DECLINED), phone_or_letter=count(PHONE),
                             home_visit=count(HOME), messaged=sum(1 for _, r in rs if r["status"] in (INVITED, REMINDED1, REMINDED2)),
                             waiting=count(WAITING), uptake=round(100 * count(GIVEN) / n, 1), last_season=round(100 * last / n, 1)))
        return pd.DataFrame(rows)

    def worklist(self, status: str) -> pd.DataFrame:
        rows = [dict(ref=ref, name=self.by_ref[ref]["name"], age=self.by_ref[ref]["age"], group=r["label"], reason=r["note"])
                for ref, r in self.rec.items() if r["status"] == status]
        return pd.DataFrame(rows, columns=["ref", "name", "age", "group", "reason"])

    def pending_frame(self) -> pd.DataFrame:
        return pd.DataFrame([dict(ref=x.ref, name=self.by_ref[x.ref]["name"], message=x.kind, text=x.text) for x in self.pending],
                            columns=["ref", "name", "message", "text"])

    def outbox_frame(self, last: int = 200) -> pd.DataFrame:
        return pd.DataFrame(self.outbox[-last:][::-1], columns=["sent", "ref", "name", "kind", "text"])
