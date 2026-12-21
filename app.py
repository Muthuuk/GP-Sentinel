"""GP-Sentinel web app.  Run:  python app.py   (Render, Colab or a laptop)

Research demonstrator on invented data. NOT a medical device. Do not enter real patient details.
No message is ever sent: approved messages go to an on-screen demo outbox only.
"""
from __future__ import annotations

import copy
import inspect
import os

import gradio as gr
import pandas as pd

from gpsentinel import __version__, card3d
from gpsentinel.consent import close_gate, open_gate
from gpsentinel.flu_rules import SEASON, table_warning
from gpsentinel.flu_tracker import DECLINED, HOME, PHONE, FluSeason
from gpsentinel.registers import flu_register, vulnerable_register
from gpsentinel.synthetic import practice
from gpsentinel.trace import REQUIREMENTS

VIRTUALMDT_URL = "https://virtualmdt-rx.onrender.com"
DOI = "10.5281/zenodo.25505504"      # Zenodo DOI of the v0.1.0 release
PATIENTS = practice()                 # the invented practice, built once; each visitor gets their own copy of the season

# Shared video for all the AI agent apps (why AI agents, benefits and safety, with Trust-Sentinel). "" hides it.
WHY_AGENTS_VIDEO_ID = "k60rONKJUDI"
# This app's own guided tour (planned for v0.4). "" hides it.
TOUR_VIDEO_ID = ""

