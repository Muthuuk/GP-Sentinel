"""M10: GP-Sentinel judged by the author's own trust model, V-EGRCSPbyD.

The safeguards, their weights and the scoring rule are those of Trust-Sentinel (data/trust_model.json is
taken from its knowledge base), so the app does not mark its own homework with softer questions:
  score of a dimension = weight of safeguards in place / weight of all that apply, out of 100
  75 or more High, 50 to 74 Developing, below 50 Low
A safeguard counts only when there is evidence that anyone can check: a named test, or a named part of the app.
Anything partly done counts as a gap. The app is judged as if real patients used it, so every safeguard applies.
"""
from __future__ import annotations

import json
from html import escape
from pathlib import Path

import pandas as pd

MODEL = json.loads((Path(__file__).resolve().parent.parent / "data" / "trust_model.json").read_text(encoding="utf-8"))
MET, GAP = "in place", "gap"
# id: (status, evidence or what is missing). Evidence that starts with "test_" is checked by tests/test_trace.py.
ASSESSMENT = {
    "valInternal": (GAP, "The rules pass their own tests, but not yet a separate set written by someone else"),
    "valExternal": (GAP, "Not tried outside this project"),
    "valClinical": (GAP, "No GP has evaluated it yet"),
    "monitor": (GAP, "No monitoring after release"),
    "bias": (GAP, "Not yet checked by age, sex, ethnicity or first language; the wording rules read English only"),
    "explain": (MET, "test_checkin_red_words"),
    "humanSignoff": (GAP, "Only staff can close a case, but there are no named log-ins, so nobody truly signs"),
    "patientVoice": (GAP, "No patient has helped to design or test it"),
    "eqia": (GAP, "No equality impact assessment"),
    "access": (GAP, "Plain words, shapes and large buttons are in place; other languages and a screen-reader check are not"),
    "optOut": (MET, "test_choice_is_enforced"),
    "coi": (GAP, "No statement of interests and funding in the app"),
    "green": (GAP, "Energy use not measured"),
    "owner": (GAP, "No named clinical safety officer"),
    "modelCard": (MET, "About and governance page: purpose, hazards, rules, sources and limits"),
    "versioning": (MET, "GitHub releases, each with its own Zenodo DOI"),
    "training": (GAP, "The guided tour is out of date and there is no training for staff"),
    "feedback": (GAP, "No feedback form inside this app yet"),
    "safetyCase": (GAP, "There is a hazard list, but no full clinical safety case"),
    "hardRules": (MET, "test_checkin_never_lowers"),
    "uncertainty": (MET, "test_checkin_never_lowers"),
    "fallback": (GAP, "No written plan for when the app is down"),
    "lifecycle": (GAP, "No planned dates for updates and retirement"),
    "dpia": (GAP, "No data protection impact assessment; essential before any real patient"),
    "regClass": (GAP, "Medical device status not formally decided"),
    "consent": (MET, "The notice before the app opens, and My data, my choice"),
    "supplier": (GAP, "No full list of software parts"),
    "auth": (GAP, "No log-in: this is an open demo"),
    "roles": (GAP, "The patient and surgery screens are open to every visitor"),
    "https": (MET, "Render serves the site only over an encrypted connection (https)"),
    "patching": (GAP, "No 14-day update routine"),
    "inputCheck": (MET, "test_attacks_are_stopped"),
    "rateLimit": (MET, "test_flood_never_blocks_an_emergency"),
    "pentest": (GAP, "No independent security test"),
    "auditLog": (MET, "test_consent_chain_detects_tampering"),
    "incidentPlan": (GAP, "No incident plan"),
    "backups": (GAP, "Nothing is stored in the demo; tested backups are needed for real use"),
    "minimise": (MET, "test_chain_holds_nothing_personal"),
    "encryptRest": (GAP, "Nothing is stored in the demo; needed for real use"),
    "retention": (MET, "Everything disappears when the visit ends"),
    "pseudo": (MET, "test_synthetic_only"),
    "privacyNotice": (MET, "Privacy notice on the My data, my choice page"),
    "rights": (MET, "test_forget_me"),
    "sharing": (GAP, "Nothing leaves the demo; agreements are needed for real use"),
    "transfers": (GAP, "Hosting country and safeguards not yet checked for real use"),
    "deidTest": (GAP, "Not tested; needed before any research use of real answers"),
}


