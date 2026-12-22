"""GP-Sentinel web app.  Run:  python app.py   (Render, Colab or a laptop)

Research demonstrator on invented data. NOT a medical device. Do not enter real patient details.
No message is ever sent: approved messages go to an on-screen demo outbox only.
"""
from __future__ import annotations

import copy
import html
import inspect
import os

import gradio as gr
import pandas as pd

from gpsentinel import __version__, attacks, card3d, checkins, prescribing, results, sovereignty, trends, trust, view3d
from gpsentinel.consent import close_gate, open_gate
from gpsentinel.flu_rules import SEASON, table_warning
from gpsentinel.flu_tracker import DECLINED, HOME, PHONE, FluSeason
from gpsentinel.registers import flu_register, vulnerable_register, vulnerable_tier, why_vulnerable
from gpsentinel.synthetic import practice
from gpsentinel.trace import REQUIREMENTS
from vmdt.audit import AuditLog as TeamLog

VIRTUALMDT_URL = "https://virtualmdt-rx.onrender.com"
DOI = "10.5281/zenodo.25505504"      # Zenodo DOI of the v0.1.0 release
PATIENTS = practice()                 # the invented practice, built once; each visitor gets their own copy of the season

BY_REF = {p["nhs_ref"]: p for p in PATIENTS}
EXAMPLES = results.examples(PATIENTS)
PRACTICE_VIEW = results.practice_view(PATIENTS)
# five invented patients from the weekly check-in list who have a mobile phone
CK_PEOPLE = [(f"{p['name']}, {p['age']}: {why_vulnerable(p)}", p["nhs_ref"]) for p in PATIENTS
             if vulnerable_tier(p) == 1 and p["contact"] == "mobile" and not p["care_home"]][:5]

# Videos and the 3D library are stored in this repository, because many NHS networks block YouTube and outside scripts.
gr.set_static_paths(paths=[view3d.STATIC, view3d.MEDIA])
TOUR_TITLE = "▶ New here? Watch the guided tour"
TOUR_HTML = view3d.local_video("gp-sentinel-tour", "GP-Sentinel: guided tour")
# Shared video for all the AI agent apps (why AI agents, benefits and safety, with Trust-Sentinel).
WHY_AGENTS_YOUTUBE = "https://youtu.be/k60rONKJUDI"
WHY_AGENTS_HTML = view3d.local_video("ai-healthcare-overview", "Why AI agents? Benefits and safety")

HAZARDS = pd.DataFrame([
    ("H1", "An emergency reply sits unread", "Instant automatic 999 or 111 reply, duty-GP alert, red always first in the list; stays open until staff record an outcome"),
    ("H2", "Rules miss worrying wording", "Words the rules do not know go to a person the same day, never to 'fine'; words can raise a level, never lower it; no AI in this version"),
    ("H3", "\"No chest pain\" read as chest pain", "Careful reading of 'no' and 'not', with its own tests; when in doubt it counts as the symptom"),
    ("H4", "Patient messaged too often, or after saying no", "Invite + 2 reminders maximum; declined patients locked out (T1, T3)"),
    ("H5", "Housebound patient keeps getting \"come in\" invites", "Home-visit list instead (T2)"),
    ("H6", "Patient with no phone or email is missed", "Phone or letter list from the start (T4)"),
    ("H7", "Message goes out without a human seeing it", "Every weekly batch needs staff approval (T7)"),
    ("H8", "Real patient data entered", "Invented practice only; nothing typed in is stored"),
    ("H9", "Wrong season rules", "Dated season table with sign-off warning"),
    ("H10", "Open-data figures misread", "Date and source on every figure; fixed rules for \"above\" and \"rising faster\"; age warning; weekly figures say when they are old"),
    ("H13", "Someone really unwell uses the demo and expects help", "Warning beside the answer box: nobody reads this, call 999 or 111"),
    ("H14", "Information is shared or used against the patient's wishes", "Signed choices on a tamper-evident chain; sharing is blocked until the patient says yes"),
    ("H15", "A privacy choice blocks emergency help", "Emergencies are never blocked; no messages means a phone call, never no care"),
    ("H16", "An attacker misuses the app", "Six attacks run as tests; input checks, flood limit, signatures and three copies"),
    ("H17", "The virtual team's answer is taken as a decision", "No draft at all when a safety rule says stop; a named clinician decides, and an override needs a written reason"),
    ("H18", "A missing fact is read as safe", "Other medicines and allergies must be answered first; anything not recorded is shown as a caution"),
    ("H11", "A health result is misread", "Fixed ranges shown with their source; adults only; words and shapes as well as colour; sign-off warning"),
    ("H12", "Pictures or videos blocked on an NHS network", "3D library and videos stored in the app; the same results given as a table"),
], columns=["#", "Hazard", "Control in this version"])

# ------------------------------------------------------------------ usage counting (same as the other apps)
GOATCOUNTER_URL = "https://muthu-ai-apps.goatcounter.com/count"


def usage_head(app_key: str) -> str:
    """Anonymous visit and click counting with GoatCounter: no cookies, no personal data."""
    return ("<script>window.goatcounter={path:function(p){return '" + app_key + "'+(p==='/'?'/home':p);}};"
            "document.addEventListener('click',function(e){var b=e.target.closest&&e.target.closest('button,a');"
            "if(!b||!window.goatcounter||!window.goatcounter.count)return;"
            "var t=(b.innerText||b.getAttribute('aria-label')||'').replace(/\\s+/g,' ').trim().slice(0,60);"
            "if(t)window.goatcounter.count({path:'" + app_key + "/click/'+t,title:t,event:true});});</script>"
            '<script data-goatcounter="' + GOATCOUNTER_URL + '" async src="https://gc.zgo.at/count.js"></script>')


