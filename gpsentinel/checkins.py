"""M3: two-way check-ins between a vulnerable patient and the surgery.

The patient answers a short message. Fixed, visible rules sort the answer straight away:
  RED    may be an emergency: the patient is told at once to call 999, and the duty GP is alerted
  AMBER  a person at the surgery phones the same day
  GREEN  no action needed
Design choices for safety (hazards H1 to H3 and H13):
  * this version uses rules only, no AI; any words the rules do not know go to AMBER, never GREEN
  * the written words can make an answer more urgent than the button pressed, never less
  * a later "I am fine" never clears an open RED or AMBER; only a named action by staff does
  * "could not reach the patient" keeps the case open
Everything is a demo on invented patients. Nothing is sent to anyone and nothing is stored.
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from datetime import date
from html import escape
from typing import Dict, List

import pandas as pd

from .audit import AuditLog
from . import sovereignty as sov
from .registers import TIER_RHYTHM, vulnerable_tier, why_vulnerable

RULES_CHECKED_BY = None        # name of the clinician who has signed off the wording rules
GREEN, AMBER, RED = 0, 1, 2
FINE, HELP, CALL = "🙂  I am fine", "🤝  I need some help", "📞  Please call me"
CHOICES = [FINE, HELP, CALL]

# ------------------------------------------------------------------ the wording rules
CANT = r"(?:cant|cannot|can not|unable to|not able to|couldnt|could not)"
RED_RULES = [      # (what staff see, pattern on simplified text)
    ("chest pain", r"chest (?:pain|pains|ache|tightness|pressure)|(?:pain|pains|tightness|pressure|tight) (?:in|on|across) (?:my |the )?chest|(?:tight|crushing) chest|chest (?:is |feels |really |so |very )*(?:tight|hurts|hurting|heavy|sore|painful)|heart attack"),
    ("trouble breathing", CANT + r" (?:\w+ )?(?:breathe|breath|brethe|catch my breath|get my breath)|(?:struggling|struggle|hard|difficult|difficulty|trouble|problems?) (?:to |with |in )?(?:my )?(?:breathe|breathing|breath)|(?:short|shortness) of breath|out of breath|breathless\w*|gasping|(?:lips|face) (?:are |is |gone |turning )*blue"),
    ("fallen and cannot get up", r"(?:fell|fallen|fall|floor)\b.*\b" + CANT + r" (?:\w+ )?(?:get|stand|move)|" + CANT + r" (?:\w+ )?(?:get up|stand).*\b(?:fell|fallen|fall|floor)|(?:on|lying on|stuck on) (?:the )?(?:\w+ )?floor"),
    ("signs of a stroke", r"stroke|(?:face|mouth) (?:is |has |has gone |gone |looks )*(?:droop\w*|dropped|numb|lopsided)|slurr\w*|" + CANT + r" (?:\w+ )?(?:lift|move|feel|raise) (?:my |an |one )?(?:\w+ )?(?:arm|leg|side|face)|(?:arm|leg|side) (?:is |has |gone |has gone |suddenly )*(?:numb|weak|dead)"),
    ("heavy bleeding", r"bleeding (?:\w+ )?(?:a lot|heavily|badly|everywhere)|(?:heavy|bad|severe) bleeding|(?:wont|will not|doesnt|not) stop(?:ped)? bleeding|bleeding (?:wont|will not|doesnt|has not|hasnt) stop\w*|(?:cough\w*|vomit\w*|throw\w*|threw|sick|bring\w*)(?: up| with)? (?:\w+ )?blood|lots of blood"),
    ("passed out or a fit", r"passed out|blacked out|unconscious|collapsed|seizure|having a fit|had a fit|not waking|wont wake"),
    ("choking or a bad allergic reaction", r"chok\w+|(?:face|tongue|lips|throat) (?:is |are |has |have |all |really |very )*(?:swollen|swelling|closing|swelled)|swollen (?:face|tongue|lips|throat)"),
    ("may have taken too much medicine", r"overdose\w*|(?:took|taken|had) (?:\w+ )?(?:too many|too much|all my) (?:\w+ )?(?:tablets?|pills?|medicines?|medication|insulin|painkillers?)"),
]
CRISIS_RULE = ("may be thinking of ending their life or hurting themselves",
               r"suicid\w*|kill (?:myself|my self)|end (?:my life|it all)|take my (?:own )?life|(?:dont|do not) want to (?:live|be here|wake up|carry on|go on)|want to die|wish i was dead|better off (?:dead|without me)|(?:hurt|hurting|harm|harming|cut|cutting) (?:myself|my self)|self harm\w*|no (?:point|reason) (?:in |to )?(?:living|live|going on)")
AMBER_RULES = [
    ("a fall", r"fell|fallen|fall|falls|tripped"), ("dizzy or faint", r"dizz\w*|faint\w*|light ?headed|wobbly|unsteady"),
    ("pain", r"pains?|hurts?|hurting|sore|ache\w*|aching"), ("feeling worse or unwell", r"worse|unwell|poorly|ill|rough|terrible|awful|not (?:good|well|great|right|so good)|no better|weak|tired|exhausted"),
    ("temperature or infection", r"temperature|fever|shiver\w*|infect\w*|cough\w*"), ("being sick or stomach upset", r"sick|vomit\w*|diarrh\w*|throwing up"),
    ("not eating or drinking", r"(?:not|cant|havent|stopped|barely|hardly) (?:\w+ )?(?:eat|eating|eaten|drink|drinking|drunk)|no appetite|no food|out of food|hungry"),
    ("confused or forgetful", r"confus\w*|muddled|forget\w*|forgot"),
    ("a medicine question", r"tablets?|pills?|medicines?|medication|prescription|inhaler|insulin|side effects?"),
    ("cold home or money worries", r"cold|heating|boiler|freezing|electric\w*|gas|money|afford|bills?"),
    ("lonely, low or worried", r"lonely|alone|sad|low|depress\w*|anxious|anxiety|worried|worry|scared|frightened|upset|crying"),
    ("asks for help or a call", r"help|call me|phone me|ring me|see someone|doctor|nurse|gp|appointment|visit|shopping|lift"),
]
# "no chest pain", "I have not had any chest pain": only these small words may sit between the "no" and the symptom.
# "not good, chest pain" and "no better chest pain" therefore still count as chest pain.
NEGATED = re.compile(r"\b(?:no|not|never|without|dont|havent|hasnt|isnt|arent|didnt|nor)(?: (?:any|a|an|the|had|have|has|got|getting|having|feel|feeling|more|of|or|nor|and|in|my|with|signs?|symptoms?))*\s*$")
PLAIN_OK = set("i im am feel feeling fine ok okay good great well very really all is are thanks thank you ta yes today much better doing just everything lovely alright right happy and so for asking bless a bit the same as usual".split())
OK_PHRASES = re.compile(r"\bno (?:problems?|worries|change|changes|concerns|complaints)\b|\bnot (?:too |so |very )?bad\b|\bcant complain\b")


def simplify(text: str) -> str:
    text = text.lower().replace("’", "'").replace("'", "")
    # anything the English rules cannot read (other alphabets, emoji, symbols) becomes "unread", which goes to a person
    text = re.sub(r"[-_/()\"“”]+", " ", text)
    return re.sub(r"[^a-z0-9.,;:!?\n\r\t ]+", " unread ", text)


def _hits(rules, clause: str) -> tuple[list[str], str]:
    """Names of the rules that match and are not negated, and the clause with every match blanked out."""
    names, rest = [], clause
    for name, pattern in rules:
        for m in re.finditer(r"\b(?:" + pattern + r")\b", clause):
            before = clause[:m.start()]
            for _, other in RED_RULES + AMBER_RULES:       # "no chest pain or dizziness": skip back over the first symptom
                before = re.sub(r"\b(?:" + other + r")\b(?= (?:or|nor|and)\s*$)", " any ", before)
            if NEGATED.search(re.sub(r"\s+", " ", before)):
                rest = rest.replace(m.group(0), " ")
                rest = re.sub(r"\b(?:no|not|never|without|dont|havent|nor|or|any|have|had|got)\b", " ", rest)
            elif name not in names:
                names.append(name)
    return names, rest


def triage(choice: str | None, text: str) -> dict:
    """Level, plain reasons for staff, and whether the reply needs the mental health wording."""
    simple = re.sub(r" +", " ", simplify(text or "")).strip()
    red, amber, unknown = [], [], False
    crisis = bool(re.search(CRISIS_RULE[1], simple))        # never negated away: a person must always look
    for clause in re.split(r"[.,;:!?\n]+|\bbut\b|\bthough\b", simple):
        clause = clause.strip()
        if not clause:
            continue
        r, rest = _hits(RED_RULES, clause)
        a, rest = _hits(AMBER_RULES, rest) if not r else ([], rest)
        red += [x for x in r if x not in red]
        amber += [x for x in a if x not in amber]
        left = set(OK_PHRASES.sub(" ", rest).split()) - PLAIN_OK
        if not r and not a and left:
            unknown = True
    if crisis:
        return dict(level=RED, crisis=True, why=[CRISIS_RULE[0]] + red)
    if red:
        return dict(level=RED, crisis=False, why=red)
    if choice == HELP:
        amber.append("pressed: I need some help")
    elif choice == CALL:
        amber.append("pressed: please call me")
    if unknown:
        amber.append("wrote something the rules do not know, so a person should read it")
    if choice is None and not simple:
        amber.append("empty answer")
    return dict(level=AMBER if amber else GREEN, crisis=False, why=amber or ["says they are fine"])


AUTO = {
    "red": "⚠️ This may be an emergency. CALL 999 NOW, or ask someone near you to call. Do not wait for the surgery. "
           "We have also alerted the duty GP.",
    "crisis": "Thank you for telling us. You matter, and help is there right now. If your life is in danger, call 999. "
              "If not, call 111 and choose the mental health option, day or night. If you can, stay with someone you trust. "
              "We have also alerted the duty GP.",
    "amber": "Thank you. Someone from the surgery will phone you today. If you feel worse or the surgery is closed, call 111. "
             "In an emergency, call 999.",
    "green": "Thank you, we are glad you are all right. We will check in again next time. You can write to us here if anything changes.",
}

TO_SEND, WAITING, NO_REPLY, NO_CONTACT, OPEN_RED, OPEN_AMBER, FINE_OK, CLOSED = (
    "to send", "waiting for a reply", "no reply", "no mobile or email", "red", "amber", "fine", "closed")
TODO = [OPEN_RED, OPEN_AMBER, NO_REPLY, NO_CONTACT]
BADGE = {OPEN_RED: ("#E5484D", "■ RED: act now"), OPEN_AMBER: ("#F5A524", "▲ AMBER: phone today"), NO_REPLY: ("#9FB3C8", "○ No reply: phone"),
         NO_CONTACT: ("#9FB3C8", "○ No mobile or email: phone")}
MAX_ANSWERS = 30        # per patient and visit; an emergency is always let through
NOT_REACHED = "Could not reach the patient: keep open"
OUTCOMES = ["Spoke to the patient: safe and well", "Spoke to the patient: appointment booked", "Home visit arranged",
            "999 ambulance called", "Medicines question: sent to VirtualMDT-Rx", "Passed to social care or a charity", NOT_REACHED]

# What the other invented patients say when the demo plays their replies.
NEEDS_CONSENT = {OUTCOMES[4]: "prescribing", OUTCOMES[5]: "social"}
DEMO_REPLIES = [(FINE, ""), (FINE, "All good thank you"), (FINE, "No problems, thanks"), (FINE, "Not too bad thanks"), (FINE, "no chest pain, feeling fine"),
                (HELP, "I have nearly run out of my tablets"), (CALL, ""), (HELP, "The heating is broken and I am cold"),
                (FINE, "Fine but a bit dizzy when I stand up"), (HELP, "I feel lonely since my sister moved"), (FINE, "fell in the kitchen and cant get up")]
DEMO_WEIGHTS = [30, 14, 10, 8, 6, 6, 6, 4, 5, 5, 1]


@dataclass
class CheckIns:
    patients: List[dict]
    today: date = field(default_factory=date.today)
    seed: int = 11
    rec: Dict[str, dict] = field(default_factory=dict)
    audit: AuditLog = field(default_factory=AuditLog)
    rights: sov.ConsentChain = field(default_factory=sov.ConsentChain)

    def __post_init__(self):
        self.rng = random.Random(self.seed)
        self.by_ref = {p["nhs_ref"]: p for p in self.patients}
        for p in self.patients:
            t = vulnerable_tier(p)
            if t:
                self.rec[p["nhs_ref"]] = dict(tier=t, status=TO_SEND, why=[], crisis=False, thread=[], order=0)
        self._n = 0
        self.audit.add(self.today, "system", "check-in list loaded", f"{len(self.rec)} vulnerable patients")

    # -------------------------------------------------------------- surgery: send
    def message(self, ref: str) -> str:
        return (f"Hello {self.by_ref[ref]['name'].split()[0]}, this is your GP surgery. How are you today? Press a button or write to us. "
                "This is not for emergencies: if you have one, call 999.")

    def send(self, by: str = "care coordinator") -> int:
        """Nothing goes out until a member of staff presses the button (hazard H7)."""
        n = 0
        for ref, r in self.rec.items():
            if r["status"] != TO_SEND:
                continue
            if self.by_ref[ref]["contact"] == "none":
                r["status"], r["why"] = NO_CONTACT, ["no mobile or email on record"]
            elif not self.rights.allowed(ref, "checkins"):       # opting out of messages never means opting out of care
                r["status"], r["why"] = NO_CONTACT, ["chose phone calls instead of messages"]
            else:
                r["status"] = WAITING
                r["thread"].append(("surgery", self.message(ref)))
                n += 1
        if n:
            self.audit.add(self.today, by, "approved check-in messages", f"{n} messages (demo: nothing really sent)")
        return n

    # -------------------------------------------------------------- patient: answer
    def reply(self, ref: str, choice: str | None, text: str = "") -> dict:
        r, text = self.rec[ref], (text or "").strip()[:500]
        t = triage(choice, text)
        if t["level"] < RED and sum(who == "patient" for who, _ in r["thread"]) >= MAX_ANSWERS:
            r["limited"] = True
            return t | dict(limited=True)
        said = " ".join(x for x in (choice, f"“{text}”" if text else "") if x) or "(empty)"
        r["thread"].append(("patient", said))
        was = {OPEN_RED: RED, OPEN_AMBER: AMBER}.get(r["status"], GREEN)
        r["crisis"] = r["crisis"] or t["crisis"]
        if t["level"] >= was:
            r["status"] = {RED: OPEN_RED, AMBER: OPEN_AMBER, GREEN: FINE_OK}[t["level"]]
        if t["level"] > GREEN:
            r["why"] = (r["why"] if was > GREEN else []) + [w for w in t["why"] if was == GREEN or w not in r["why"]]
        elif was > GREEN:
            r["why"] = r["why"] + ["later wrote that they are fine: still needs a person to check"]
        self._n += 1
        r["order"] = self._n
        key = "crisis" if t["crisis"] else {RED: "red", AMBER: "amber", GREEN: "green"}[t["level"]]
        if t["level"] == GREEN and was > GREEN:
            key = "red" if was == RED and not r["crisis"] else "crisis" if was == RED else "amber"
        r["thread"].append(("auto", AUTO[key]))
        self.audit.add(self.today, "patient (demo)", f"reply sorted {['green', 'amber', 'red'][t['level']]}", "; ".join(t["why"]), ref)
        if t["level"] == RED:
            self.audit.add(self.today, "system", "duty GP alerted", "red reply", ref)
            if not self.rights.record_use(ref, sov.EMERGENCY, "emergency"):      # the reply above has already gone out
                self.audit.add(self.today, "system", "consent chain not updated", "emergency use kept in this log instead", ref)
        return t

    # -------------------------------------------------------------- surgery: act
    def write(self, ref: str, text: str, by: str = "GP") -> bool:
        text = (text or "").strip()[:500]
        if not text:
            return False
        self.rec[ref]["thread"].append(("surgery", text))
        self.audit.add(self.today, by, "wrote to the patient", "demo: nothing really sent", ref)
        self.opened(ref)
        return True

    def opened(self, ref: str) -> None:
        """The patient can see every time the surgery opens their record."""
        self.rights.record_use(ref, sov.LOOKED)

    def needs_permission(self, ref: str, outcome: str | None) -> str | None:
        """The purpose the patient has not allowed yet, or None. Sharing outside the surgery waits for their yes."""
        purpose = NEEDS_CONSENT.get(outcome or "")
        return purpose if purpose and not self.rights.allowed(ref, purpose) else None

    def forget(self, ref: str) -> bool:
        """Delete this patient's messages and key. Refused while a reply still needs a person: safety first."""
        if self.rec[ref]["status"] in (OPEN_RED, OPEN_AMBER):
            return False
        self.rec[ref].update(status=NO_CONTACT, why=["asked for their check-in data to be deleted: phone instead"], thread=[], crisis=False)
        self.rights.forget(ref)
        self.audit.add(self.today, "patient (demo)", "asked to be forgotten", "messages and key deleted", ref)
        return True

    def close(self, ref: str, outcome: str, by: str = "GP") -> bool:
        """Close a case with a recorded outcome. Returns False when it must stay open."""
        r = self.rec[ref]
        if outcome not in OUTCOMES or r["status"] not in TODO or self.needs_permission(ref, outcome):
            return False
        if outcome in NEEDS_CONSENT:
            self.rights.record_use(ref, sov.USED, NEEDS_CONSENT[outcome])
        self.audit.add(self.today, by, "recorded an outcome", outcome, ref)
        if outcome == NOT_REACHED:
            if NOT_REACHED not in r["why"]:
                r["why"].append(NOT_REACHED)
            return False
        r["status"], r["why"], r["crisis"] = CLOSED, [outcome], False
        return True

    # -------------------------------------------------------------- demo helpers
    def others_reply(self, keep: str | None = None) -> int:
        """Play the replies of the other invented patients. About one in seven does not answer."""
        n = 0
        for ref, r in self.rec.items():
            if r["status"] == WAITING and ref != keep and self.rng.random() < 0.86:
                self.reply(ref, *self.rng.choices(DEMO_REPLIES, weights=DEMO_WEIGHTS)[0])
                n += 1
        return n

    def end_of_day(self) -> int:
        """Anyone who has not answered goes on the phone list: silence is never read as 'fine'."""
        n = 0
        for r in self.rec.values():
            if r["status"] == WAITING:
                r["status"], r["why"] = NO_REPLY, ["did not answer the check-in"]
                n += 1
        if n:
            self.audit.add(self.today, "system", "no-reply list made", f"{n} patients to phone")
        return n

    # -------------------------------------------------------------- views
    def count(self, status: str) -> int:
        return sum(r["status"] == status for r in self.rec.values())

    def todo(self) -> List[str]:
        """Most urgent first; within a level, the longest-waiting reply first, then the most at-risk tier."""
        return sorted((ref for ref, r in self.rec.items() if r["status"] in TODO),
                      key=lambda ref: (TODO.index(self.rec[ref]["status"]), self.rec[ref]["order"], self.rec[ref]["tier"]))

    def table(self) -> pd.DataFrame:
        rows = [(BADGE[self.rec[x]["status"]][1], self.by_ref[x]["name"], self.by_ref[x]["age"], "; ".join(self.rec[x]["why"]),
                 why_vulnerable(self.by_ref[x]), x) for x in self.todo()]
        return pd.DataFrame(rows, columns=["level", "name", "age", "why on this list", "background", "ref"])