HAZARDS = pd.DataFrame([
    ("H1", "An emergency reply sits unread", "v0.2: instant 999/111 reply and duty-GP alert"),
    ("H2", "Rules miss worrying wording", "v0.2: AI can raise but never lower a level"),
    ("H3", "\"No chest pain\" read as chest pain", "v0.2: negation handling with its own tests"),
    ("H4", "Patient messaged too often, or after saying no", "Invite + 2 reminders maximum; declined patients locked out (T1, T3)"),
    ("H5", "Housebound patient keeps getting \"come in\" invites", "Home-visit list instead (T2)"),
    ("H6", "Patient with no phone or email is missed", "Phone or letter list from the start (T4)"),
    ("H7", "Message goes out without a human seeing it", "Every weekly batch needs staff approval (T7)"),
    ("H8", "Real patient data entered", "Invented practice only; nothing typed in is stored"),
    ("H9", "Wrong season rules", "Dated season table with sign-off warning"),
    ("H10", "Open-data figures misread", "v0.3: dates, sizes and comparisons shown on every card"),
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


def video_html(video_id: str, title: str) -> str:
    """A responsive YouTube player with a plain link underneath, in case a network blocks embedded video."""
    return ('<div style="max-width:760px;margin:0 auto"><div style="position:relative;padding-top:56.25%">'
            f'<iframe src="https://www.youtube-nocookie.com/embed/{video_id}?rel=0" title="{title}" loading="lazy" '
            'allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen '
            'style="position:absolute;inset:0;width:100%;height:100%;border:0;border-radius:10px"></iframe></div>'
            f'<p style="text-align:center">Cannot see the video? <a href="https://youtu.be/{video_id}" target="_blank" '
            'rel="noopener">Watch it on YouTube</a>.</p></div>')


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


# ------------------------------------------------------------------ the app
def build() -> gr.Blocks:
    extra = {} if _THEME_IN_LAUNCH else {"theme": _theme(), "css": CSS}
    if _HEAD_IN_BLOCKS:
        extra["head"] = usage_head("gp-sentinel")
    with gr.Blocks(title="GP-Sentinel", **extra) as demo:
        main = open_gate("GP-Sentinel", banner=False)
        with gr.Row(elem_classes=["gs-bar"]):
            gr.Markdown(f"# GP-Sentinel\nFlu vaccines, vulnerable-patient check-ins and safer prescribing for GP surgeries · v{__version__}")
        gr.HTML("<div class='gs-warn'>Research demonstrator on an invented practice. Not a medical device. "
                "Do not enter real patient details. No message is ever sent.</div>")
        season = gr.State(None)

        with gr.Tabs() as tabs:
            # ---------------------------------------------------------- HOME
            with gr.Tab("Home", id="home"):
                if TOUR_VIDEO_ID:
                    with gr.Accordion("▶ New here? Watch the guided tour", open=True):
                        gr.HTML(video_html(TOUR_VIDEO_ID, "GP-Sentinel: guided tour"))
                if WHY_AGENTS_VIDEO_ID:
                    with gr.Accordion("▶ Why AI agents? Benefits and safety, with Trust-Sentinel", open=False):
                        gr.HTML(video_html(WHY_AGENTS_VIDEO_ID, "Why AI agents? Benefits and safety"))
                gr.Markdown("### Choose what you want to do")
                tiles = [("flu", "💉  Flu vaccine tracker", "t-flu"), ("reg", "👥  Practice registers", "t-reg"),
                         ("chk", "💬  Check-ins for vulnerable patients", "t-chk"), ("rx", "💊  Prescription with Virtual MDT", "t-rx"),
                         ("trd", "📈  Local and national health trends", "t-trd"), ("gov", "🛡️  About and governance", "t-gov")]
                buttons = {}
                for row in (tiles[:3], tiles[3:]):
                    with gr.Row(elem_classes=["gs-tiles"]):
                        for key, label, cls in row:
                            buttons[key] = gr.Button(label, elem_classes=["gs-tile", cls])
                gr.Markdown("GP-Sentinel keeps two lists up to date that surgeries easily lose track of: who still needs a flu "
                            "vaccine, and how the most vulnerable patients are coping at home. It drafts plain-English messages "
                            "for a staff member to approve, and hands prescribing questions to VirtualMDT-Rx. "
                            "Fixed safety rules come first, the AI second, and a person always signs off.")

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
                            "see and change, not from the AI. Check-ins start in version 0.2.")
                with gr.Tabs():
                    with gr.Tab("Vulnerable patients"):
                        gr.Dataframe(vr, wrap=True, interactive=False)
                    with gr.Tab("Flu-eligible patients"):
                        gr.Dataframe(fr, interactive=False)

            # ---------------------------------------------------------- LATER MODULES
            with gr.Tab("Check-ins", id="chk"):
                gr.Markdown("### Coming in version 0.2\nRegular short check-ins for vulnerable patients by text or email. "
                            "Replies are sorted by fixed safety rules first: **red** replies (for example \"fell and can't get up\") "
                            "get an instant message to call 999 and an alert to the duty GP; **amber** replies get a same-day phone "
                            "call; no reply gets a phone call. The AI can only make a reply more urgent, never less.")
            with gr.Tab("Prescription with Virtual MDT", id="rx"):
                gr.Markdown("### Prescription with Virtual MDT\nWhen a flu review or a check-in raises a medicines question, "
                            "VirtualMDT-Rx convenes a virtual team of expert agents (pharmacist, allergy, guidance and specialists "
                            "as needed) to check the draft prescription. The clinician always decides. From version 0.3, "
                            "GP-Sentinel will prepare the invented case for you to copy across.")
                gr.Button("💊  Open VirtualMDT-Rx in a new tab", link=VIRTUALMDT_URL, variant="primary")
            with gr.Tab("Health trends", id="trd"):
                gr.Markdown("### Coming in version 0.3\nPublished, whole-population figures (never patient records) showing which "
                            "health problems keep coming back in North Leeds (Alwoodley) compared with Leeds, West Yorkshire and "
                            "England: long-term conditions from the GP quality data, repeat antibiotic prescribing, flu uptake, "
                            "winter illness and deprivation. Every figure shows its date and source.")

            # ---------------------------------------------------------- GOVERNANCE
            with gr.Tab("About and governance", id="gov"):
                gr.Markdown(f"### Safety by design\nGP-Sentinel v{__version__} · Cite as: Ramachandran, M. (2026). GP-Sentinel. "
                            f"Zenodo. [https://doi.org/{DOI}](https://doi.org/{DOI})\n\nHazards and the controls in this version:")
                gr.Dataframe(HAZARDS, wrap=True, interactive=False)
                gr.Markdown("### Requirements and the test that checks each one (V model)")
                gr.Dataframe(pd.DataFrame(REQUIREMENTS, columns=["id", "requirement", "hazard", "test"]), wrap=True, interactive=False)
                gr.Markdown(f"### Flu season table\nSource: {SEASON['source']}. Checked by: {SEASON['checked_by']}.")
                gr.Markdown("### Audit log (this visit only; patients shown as fingerprints, never names)")
                audit = gr.Dataframe(interactive=False)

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