CSS = """
.gradio-container{font-size:17px}
.gs-bar h1{margin:0;font-size:2rem}
.gs-warn{background:#fbe7c3;color:#5c3a00;border-radius:8px;padding:8px 14px;font-weight:600}
.gs-tiles{gap:14px}
.gs-tile{min-height:110px !important;font-size:1.15rem !important;font-weight:700 !important;border-radius:16px !important;
  color:#fff !important;border:none !important;box-shadow:0 10px 0 rgba(0,0,0,.25),0 16px 24px rgba(0,0,0,.25) !important;
  transform:perspective(600px) rotateX(8deg);transition:transform .2s,box-shadow .2s}
.gs-tile:hover{transform:perspective(600px) rotateX(0deg) translateY(-4px);box-shadow:0 14px 0 rgba(0,0,0,.22),0 22px 30px rgba(0,0,0,.3) !important}
.gs-tile:active{transform:perspective(600px) translateY(6px);box-shadow:0 3px 0 rgba(0,0,0,.25) !important}
.t-flu{background:linear-gradient(160deg,#2E75B6,#1F4E79) !important}
.t-reg{background:linear-gradient(160deg,#5B8C5A,#36613a) !important}
.t-chk{background:linear-gradient(160deg,#B7791F,#8a5a12) !important}
.t-rx{background:linear-gradient(160deg,#B03A2E,#7d261d) !important}
.t-trd{background:linear-gradient(160deg,#6B4FA0,#47336e) !important}
.t-res{background:linear-gradient(160deg,#0E7C86,#0a5159) !important}
.t-rgt{background:linear-gradient(160deg,#A8457A,#752b53) !important}
.t-trs{background:linear-gradient(160deg,#3F6F5F,#274a3e) !important}
.t-gov{background:linear-gradient(160deg,#4A5568,#2d3442) !important}
.gs-big button{font-size:1.05rem !important;min-height:52px}
@media (prefers-reduced-motion:reduce){.gs-tile{transition:none;transform:none}}
"""


def _theme():
    return gr.themes.Soft(primary_hue="blue", text_size=gr.themes.sizes.text_lg)


_THEME_IN_LAUNCH = "theme" in inspect.signature(gr.Blocks.launch).parameters
_HEAD_IN_BLOCKS = "head" in inspect.signature(gr.Blocks.__init__).parameters


# ------------------------------------------------------------------ flu tracker actions
def new_season() -> FluSeason:
    return FluSeason(copy.deepcopy(PATIENTS))


def flu_view(s: FluSeason, target: float):
    """Everything the flu screen shows, recalculated after each action."""
    label = f"{s.today:%A %d %B %Y}"
    warn = table_warning(s.today)
    head = (f"### Practice clock: {label}\n"
            f"Season {SEASON['name']}. {len(s.pending)} messages waiting for approval. "
            f"{len(s.outbox)} messages in the demo outbox so far (nothing is really sent)."
            + (f"\n\n⚠️ {warn}" if warn else ""))
    return (head, card3d.render(s.uptake(), label, target), s.pending_frame(), s.outbox_frame(),
            s.worklist(PHONE), s.worklist(HOME), s.worklist(DECLINED), audit_frame(s))


def audit_frame(s: FluSeason) -> pd.DataFrame:
    rows = [{k: e[k] for k in ("n", "when", "actor", "action", "patient", "detail")} | {"fingerprint": e["hash"][:12]}
            for e in s.audit.entries[-300:][::-1]]
    return pd.DataFrame(rows, columns=["n", "when", "actor", "action", "patient", "detail", "fingerprint"])


def week(s, target):
    s = s or new_season()
    s.advance_week()
    return (s, *flu_view(s, target))


def approve(s, target):
    s = s or new_season()
    n = s.approve()
    gr.Info(f"{n} messages approved and placed in the demo outbox. Nothing was really sent.")
    return (s, *flu_view(s, target))


def play_on(s, target):
    """Run week by week to the end of November, approving each week's batch as a busy practice would."""
    s = s or new_season()
    while s.today < SEASON["most_done_by"]:
        s.advance_week()
        s.approve(by="care coordinator (auto in demo)")
    return (s, *flu_view(s, target))


def restart(target):
    s = new_season()
    return (s, *flu_view(s, target))


def decline(s, ref, target):
    s = s or new_season()
    ref = (ref or "").strip().upper()
    if ref not in s.rec:
        gr.Warning("That reference is not on this season's flu list. Use a reference like SYN-00012 from the tables.")
    else:
        s.record_decline(ref)
        gr.Info(f"{ref} marked as said no. No more flu messages this season.")
    return (s, *flu_view(s, target))


def on_target(s, target):
    s = s or new_season()
    return (s, *flu_view(s, target))


# ------------------------------------------------------------------ health results
def show_results(ref):
    """Summary, 3D body, graphs and table for one invented patient."""
    p = BY_REF.get((ref or "").strip().upper())
    if p is None:
        gr.Warning("That reference is not in the invented practice. Use one like SYN-00012.")
        return gr.update(), gr.update(), gr.update(), gr.update()
    why_not = results.readable_by_rules(p)
    if why_not:       # hazard H11: never colour results with ranges that do not fit the patient
        return f"<div class='gs-warn'>{why_not}</div>", "", "", pd.DataFrame()
    return view3d.summary(p), view3d.body(p), view3d.graphs(p), results.table(p)


