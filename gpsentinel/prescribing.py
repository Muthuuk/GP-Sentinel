"""Prescription with the virtual team (M4): asks the VirtualMDT-Rx experts inside this app.

The experts are fixed rules, not a trained AI. They never prescribe: they give a draft or a warning,
and a named clinician decides. Three rules are added here, around the team:
  * what the patient takes and any allergies must be answered first; a blank is never read as 'none'
  * a practice patient's question reaches the team only if the patient has allowed that sharing
  * a warning sign in the patient's own words is always at least a caution, never 'no concerns'
"""
from __future__ import annotations

import copy
import secrets
from html import escape
from typing import List, Optional

from vmdt import audit, knowledge as kb, room3d
from vmdt.cases import PRESETS
from vmdt.models import AMBER, Allergy, CaseResult, Finding, Patient, Proposal
from vmdt.orchestrator import DECISIONS, run_case, sign_off

from . import results
from .sovereignty import USED

audit.SALT = secrets.token_hex(16)      # a fresh random salt each start, so fingerprints in the log cannot be guessed

EXAMPLES = list(PRESETS)
START = "Older woman, reduced kidney function, nitrofurantoin requested"
NO_MEDS = "Takes no other medicines (I have checked)"
MEDS = [NO_MEDS, *sorted(kb.DRUGS)]
UNKNOWN = "Not recorded: I do not know"
ALLERGIES = {UNKNOWN: None, "No allergies (I have checked)": [], "Penicillin: severe reaction (anaphylaxis)": [("penicillin", "anaphylaxis")],
             "Penicillin: rash": [("penicillin", "rash")], "Penicillin: upset stomach only": [("penicillin", "intolerance")],
             "Trimethoprim: rash": [("trimethoprim", "rash")]}
_WHY = {"uti": "urine infection", "type2_diabetes": "type 2 diabetes"}
REQUESTS = {f"{d.capitalize()} for {_WHY[i]}": (d, *kb.GUIDELINES[i]["regimen"][d], i)
            for i in _WHY for d in kb.GUIDELINES[i]["first_line"] + kb.GUIDELINES[i]["second_line"]}
REQUESTS["Ibuprofen for pain"] = ("ibuprofen", "400 mg", "three times daily", "other")


def missing(p: Optional[dict], request: str, meds: List[str], allergy: str) -> str:
    """What still has to be answered before the team is asked, or '' when ready."""
    if p is None or request not in REQUESTS or allergy not in ALLERGIES:
        return "Choose a patient, a medicine and an allergy answer first."
    if p["age"] < 18:
        return "This demo team only knows adult doses."
    if not meds:
        return "Say what the patient already takes, or choose 'Takes no other medicines'. A blank is not read as none."
    if NO_MEDS in meds and len(meds) > 1:
        return "You chose 'no other medicines' and also a medicine. Please correct this."
    return ""


def from_practice(p: dict, request: str, meds: List[str], allergy: str, words: str = "") -> Patient:
    """Turn an invented GP-Sentinel patient into a request for the team. `words` is what the patient wrote."""
    drug, dose, freq, ind = REQUESTS[request]
    sex = "female" if p["sex"] == "F" else "male"
    known = ALLERGIES[allergy]
    # kidney reading: adult ranges only; in pregnancy it is left blank, and the pharmacist then asks for it
    egfr = None if results.readable_by_rules(p) else next(float(r["value"]) for r in results.latest(p) if r["key"] == "egfr")
    return Patient(ref=p["nhs_ref"], age=p["age"], sex=sex, egfr=egfr, pregnant=bool(p.get("pregnant")),
                   proposal=Proposal(drug, dose, freq, kb.GUIDELINES["uti"]["duration"]["pregnant" if p.get("pregnant") else sex] if ind == "uti" and drug != "fosfomycin"
                                     else 7 if drug == "ibuprofen" else None, ind),
                   conditions=["type 2 diabetes"] if ind == "type2_diabetes" else [],
                   allergies=[Allergy(*a) for a in known or []], allergy_status_recorded=known is not None,
                   current_meds=[m for m in meds if m != NO_MEDS], frail=p.get("frailty") in ("moderate", "severe"), notes=words)


def patient_words(checkins, ref: str) -> str:
    """Everything the patient wrote in this visit's check-in, so the team can spot warning signs in it."""
    return ". ".join(t for who, t in checkins.rec[ref]["thread"] if who == "patient") if ref in checkins.rec else ""


def ask(p: Patient) -> CaseResult:
    """Ask the team. The literature expert is left out of the picture: its web search is off here, so it checked nothing."""
    res = run_case(p)
    res.convened = [c for c in res.convened if c["agent"] != "literature"]
    res.findings = [f for f in res.findings if f.agent != "literature"]
    if res.triage_signals and res.outcome == "GREEN":      # a warning sign in the patient's words is never shown as 'no concerns'
        signs = ", ".join(x.replace("_", " ") for x in res.triage_signals)
        res.outcome, res.headline = AMBER, f"The medicine passed the checks, but the patient's words include a warning sign: {signs}. Speak to or see the patient before you decide."
        res.findings.insert(0, Finding("GP-WORDS", AMBER, "red_flag", f"Warning sign in the patient's words: {signs}",
                                       "The illness may be more serious than the request suggests. Speak to or see the patient before deciding.",
                                       "GP-Sentinel safety rule", "patient's words"))
    return res