def band(score: float) -> tuple[str, str]:
    return ("#30A46C", "✓ High") if score >= 75 else ("#F5A524", "▲ Developing") if score >= 50 else ("#E5484D", "■ Low")


def scores() -> tuple[int, list[dict]]:
    out, got_all, max_all = [], 0, 0
    for d, name in MODEL["dimensions"].items():
        cs = [c for c in MODEL["controls"] if c["dim"] == d]
        got, top = sum(c["w"] for c in cs if ASSESSMENT[c["id"]][0] == MET), sum(c["w"] for c in cs)
        got_all, max_all = got_all + got, max_all + top
        out.append(dict(key=d, name=name, score=round(100 * got / top), met=sum(ASSESSMENT[c["id"]][0] == MET for c in cs), of=len(cs)))
    return round(100 * got_all / max_all), out


def essential_gaps() -> list[dict]:
    return [c for c in MODEL["controls"] if c["w"] == 3 and ASSESSMENT[c["id"]][0] == GAP]


def score_card() -> str:
    from .trends import CSS
    total, dims = scores()
    colour, word = band(total)
    rows = "".join(f'<div class="tr-bar" style="grid-template-columns:96px 1fr 48px"><span>{d["name"]}</span><span><b style="width:{max(d["score"], 1)}%;background:{band(d["score"])[0]}"></b></span>'
                   f'<span>{d["score"]} {band(d["score"])[1][0]}</span></div>' for d in dims)
    gaps = "".join(f"<li>{escape(c['text'])}</li>" for c in essential_gaps())
    return CSS + (f'<div class="hr-sum" style="--v:{colour}"><b style="font-size:21px">Trust score {total} out of 100: {word}</b>'
                  f'<p style="margin:4px 0 8px">Good enough to demonstrate and study. <b>Not ready for real patients.</b></p>{rows}<p style="font-size:14px">■ Low: under 50 · ▲ Developing: 50 to 74 · ✓ High: 75 or more</p></div>'
                  f'<div class="hr-sum" style="--v:#E5484D;margin-top:14px"><b>{len(essential_gaps())} essential safeguards still missing</b><ul>{gaps}</ul></div>')


def table() -> pd.DataFrame:
    order = {GAP: 0, MET: 1}
    rows = [(MODEL["dimensions"][c["dim"]], c["text"], {3: "essential", 2: "important", 1: "good practice"}[c["w"]], *ASSESSMENT[c["id"]])
            for c in sorted(MODEL["controls"], key=lambda c: (list(MODEL["dimensions"]).index(c["dim"]), order[ASSESSMENT[c["id"]][0]], -c["w"]))]
    return pd.DataFrame(rows, columns=["dimension", "safeguard", "weight", "status", "evidence, or what is missing"])


# The trust model applied to every part of the app: what protects the patient there, and the test behind it.
EVERYWHERE = pd.DataFrame([
    ("Validation", "Edges of every range tested", "Season rules tested on examples", "Emergency words and 'no' tested", "Figures checked against their own counts", "52 example cases with a known right answer"),
    ("Ethics", "No colours for children or pregnant patients", "A 'no' is final", "The patient chooses; nobody is left out for having no phone", "Says a higher figure is not worse care", "The team advises; it never prescribes"),
    ("Governance", "Sign-off warning shown", "Staff approve every batch", "Only staff close a case, with a reason", "Source and date on every figure", "A named clinician decides; an override needs a reason"),
    ("Risk", "Red results need prompt review", "At most two reminders", "Unknown words go to a person", "Warns when weekly figures are old", "A second safety check runs separately"),
    ("Compliance", "Not a medical device notice", "Dated national rules", "Notice and choice before sharing", "Open Government Licence shown", "Every reason shows its rule and source"),
    ("Security", "Input checked; pictures come from this app only", "Audit log that shows changes", "Signed blockchain record; flood limit", "Outside data checked before use", "Runs inside this app; nothing goes on the internet"),
    ("Privacy", "Invented patients", "Home visits kept off messages", "No names or health details on the chain", "Whole populations only", "Asked only if the patient allowed it"),
], columns=["trust dimension", "Health results", "Flu tracker", "Check-ins", "Health trends", "Prescription"])