# ------------------------------------------------------------------ drawing
CSS = """
<style>
.ck,.ck div,.ck p,.ck span,.ck b,.ck li,.ck small{color:#1d2733 !important}
.ck-phone{max-width:430px;margin:0 auto;background:#EAF0F6;border:10px solid #1d2733;border-radius:34px;padding:14px 12px;min-height:250px}
.ck-top{text-align:center;font-weight:700;font-size:15px;padding-bottom:8px}
.ck-b{border-radius:16px;padding:10px 14px;margin:8px 0;font-size:16px;line-height:1.45;max-width:88%;overflow-wrap:anywhere;background:#fff}
.ck-b small{display:block;font-size:13px;font-weight:700;margin-bottom:2px;color:#3b4754 !important}
.ck-patient{margin-left:auto;background:#CFE3F7}
.ck-now{background:#FBD5D5;border:3px solid #B42318;font-weight:700;max-width:100%}
.ck-alert{background:#FBD5D5;border-left:8px solid #B42318;border-radius:10px;padding:12px 16px;font-size:17px;font-weight:700;margin-bottom:10px}
.ck-nums{display:flex;flex-wrap:wrap;gap:8px}
.ck-nums div{background:#fff;border-top:5px solid var(--v);border-radius:10px;padding:8px 12px;flex:1 1 84px;font-size:14px;box-shadow:0 3px 10px rgba(20,28,43,.12)}
.ck-nums b{display:block;font-size:24px;line-height:1.2}
.ck-case{background:#fff;border-left:8px solid var(--v);border-radius:10px;padding:12px 16px;font-size:16px;line-height:1.5;box-shadow:0 3px 10px rgba(20,28,43,.12)}
.ck-case span.lv{display:inline-block;background:var(--v);border-radius:999px;padding:1px 11px;font-size:14px;font-weight:700;color:#101418 !important}
</style>
"""