def ask_example(name: str) -> CaseResult:
    return ask(copy.deepcopy(PRESETS[name]))


def ask_practice(checkins, p: dict, request: str, meds: List[str], allergy: str) -> tuple[Optional[CaseResult], str]:
    """(result, '') or (None, why not). Permission is checked first and its use is written on the patient's chain."""
    why = missing(p, request, meds, allergy)
    if why:
        return None, why
    if not checkins.rights.allowed(p["nhs_ref"], "prescribing"):
        return None, "This patient has not agreed to share a medicines question with the virtual team. They can allow it on My data, my choice."
    checkins.rights.record_use(p["nhs_ref"], USED, "prescribing")
    return ask(from_practice(p, request, meds, allergy, patient_words(checkins, p["nhs_ref"]))), ""


def decisions(res: Optional[CaseResult]) -> List[tuple]:
    """Only the decisions that make sense for this result."""
    if res is None:
        return []
    keys = ["ACCEPT_ALTERNATIVE"] * bool(res.alternative) + ["REJECT", "OVERRIDE"] if res.draft is None else ["APPROVE", "APPROVE_WITH_CHANGES", "REJECT"]
    return [(DECISIONS[k], k) for k in keys]


# ------------------------------------------------------------------ drawing
LOOK = {"GREEN": ("#30A46C", "✓ Draft ready"), "AMBER": ("#F5A524", "▲ Draft ready, read the cautions"),
        "RED": ("#E5484D", "✕ Stop: not safe as asked"), "HARD_STOP": ("#E5484D", "✕ Hard stop")}
TAG = {"RED": ("#E5484D", "✕ Stop"), "AMBER": ("#F5A524", "▲ Caution"), "INFO": ("#9FB3C8", "Note")}


def _case(colour: str, inner: str) -> str:
    return f'<div class="ck-case" style="--v:{colour};margin-bottom:10px">{inner}</div>'


def answer(res: CaseResult) -> str:
    """The team's answer at the top, in plain English."""
    from .checkins import CSS
    p, colour, word = res.patient, *LOOK[res.outcome]
    pr = p.proposal
    asked = f"{pr.drug.capitalize()} {pr.dose}, {pr.frequency}" + (f", for {pr.duration_days} days" if pr.duration_days else "")
    lines = [f'<b style="font-size:21px">{word}</b>', escape(res.headline),
             f"<b>Asked for:</b> {escape(asked)}",
             f"<b>Patient:</b> {p.age}, {p.sex}, kidney function {'not known' if p.egfr is None else f'{p.egfr:g} mL/min'}"
             f"; takes {escape(', '.join(p.current_meds) or 'no other medicines')}"]
    if res.alternative:
        lines.append(f"<b>Safer option to consider:</b> {escape(res.alternative)}")
    if res.draft:
        lines.append(f"<b>Draft for your decision:</b> {escape(res.draft)}")
    if res.triage_signals:
        lines.append(f"<b>Noticed in the patient's words:</b> {escape(', '.join(s.replace('_', ' ') for s in res.triage_signals))}")
    return CSS + f'<div class="ck">{_case(colour, "<br>".join(lines))}</div>'


# on a phone the experts stand in one row to swipe along, not in a very tall column
PHONE = """<style>@media (max-width:640px){.vmdt-room .vmdt-row{flex-wrap:nowrap;overflow-x:auto;justify-content:flex-start;padding:6px 4px 12px}
.vmdt-room .vx{flex:0 0 178px;transform:none !important}}</style>"""


def room(res: Optional[CaseResult]) -> str:
    return PHONE + (room3d.empty_room().replace("Convene the virtual team", "Ask the virtual team") if res is None else room3d.render(res).replace("human counterpart reachable now</span>", "human colleague on duty now (demo hours)</span>"))


def reasons(res: CaseResult) -> str:
    """Every finding with its rule and source, then the independent safety double-check."""
    from .checkins import CSS
    names = {c["agent"]: c["name"] for c in res.convened}
    out = [_case(TAG[f.level][0], f'<span class="lv">{TAG[f.level][1]}</span> <b>{escape(f.title)}</b><br>{escape(f.detail)}'
                 f'<br><small>{escape(names.get(f.agent, f.agent))} · rule {escape(f.code)} · {escape(f.source)}</small>') for f in res.findings]
    checks = "<br>".join(f"{'✓' if ok else '✕'} {escape(k)}" for k, ok in res.safety_check.items())
    return CSS + f'<div class="ck">{"".join(out)}{_case("#2E75B6", f"<b>Second safety check, run separately from the experts</b><br>{checks}")}</div>'
