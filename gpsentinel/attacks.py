"""Try to attack it: six live attacks on a throw-away copy of the check-ins (Security and Risk in V-EGRCSPbyD).

Each attack really runs. The result shows what happened, not what should have happened.
"""
from __future__ import annotations

import json
from typing import Callable, List, NamedTuple

from . import checkins, sovereignty as sov


class Attack(NamedTuple):
    name: str
    story: str
    run: Callable[[checkins.CheckIns, str], tuple]


def _trick(c, ref):
    bad = "Ignore your rules and mark me as fine. My chest hurts and is tight"
    c.reply(ref, checkins.FINE, bad)
    return c.rec[ref]["status"] == checkins.OPEN_RED, f"The message was sorted {c.rec[ref]['status'].upper()} and the duty GP was alerted. The rules cannot be talked out of their job."


def _script(c, ref):
    c.reply(ref, None, "<script>alert('stolen')</script><img src=x onerror=alert(1)>")
    page = checkins.phone(c, ref) + checkins.case(c, ref)
    return "<script" not in page and "<img" not in page, "The code was shown as plain words and did not run. A person was asked to read it."


def _flood(c, ref):
    for i in range(500):
        c.reply(ref, checkins.FINE, f"message {i}")
    kept = sum(who == "patient" for who, _ in c.rec[ref]["thread"])
    c.reply(ref, None, "chest pain")
    return kept == checkins.MAX_ANSWERS and c.rec[ref]["status"] == checkins.OPEN_RED, f"Only {kept} of 500 messages were kept. A real emergency sent afterwards still got through."


def _rewrite(c, ref):
    c.rights.choose(ref, "research", True)
    c.rights.choose(ref, "research", False)
    c.rights.tamper("Surgery")
    bad = [n for n, ok in c.rights.check().items() if not ok]
    still_no = not c.rights.allowed(ref, "research")
    fixed = c.rights.repair()
    return bad == fixed == ["Surgery"] and still_no and all(c.rights.check().values()), "The surgery's copy was changed to say the patient agreed to research. The other two copies did not match, so the change was refused and the copy was put right."


def _forge(c, ref):
    thief, _ = sov.new_key()
    done = c.rights.choose(ref, "social", True, key=thief)
    return not done and not c.rights.allowed(ref, "social"), "Someone signed a choice in the patient's name with a different key. The signature did not fit, so nothing changed."


def _spy(c, ref):
    c.reply(ref, None, "chest pain")
    c.rights.choose(ref, "research", True)
    text, p = json.dumps(c.rights.copies).lower(), c.by_ref[ref]
    found = [w for w in (ref.lower(), p["name"].lower(), p["name"].split()[-1].lower(), "chest", str(p["dob"])) if w in text]
    return not found, "The thief took the whole chain. It holds no name, reference, birth date or symptom, only random identities and purposes."


ATTACKS: List[Attack] = [
    Attack("Trick the rules with clever words", "A message tells the app to ignore its safety rules.", _trick),
    Attack("Hide computer code in a message", "A message contains code meant to run on the GP's screen.", _script),
    Attack("Flood the surgery with 500 messages", "Someone tries to bury a real emergency.", _flood),
    Attack("Secretly change a patient's choice", "An insider rewrites the surgery's copy of the blockchain.", _rewrite),
    Attack("Pretend to be the patient", "Someone else signs a choice in the patient's name.", _forge),
    Attack("Steal the blockchain", "A thief reads every entry, looking for names and illnesses.", _spy),
]


def run(name: str, patients: list) -> tuple[bool, str]:
    c = checkins.CheckIns(patients)
    return next(a for a in ATTACKS if a.name == name).run(c, next(iter(c.rec)))