def phone(c: CheckIns, ref: str) -> str:
    """The invented patient's phone screen: last four messages, never scrolled away, so advice is always in full view."""
    out = []
    thread = c.rec[ref]["thread"][-4:]
    for who, text in thread:
        cls, label = {"surgery": ("", "Your GP surgery"), "patient": (" ck-patient", "You"), "auto": ("", "Automatic reply. No person has read this yet")}[who]
        if who == "auto" and text in (AUTO["red"], AUTO["crisis"]):
            cls = " ck-now"
        out.append(f'<div class="ck-b{cls}"><small>{label}</small>{escape(text)}</div>')
    if not thread:
        out.append('<div class="ck-b">No message yet. The surgery sends it with button 1. You can also write first.</div>')
    return CSS + f'<div class="ck"><div class="ck-phone" tabindex="0" role="log" aria-label="Messages"><div class="ck-top">{escape(c.by_ref[ref]["name"])}\'s phone</div>{"".join(out)}</div></div>'


def desk(c: CheckIns) -> str:
    reds = [x for x in c.todo() if c.rec[x]["status"] == OPEN_RED]
    alert = ""
    if reds:
        names = ", ".join(escape(c.by_ref[x]["name"]) for x in reds[:4]) + (f" and {len(reds) - 4} more" if len(reds) > 4 else "")
        alert = f'<div class="ck-alert" role="alert">🔔 Duty GP alert: {len(reds)} red. {names}</div>'
    nums = [("#E5484D", "■ Red: act now", c.count(OPEN_RED)), ("#F5A524", "▲ Amber: phone today", c.count(OPEN_AMBER)),
            ("#9FB3C8", "○ No reply or no phone", c.count(NO_REPLY) + c.count(NO_CONTACT)), ("#30A46C", "✓ Fine or done", c.count(FINE_OK) + c.count(CLOSED)),
            ("#C9D3DF", "Waiting", c.count(WAITING) + c.count(TO_SEND))]
    return CSS + '<div class="ck">' + alert + '<div class="ck-nums">' + "".join(f'<div style="--v:{v}"><b>{n}</b>{t}</div>' for v, t, n in nums) + "</div></div>"