# ------------------------------------------------------------------ check-ins
def ck_view(c, who, picked=None):
    """Everything both screens show. The surgery side opens on `picked`, or on the most urgent patient."""
    todo = c.todo()
    choices = [(f"{checkins.BADGE[c.rec[x]['status']][1]} · {c.by_ref[x]['name']}, {c.by_ref[x]['age']}", x) for x in todo]
    ref = picked if picked in todo else (todo[0] if todo else None)
    log = pd.DataFrame([{k: e[k] for k in ("n", "when", "actor", "action", "patient", "detail")} for e in c.audit.entries[-200:][::-1]])
    return (c, checkins.phone(c, who), checkins.desk(c), gr.update(choices=choices, value=ref), checkins.case(c, ref), c.table(), log)


def ck_start(c, who):
    return ck_view(c or checkins.CheckIns(PATIENTS), who)


def ck_answer(choice):
    def act(c, who, text):
        c = c or checkins.CheckIns(PATIENTS)
        if choice is None and not (text or "").strip():
            gr.Warning("Write a few words first, or press one of the three buttons.")
            return (*ck_view(c, who), "")
        t = c.reply(who, choice, text)
        if t.get("limited"):
            gr.Warning("You have sent many messages, so this one was not added. Please phone the surgery. In an emergency call 999.")
        elif t["level"] == checkins.RED:        # on a small screen the reply sits above the button, so show it on top as well
            gr.Warning(checkins.AUTO["crisis" if t["crisis"] else "red"], duration=None, title="Read this now")
        else:
            gr.Info("The reply is on the patient's phone.")
        return (*ck_view(c, who, who), "")
    return act


def ck_step(step):
    def act(c, who, picked):
        c = c or checkins.CheckIns(PATIENTS)
        if step == "send":
            n = c.send()
            gr.Info(f"{n} check-ins approved. {c.count(checkins.NO_CONTACT)} patients with no mobile or email are on the phone list. Nothing was really sent."
                    if n else "This round has already been sent.")
        elif step == "others":
            n = c.others_reply(keep=who)
            gr.Info(f"{n} invented patients answered." if n else "Send the check-ins first, or everyone who will answer has answered.")
        else:
            n = c.end_of_day()
            gr.Info(f"{n} patients did not answer and are now on the phone list." if n else "Nobody is waiting to answer.")
        return ck_view(c, who)
    return act


def ck_write_to(c, who, picked, note):
    c = c or checkins.CheckIns(PATIENTS)
    if picked and c.write(picked, note):
        gr.Info("Shown on the patient's phone." if picked == who else "Written (demo). To see it arrive, play this patient on the left if they are listed.")
        note = ""
    else:
        gr.Warning("Open a patient and write a few words first.")
    return (*ck_view(c, who, picked), note)


def ck_record(c, who, picked, outcome):
    c = c or checkins.CheckIns(PATIENTS)
    if not picked or not outcome:
        gr.Warning("Open a patient and choose what happened first.")
        return (*ck_view(c, who, picked), outcome)
    if c.needs_permission(picked, outcome):
        gr.Warning("The patient has not agreed to this sharing. Ask them first: they can allow it on My data, my choice.")
        return (*ck_view(c, who, picked), outcome)
    if c.close(picked, outcome):
        gr.Info("Recorded. This patient is now first in the list on Prescription with Virtual MDT." if outcome == checkins.OUTCOMES[4]
                else "Recorded. The next most urgent patient is open.")
        return (*ck_view(c, who), None)
    gr.Warning("Recorded, but this patient stays on the list until someone reaches them.")
    return (*ck_view(c, who, picked), None)


def ck_open(c, picked):
    """Opening a record is written on the chain, so the patient can see it."""
    if c and picked in c.rec:
        c.opened(picked)
    return c, checkins.case(c, picked)


# ------------------------------------------------------------------ my data, my choice
def rg_view(c, who):
    c = c or checkins.CheckIns(PATIENTS)
    on = [k for k in sovereignty.PURPOSES if c.rights.allowed(who, k)]
    return c, gr.update(value=on, interactive=who not in c.rights.forgotten), sovereignty.picture(c.rights, who)


def rg_sign(c, who, chosen):
    c = c or checkins.CheckIns(PATIENTS)
    if who in c.rights.forgotten:
        gr.Warning("This patient's key was deleted, so there is nothing left to sign with.")
    else:
        for k in sovereignty.PURPOSES:
            c.rights.choose(who, k, k in (chosen or []))
        gr.Info("Your choices are signed and saved.")
    return rg_view(c, who)


def rg_delete(c, who):
    c = c or checkins.CheckIns(PATIENTS)
    if c.forget(who):
        gr.Info("Your messages and key are deleted. The surgery will phone you instead.")
    else:
        gr.Warning("The surgery is still dealing with your last message. For your safety, you can delete after a person has looked at it.")
    return rg_view(c, who)


# ------------------------------------------------------------------ prescription with the virtual team
def rx_people(c, now=None):
    """Patients whose check-in raised a medicines question come first, then the five example patients."""
    c = c or checkins.CheckIns(PATIENTS)
    asked = [ref for ref, x in c.rec.items() if x["status"] == checkins.CLOSED and x["why"] == [checkins.OUTCOMES[4]]]
    out = [(f"From check-ins: {BY_REF[x]['name']}, {BY_REF[x]['age']}", x) for x in asked]
    out += [(label, x) for label, x in CK_PEOPLE if x not in asked]
    keep = now if now in dict((v, k) for k, v in out) and not asked else out[0][1]
    return c, gr.update(choices=out, value=keep)