def case(c: CheckIns, ref: str | None) -> str:
    if not ref or ref not in c.rec:
        return CSS + '<div class="ck"><div class="ck-case" style="--v:#30A46C">Nobody needs action right now. Send the check-ins, or answer one as the patient.</div></div>'
    r, p = c.rec[ref], c.by_ref[ref]
    colour, word = BADGE.get(r["status"], ("#30A46C", f"✓ {r['status'].capitalize()}"))
    said = [t for who, t in r["thread"] if who == "patient"][-2:]
    words = "".join(f"<p style='margin:4px 0'>Patient: {escape(t)}</p>" for t in said) or "<p style='margin:4px 0'>No answer from the patient yet.</p>"
    return CSS + (f'<div class="ck"><div class="ck-case" style="--v:{colour}"><b style="font-size:19px">{escape(p["name"])}, {p["age"]}</b> <span class="lv">{word}</span>'
                  f'{words}<p style="margin:4px 0"><b>Why:</b> {escape("; ".join(r["why"]) or "nothing flagged")}</p>'
                  f'<p style="margin:4px 0"><b>Background:</b> {escape(why_vulnerable(p))}. Check-in {TIER_RHYTHM[r["tier"]]}.</p></div></div>')


def rules_table() -> pd.DataFrame:
    rows = [("■ Red", n, "Patient told to call 999 at once; duty GP alerted") for n, _ in RED_RULES]
    rows.append(("■ Red", CRISIS_RULE[0], "Patient given 999 and the 111 mental health option at once; duty GP alerted"))
    rows += [("▲ Amber", n, "Phone call the same day") for n, _ in AMBER_RULES]
    rows += [("▲ Amber", "any words the rules do not know", "A person reads it and phones the same day"), ("○ Phone", "no reply by the end of the day", "Phone call: silence is never read as fine"),
             ("✓ Green", "pressed 'I am fine' and wrote nothing worrying", "No action")]
    return pd.DataFrame(rows, columns=["level", "what the patient says", "what happens"])