# result, answer, room, reasons, choices, tick box, changes, reason, receipt: all empty
RX_BLANK = (None, "", prescribing.room(None), "", gr.update(choices=[], value=None), False, "", "", "")


def rx_show(res):
    """The team's answer, the 3D room, the reasons, and only the decisions that fit this answer."""
    choices = prescribing.decisions(res)
    return (res, prescribing.answer(res), prescribing.room(res), prescribing.reasons(res),
            gr.update(choices=choices, value=None), False, "", "", "")


def rx_example(name):
    return rx_show(prescribing.ask_example(name))


def rx_practice(c, ref, request, meds, allergy):
    c = c or checkins.CheckIns(PATIENTS)
    res, why = prescribing.ask_practice(c, BY_REF.get(ref), request, meds, allergy)
    if res is None:         # clear the old answer, so it is never read as the answer for this patient
        gr.Warning(why)
        return (c, None, f"<div class='gs-warn'>The team was not asked. {why}</div>", *RX_BLANK[2:])
    return (c, *rx_show(res))


def rx_sign(res, log, decision, who, ack, changes, reason):
    log = log or TeamLog()
    if res is None:
        gr.Warning("Ask the virtual team first.")
        return log, ""
    ok, msg, rec = prescribing.sign_off(res, decision, who, "clinician (demo)", log, reason=reason, changes=changes, acknowledged=ack)
    if not ok:
        gr.Warning(html.escape(msg))
        return log, ""
    return log, (f"<div class='gs-warn' style='border-left:8px solid #30A46C'>✅ {html.escape(msg)}<br><small>Demo only: nothing was prescribed or sent. "
                 f"Record {rec['seq']} · fingerprint {rec['hash'][:12]} · patient and clinician stored as fingerprints, not names.</small></div>")


def run_attack(name):
    ok, story = attacks.run(name, PATIENTS)
    what = next(a.story for a in attacks.ATTACKS if a.name == name)
    return checkins.CSS + (f'<div class="ck"><div class="ck-case" style="--v:{"#30A46C" if ok else "#E5484D"}"><b style="font-size:19px">{"🛡️ Attack stopped" if ok else "⚠️ Attack got through"}</b>'
                           f"<p style='margin:4px 0'>{what}</p><p style='margin:4px 0'>{story}</p></div></div>")


# ------------------------------------------------------------------ the app
def build() -> gr.Blocks:
    extra = {} if _THEME_IN_LAUNCH else {"theme": _theme(), "css": CSS}
    if _HEAD_IN_BLOCKS:
        extra["head"] = usage_head("gp-sentinel")
    with gr.Blocks(title="GP-Sentinel", **extra) as demo:
        main = open_gate("GP-Sentinel", banner=False, intro_html=TOUR_HTML, intro_title=TOUR_TITLE)
        with gr.Row(elem_classes=["gs-bar"]):
            gr.Markdown(f"# GP-Sentinel\nHealth results in 3D, flu vaccines, vulnerable-patient check-ins and safer prescribing for GP surgeries · v{__version__}")
        gr.HTML("<div class='gs-warn'>Research demonstrator. All patients are invented; only Health trends uses real, published figures. Not a medical device. "
                "Do not enter real patient details. No message is ever sent.</div>")
        season = gr.State(None)

        with gr.Tabs() as tabs:
            # ---------------------------------------------------------- HOME
            with gr.Tab("Home", id="home"):
                with gr.Accordion(TOUR_TITLE, open=False):
                    gr.HTML(TOUR_HTML)
                with gr.Accordion("▶ Why AI agents? Benefits and safety, with Trust-Sentinel", open=False):
                    gr.HTML(WHY_AGENTS_HTML)
                    gr.Markdown(f"[Also on YouTube]({WHY_AGENTS_YOUTUBE})")
                gr.Markdown("### Choose what you want to do")
                tiles = [("res", "🫀  Health results in 3D", "t-res"), ("flu", "💉  Flu vaccine tracker", "t-flu"), ("reg", "👥  Practice registers", "t-reg"),
                         ("chk", "💬  Check-ins: patient and surgery", "t-chk"), ("rx", "💊  Prescription with Virtual MDT", "t-rx"),
                         ("trd", "📈  Local and national health trends", "t-trd"), ("rgt", "🔐  My data, my choice", "t-rgt"),
                         ("trs", "🏅  Trust and security", "t-trs"), ("gov", "🛡️  About and governance", "t-gov")]
                buttons = {}
                for row in (tiles[:3], tiles[3:6], tiles[6:]):
                    with gr.Row(elem_classes=["gs-tiles"]):
                        for key, label, cls in row:
                            buttons[key] = gr.Button(label, elem_classes=["gs-tile", cls])
                gr.Markdown("GP-Sentinel keeps two lists up to date that surgeries easily lose track of: who still needs a flu "
                            "vaccine, and how the most vulnerable patients are coping at home. It drafts plain-English messages "
                            "for a staff member to approve, and checks medicines questions with a virtual team. "
                            "Fixed safety rules do the sorting, with no AI in this version, and staff make every decision. Patients choose who may use their information.")

            # ---------------------------------------------------------- HEALTH RESULTS
            with gr.Tab("Health results", id="res"):
                gr.Markdown("Choose an invented patient to see their test results on a 3D body and as graphs over time. "
                            "Fixed ranges, not the AI, decide each colour.")
                if not results.SIGNED_OFF_BY:
                    gr.HTML("<div class='gs-warn'>⚠️ These ranges have not been signed off by a named clinician yet. "
                            "A result outside the range is a reason to check, not a diagnosis.</div>")
                with gr.Row():
                    who = gr.Dropdown(EXAMPLES, value=EXAMPLES[0][1], label="Example patients", scale=3, min_width=300)
                    ref_res = gr.Textbox(label="Or type a reference (e.g. SYN-00012)", scale=2, min_width=300)
                    b_res = gr.Button("Show results", variant="primary", scale=1)
                res_sum = gr.HTML()
                res_body = gr.HTML()
                gr.Markdown("### Results over time\nHover over or tap a point to see its date and value.")
                res_graphs = gr.HTML()
                with gr.Accordion("The same results as a table", open=False):
                    res_table = gr.Dataframe(wrap=True, interactive=False)
                gr.Markdown("### The whole practice in 3D\nWhich results are most often outside the usual range, by age band "
                            "(invented adults; pregnant patients left out).")
                gr.HTML(view3d.towers(PRACTICE_VIEW))
                with gr.Accordion("The same figures as a table (%)", open=False):
                    gr.Dataframe(PRACTICE_VIEW.rename(columns={t.key: t.name for t in results.TESTS}), interactive=False, wrap=True)
                with gr.Accordion("Where the ranges come from", open=False):
                    gr.Dataframe(pd.DataFrame([(t.name, t.unit, t.source, t.act_note) for t in results.TESTS],
                                              columns=["test", "unit", "usual range", "prompt-review level"]), wrap=True, interactive=False)

            # ---------------------------------------------------------- FLU
            with gr.Tab("Flu tracker", id="flu"):
                gr.Markdown("The practice clock starts on Monday 24 August 2026. Pregnant women and children's groups open on "
                            "1 September and the other groups on 1 October. Move the clock forward a week at a time, approve "
                            "each week's messages, and watch the uptake cards fill up. Messages are only drafts until approved.")
                head = gr.Markdown()
                with gr.Row(elem_classes=["gs-big"]):
                    b_week = gr.Button("⏩  Move forward one week", variant="primary")
                    b_ok = gr.Button("✅  Approve this week's messages")
                    b_play = gr.Button("⏭  Play on to the end of November")
                    b_new = gr.Button("↺  Start the season again")
                target = gr.Slider(40, 95, value=75, step=5, label="Practice target for each group (%) - set by the practice")
                cards = gr.HTML()
                with gr.Accordion("📝 Messages waiting for approval", open=True):
                    pend = gr.Dataframe(wrap=True, interactive=False)
                with gr.Accordion("📤 Demo outbox (approved messages; nothing is really sent)", open=False):
                    outb = gr.Dataframe(wrap=True, interactive=False)
                with gr.Tabs():
                    with gr.Tab("☎️ Phone or letter list"):
                        gr.Markdown("Patients with no mobile or email, and those not booked after two reminders. "
                                    "Digital-first must not mean digital-only.")
                        l_phone = gr.Dataframe(interactive=False)
                    with gr.Tab("🏠 Home-visit list"):
                        gr.Markdown("Housebound patients and care home residents: vaccinated where they live, never invited in.")
                        l_home = gr.Dataframe(interactive=False)
                    with gr.Tab("🚫 Said no"):
                        gr.Markdown("Never messaged again this season.")
                        l_no = gr.Dataframe(interactive=False)
                with gr.Row():
                    ref = gr.Textbox(label="Patient said no on the phone? Enter their reference (e.g. SYN-00012)", scale=3)
                    b_dec = gr.Button("Record that this patient said no", scale=1)

            # ---------------------------------------------------------- REGISTERS
            with gr.Tab("Practice registers", id="reg"):
                vr, fr = vulnerable_register(PATIENTS), flu_register(PATIENTS)
                gr.Markdown(f"The invented practice has **{len(PATIENTS):,} patients**. **{len(fr)}** can have a flu vaccine "
                            f"through the surgery this season, and **{len(vr)}** are on the vulnerable-patient register: "
                            f"{(vr.tier == 1).sum()} in tier 1 (weekly check-in), {(vr.tier == 2).sum()} in tier 2 (fortnightly) "
                            f"and {(vr.tier == 3).sum()} in tier 3 (monthly). The tiers come from fixed rules the practice can "
                            "see and change, not from the AI. Open Check-ins to write to them and act on their answers.")
                with gr.Tabs():
                    with gr.Tab("Vulnerable patients"):
                        gr.Dataframe(vr, wrap=True, interactive=False)
                    with gr.Tab("Flu-eligible patients"):
                        gr.Dataframe(fr, interactive=False)

            # ---------------------------------------------------------- LATER MODULES
            with gr.Tab("Check-ins", id="chk") as chk_tab:
                gr.Markdown("### Check-ins: the patient answers, the surgery acts\nTry both sides. Send the messages as the surgery, answer as the "
                            "patient, then deal with the answer as the GP. Fixed safety rules sort every answer straight away.")
                gr.HTML("<div class='gs-warn'>⚠️ This is a demo and nobody reads these messages. If you are really unwell, call 999 in an "
                        "emergency or 111 for urgent help." + ("" if checkins.RULES_CHECKED_BY else " The wording rules have not been signed off by a named clinician yet.") + "</div>")
                ck_state = gr.State(None)
                with gr.Row(equal_height=False):
                    with gr.Column(min_width=330):
                        gr.Markdown("### 📱 Patient")
                        ck_who = gr.Dropdown(CK_PEOPLE, value=CK_PEOPLE[0][1], label="You are playing this invented patient")
                        ck_phone = gr.HTML()
                        with gr.Column(elem_classes=["gs-big"]):
                            ck_fine = gr.Button(checkins.FINE)
                            ck_help = gr.Button(checkins.HELP)
                            ck_call = gr.Button(checkins.CALL)
                        ck_text = gr.Textbox(label="Or write how you feel", placeholder="For example: my tablets have run out", max_length=500, lines=2)
                        ck_say = gr.Button("Send my message", variant="primary")
                        gr.Examples([["My chest feels tight"], ["No chest pain, feeling fine"], ["I fell but I am all right now"], ["I have run out of my tablets"]],
                                    ck_text, label="Examples to try")
                    with gr.Column(min_width=330):
                        gr.Markdown("### 🩺 Surgery")
                        with gr.Column(elem_classes=["gs-big"]):
                            ck_send = gr.Button("1. Approve and send this round of check-ins", variant="primary")
                            ck_rest = gr.Button("2. Let the other invented patients answer")
                            ck_end = gr.Button("3. End of day: who has not answered?")
                        ck_desk = gr.HTML()
                        ck_pick = gr.Dropdown([], label="Open a patient (most urgent first)")
                        ck_case = gr.HTML()
                        ck_note = gr.Textbox(label="Write to this patient", placeholder="For example: The nurse will phone you at 2 pm", max_length=500)
                        ck_write = gr.Button("Send to the patient")
                        ck_out = gr.Radio(checkins.OUTCOMES, label="What happened?")
                        ck_close = gr.Button("✅  Record what happened", variant="primary")
                with gr.Accordion("The whole action list as a table", open=False):
                    ck_table = gr.Dataframe(wrap=True, interactive=False)
                with gr.Accordion("How answers are sorted", open=False):
                    gr.Markdown("Rules only, no AI in this version. What a patient writes can make an answer more urgent than the button they pressed, "
                                "never less. A later \"I am fine\" does not close an open case: only staff can.")
                    gr.Dataframe(checkins.rules_table(), wrap=True, interactive=False)
                with gr.Accordion("Check-in log (this visit only; patients shown as fingerprints)", open=False):
                    ck_log = gr.Dataframe(wrap=True, interactive=False)
            with gr.Tab("Prescription with Virtual MDT", id="rx") as rx_tab:
                gr.Markdown("### Prescription with Virtual MDT\nAsk a virtual team (pharmacist, allergy, guidance and the specialists each case needs) "
                            "to check a medicine before it is prescribed. The answer comes straight away, inside this app. "
                            "The team are fixed rules, not real people and not a trained AI. **They never prescribe: the clinician always decides.**")
                gr.HTML("<div class='gs-warn'>⚠️ Invented patients only. These medicine rules are a short teaching set and have not been signed off "
                        "by a named clinician. Do not use them for real prescribing: check the BNF.</div>")
                rx_res, rx_log = gr.State(), gr.State()
                rx_src = gr.Radio(["An example request", "A patient from this practice"], value="An example request", label="Start with")
                with gr.Column() as rx_a:
                    rx_ex = gr.Dropdown(prescribing.EXAMPLES, value=prescribing.START, label="Example request")
                    rx_go = gr.Button("🩺  Ask the virtual team", variant="primary")
                with gr.Column(visible=False) as rx_b:
                    with gr.Row():
                        rx_who = gr.Dropdown(CK_PEOPLE, value=CK_PEOPLE[0][1], label="Invented patient", min_width=300)
                        rx_drug = gr.Dropdown(list(prescribing.REQUESTS), value=list(prescribing.REQUESTS)[0], label="Medicine you are thinking of", min_width=300)
                    with gr.Row():
                        rx_meds = gr.Dropdown(prescribing.MEDS, value=[], multiselect=True, label="What do they already take?", min_width=300)
                        rx_all = gr.Dropdown(list(prescribing.ALLERGIES), value=prescribing.UNKNOWN, label="Allergies", min_width=300)
                    gr.Markdown("Age, frailty and the newest kidney result come from this practice's invented record. "
                                "Anything the patient wrote in a check-in is read for warning signs. The patient must have allowed this sharing.")
                    rx_ask = gr.Button("🩺  Ask the virtual team about this patient", variant="primary")
                rx_top = gr.HTML()
                rx_room = gr.HTML(prescribing.room(None))
                with gr.Accordion("Why? Every reason, with its rule and source", open=False):
                    rx_why = gr.HTML()
                gr.Markdown("### Your decision")
                rx_dec = gr.Radio([], label="The clinician decides")
                rx_ack = gr.Checkbox(label="I have read the cautions")
                with gr.Row():
                    rx_id = gr.Textbox(label="Your initials", max_length=20, min_width=200, scale=1)
                    rx_chg = gr.Textbox(label="Your changes, if any", max_length=300, min_width=260, scale=2)
                    rx_rsn = gr.Textbox(label="Reason (needed to override)", max_length=300, min_width=260, scale=2)
                rx_ok = gr.Button("✍️  Record my decision", variant="primary")
                rx_done = gr.HTML()
                gr.Markdown(f"Want to question each expert or see the prescription ledger? The [full VirtualMDT-Rx app]({VIRTUALMDT_URL}) has these; it can take a minute to wake up.")
            with gr.Tab("Health trends", id="trd"):
                gr.Markdown("### Which health problems keep coming back?\nReal, published figures for Alwoodley Medical Centre in North Leeds, "
                            "compared with Leeds, West Yorkshire and England. They count whole populations, never single patients, and have "
                            "nothing to do with the invented patients in the rest of this app. The practice did not take part in making this page.")
                gr.HTML(trends.summary())
                gr.Markdown("### Ask about one condition")
                with gr.Row():
                    tr_for = gr.Radio(trends.READERS, value=trends.READERS[0], label="I am a", min_width=260)
                    tr_pick = gr.Dropdown([(c["name"], c["key"]) for c in trends.ordered()], value=trends.ordered()[0]["key"], label="Condition", min_width=260)
                tr_card = gr.HTML(trends.explore(trends.ordered()[0]["key"], trends.READERS[0]))
                with gr.Row(elem_classes=["gs-big"]):
                    tr_chk = gr.Button("💬  Go to check-ins")
                    tr_flu = gr.Button("💉  Go to the flu tracker")
                gr.HTML(trends.towers())
                gr.Markdown("### Long-term conditions, 2021/22 to 2025/26\nHover over or tap a point to see its year and value.")
                gr.HTML(trends.cards())
                src = trends.DATA["sources"]["conditions"]
                gr.Markdown(f"Source: [{src['name']}]({src['url']}). Published {src['published']}. {trends.DATA['licence']}")
                with gr.Accordion("The same figures as a table", open=False):
                    gr.Dataframe(trends.table(), wrap=True, interactive=False)
                with gr.Accordion("How each label is decided", open=False):
                    gr.Markdown("- **Above or below England:** England's figure is outside the range where the practice's true figure is likely to "
                                "sit (the 99.8% confidence range, the same strict test the official website uses).\n"
                                "- **Rising faster:** the practice's rise since 2021/22 is bigger than England's, and bigger than chance alone would give.\n"
                                "- **Why start at 2021/22:** the practice's patient list grew by more than a fifth that year, so earlier years are not a fair comparison.\n"
                                "- **Missing years:** depression has no 2023/24 figure, and obesity has been counted in a new way since 2023/24.")
                gr.Markdown("### Winter flu")
                trend_flu = gr.HTML()
                gr.Markdown("### Antibiotics and deprivation")
                gr.HTML(trends.other_cards())

            # ---------------------------------------------------------- PATIENT SOVEREIGNTY
            with gr.Tab("My data, my choice", id="rgt") as rights_tab:
                gr.Markdown("### 🔐 My data, my choice\nYou are playing an invented patient. You decide who may use your information, you can change your mind "
                            "at any time, and you can see each time the surgery opens your record.")
                rg_who = gr.Dropdown(CK_PEOPLE, value=CK_PEOPLE[0][1], label="You are playing this invented patient")
                with gr.Row(equal_height=False):
                    with gr.Column(min_width=330):
                        rg_pick = gr.CheckboxGroup([(v[0], k) for k, v in sovereignty.PURPOSES.items()], label="I allow the surgery to")
                        rg_save = gr.Button("✍️  Sign and save my choices", variant="primary")
                        gr.Markdown("**Always on:** in a possible emergency you are told to call 999 or 111 and the duty GP is alerted, whatever you chose. "
                                    "That use is written on the chain so you can see it.")
                        rg_forget = gr.Button("🗑️  Delete my messages and my key")
                    with gr.Column(min_width=330):
                        gr.Markdown("### ⛓️ My entries on the blockchain")
                        rg_chain = gr.HTML()
                with gr.Accordion("How the blockchain protects you", open=False):
                    gr.Markdown("- **Only you can sign for you.** Your digital key works like a signature nobody else can copy.\n"
                                "- **Three parties each keep a copy:** you, the surgery and an independent guardian. Two of the three must agree, so nobody can change the record alone.\n"
                                "- **Nothing personal is on it.** No name, message or illness, only a random identity and a purpose.\n"
                                "- **You can be forgotten.** Deleting your key breaks the link between you and your entries.\n\n"
                                "**Honest limits:** the three copies live inside this one demo, so it shows the method and is not a real network. In the NHS, care itself usually rests on "
                                "other legal grounds than consent, so a real service needs legal and data protection advice on which choices can be offered.")
                with gr.Accordion("Privacy notice", open=False):
                    gr.Markdown("**What is collected:** nothing about real people. Please do not type any.\n\n**What you type:** kept only in this visit's memory and gone when "
                                "the visit ends.\n\n**Who sees it:** nobody.\n\n**What is counted:** anonymous visits and button presses, with no cookies.\n\n"
                                "**Who is responsible:** Prof Muthu Ramachandran, as his own research work.")

            # ---------------------------------------------------------- TRUST
            with gr.Tab("Trust and security", id="trs"):
                gr.Markdown("### 🏅 Can you trust this app?\nGP-Sentinel is judged by the trust model V-EGRCSPbyD: Validation, Ethics, Governance, Risk, Compliance, Security and Privacy "
                            "by Design. The safeguards, weights and scoring are those of Trust-Sentinel. A safeguard counts only when there is evidence you can check, "
                            "and the app is judged as if real patients used it.")
                gr.HTML(trust.score_card())
                gr.Markdown("### 🛡️ Try to attack it\nPick an attack. It really runs, on a throw-away copy, and you see what happened.")
                at_pick = gr.Radio([a.name for a in attacks.ATTACKS], value=attacks.ATTACKS[0].name, label="Attack")
                at_go = gr.Button("⚔️  Run this attack", variant="primary")
                at_out = gr.HTML()
                gr.Markdown("### The trust model in every part of the app")
                gr.Dataframe(trust.EVERYWHERE, wrap=True, interactive=False)
                with gr.Accordion("Every safeguard, with its evidence or what is missing", open=False):
                    gr.Dataframe(trust.table(), wrap=True, interactive=False)
                gr.Markdown("Trust model: Ramachandran, M. (2026). Trust-Sentinel. [https://doi.org/10.5281/zenodo.24804831](https://doi.org/10.5281/zenodo.24804831)")

            # ---------------------------------------------------------- GOVERNANCE
            with gr.Tab("About and governance", id="gov"):
                gr.Markdown(f"### Safety by design\nGP-Sentinel v{__version__} · Cite as: Ramachandran, M. (2026). GP-Sentinel. "
                            f"Zenodo. [https://doi.org/{DOI}](https://doi.org/{DOI}) (first release, v0.1.0; "
                            "the Zenodo page lists later versions).\n\nHazards and the controls in this version:")
                gr.Dataframe(HAZARDS, wrap=True, interactive=False)
                gr.Markdown("### Requirements and the test that checks each one (V model)")
                gr.Dataframe(pd.DataFrame(REQUIREMENTS, columns=["id", "requirement", "hazard", "test"]), wrap=True, interactive=False)
                gr.Markdown(f"### Flu season table\nSource: {SEASON['source']}. Checked by: {SEASON['checked_by']}.")
                gr.Markdown("### Audit log (this visit only; patients shown as fingerprints, never names)")
                audit = gr.Dataframe(interactive=False)

        res_outs = [res_sum, res_body, res_graphs, res_table]
        who.change(show_results, who, res_outs)
        b_res.click(lambda typed, chosen: show_results(typed or chosen), [ref_res, who], res_outs)
        ref_res.submit(show_results, ref_res, res_outs)
        demo.load(show_results, who, res_outs)
        demo.load(trends.flu, None, trend_flu)
        ck = [ck_state, ck_phone, ck_desk, ck_pick, ck_case, ck_table, ck_log]
        demo.load(ck_start, [ck_state, ck_who], ck)
        ck_who.change(ck_start, [ck_state, ck_who], ck)
        for b, choice in ((ck_fine, checkins.FINE), (ck_help, checkins.HELP), (ck_call, checkins.CALL), (ck_say, None)):
            b.click(ck_answer(choice), [ck_state, ck_who, ck_text], [*ck, ck_text])
        ck_text.submit(ck_answer(None), [ck_state, ck_who, ck_text], [*ck, ck_text])
        for b, step in ((ck_send, "send"), (ck_rest, "others"), (ck_end, "end")):
            b.click(ck_step(step), [ck_state, ck_who, ck_pick], ck)
        ck_pick.input(ck_open, [ck_state, ck_pick], [ck_state, ck_case])
        rg = [ck_state, rg_pick, rg_chain]
        rg_who.change(rg_view, [ck_state, rg_who], rg)
        rights_tab.select(rg_view, [ck_state, rg_who], rg)           # show what the surgery did since the last look
        rg_save.click(rg_sign, [ck_state, rg_who, rg_pick], rg)
        rg_forget.click(rg_delete, [ck_state, rg_who], rg)
        chk_tab.select(ck_start, [ck_state, ck_who], ck)             # and the other way round
        at_go.click(run_attack, at_pick, at_out)
        rx_out = [rx_res, rx_top, rx_room, rx_why, rx_dec, rx_ack, rx_chg, rx_rsn, rx_done]
        rx_tab.select(rx_people, [ck_state, rx_who], [ck_state, rx_who])
        rx_src.change(lambda x: (gr.update(visible=x.startswith("An")), gr.update(visible=not x.startswith("An")), *RX_BLANK), rx_src, [rx_a, rx_b, *rx_out])
        for box in (rx_ex, rx_who, rx_drug, rx_meds, rx_all):       # an old answer must never sit under a new question
            box.input(lambda: RX_BLANK, None, rx_out)
        rx_go.click(rx_example, rx_ex, rx_out)
        rx_ask.click(rx_practice, [ck_state, rx_who, rx_drug, rx_meds, rx_all], [ck_state, *rx_out])
        rx_ok.click(rx_sign, [rx_res, rx_log, rx_dec, rx_id, rx_ack, rx_chg, rx_rsn], [rx_log, rx_done])
        ck_write.click(ck_write_to, [ck_state, ck_who, ck_pick, ck_note], [*ck, ck_note])
        ck_close.click(ck_record, [ck_state, ck_who, ck_pick, ck_out], [*ck, ck_out])
        tr_pick.change(trends.explore, [tr_pick, tr_for], tr_card)
        tr_for.change(trends.explore, [tr_pick, tr_for], tr_card)
        tr_flu.click(lambda: gr.Tabs(selected="flu"), None, tabs)
        tr_chk.click(lambda: gr.Tabs(selected="chk"), None, tabs)
        outs = [season, head, cards, pend, outb, l_phone, l_home, l_no, audit]
        b_week.click(week, [season, target], outs)
        b_ok.click(approve, [season, target], outs)
        b_play.click(play_on, [season, target], outs)
        b_new.click(restart, target, outs)
        b_dec.click(decline, [season, ref, target], outs)
        target.release(on_target, [season, target], outs)
        demo.load(restart, target, outs)
        for key, b in buttons.items():
            b.click(lambda k=key: gr.Tabs(selected=k), None, tabs)
        close_gate(main)
    return demo


def launch(**kwargs):
    demo = build()
    if _THEME_IN_LAUNCH:
        kwargs.update(theme=_theme(), css=CSS)
    if not _HEAD_IN_BLOCKS and "head" in inspect.signature(gr.Blocks.launch).parameters:
        kwargs["head"] = usage_head("gp-sentinel")
    return demo.launch(**kwargs)


if __name__ == "__main__":
    # On Render, listen on the port it gives us and accept outside visitors; on a laptop, run as normal.
    if os.environ.get("PORT"):
        launch(server_name="0.0.0.0", server_port=int(os.environ["PORT"]))
    else:
        launch()
