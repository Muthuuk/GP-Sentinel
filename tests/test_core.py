"""Verification side of the V model. Each test name is listed in gpsentinel/trace.py."""
import copy
from datetime import date, timedelta

import pytest

from vmdt.audit import AuditLog as TeamLog
from vmdt.cases import SUITE

from gpsentinel import flu_rules
from gpsentinel.audit import AuditLog
from gpsentinel.evaluate import evaluate
from gpsentinel.flu_rules import cohort_for, table_warning
from gpsentinel.flu_tracker import DECLINED, HOME, INVITED, PHONE, REMINDED1, REMINDED2, FluSeason
from gpsentinel.registers import vulnerable_tier
from gpsentinel.synthetic import practice
from gpsentinel import attacks, checkins, prescribing, results, sovereignty as sov, trends, trust, view3d
from gpsentinel.results import ACT, OK, WATCH


def person(**kw):
    """One invented patient with safe defaults; tests change only what they need."""
    base = dict(nhs_ref="SYN-T0001", name="Test Person", sex="F", dob=date(1950, 5, 1), age=76, pregnant=False,
                clinical_risk=False, carer=False, contact_immuno=False, care_home=False, housebound=False,
                frailty="fit", lives_alone=False, discharged_days_ago=None, contact="mobile",
                flu_last_season=True, keenness=0.99)   # 0.99 = an invented patient who never books
    base.update(kw)
    return base


@pytest.mark.parametrize("kw,expected", [
    (dict(dob=date(1962, 3, 1)), "age65"),                      # turns 65 on 1 March 2027, before the 31 March cut-off
    (dict(dob=date(1962, 4, 15)), None),                        # turns 65 in April 2027: too late this season
    (dict(dob=date(1990, 1, 1), pregnant=True), "pregnant"),
    (dict(dob=date(2023, 8, 31)), "child_2_3"),                 # 3 on 31 August 2026
    (dict(dob=date(2024, 9, 1)), None),                         # turns 2 during the season: not in the national programme
    (dict(dob=date(2015, 1, 1)), None),                         # healthy school-age child: vaccinated in school
    (dict(dob=date(2015, 1, 1), clinical_risk=True), "child_risk"),
    (dict(dob=date(1980, 1, 1), clinical_risk=True), "adult_risk"),
    (dict(dob=date(1980, 1, 1), carer=True), "carer"),
    (dict(dob=date(1940, 1, 1), care_home=True), "care_home"),
])
def test_eligibility_examples(kw, expected):
    c = cohort_for(person(**kw))
    assert (c.key if c else None) == expected


def test_table_warning(monkeypatch):
    assert "not been signed off" in table_warning(date(2026, 10, 1))
    monkeypatch.setitem(flu_rules.SEASON, "checked_on", date(2026, 3, 1))
    assert table_warning(date(2026, 10, 1)) == ""
    assert "out of date" in table_warning(date(2027, 9, 30))


def run_weeks(s, n, approve=True):
    for _ in range(n):
        s.advance_week()
        if approve:
            s.approve()


def test_reminder_sequence():
    s = FluSeason([person()])
    run_weeks(s, 6)                       # group opens 1 Oct; invite sent in the week it opens
    r = s.rec["SYN-T0001"]
    assert r["status"] in (INVITED, REMINDED1)
    run_weeks(s, 8)
    assert r["messages"] == 3 and r["status"] == PHONE
    run_weeks(s, 6)
    assert len(s.outbox) == 3            # never a fourth message
    gaps = [(b["sent"] - a["sent"]).days for a, b in zip(s.outbox, s.outbox[1:])]
    assert all(g >= 14 for g in gaps)


def test_declined_never_messaged():
    s = FluSeason([person()])
    run_weeks(s, 6)
    s.record_decline("SYN-T0001")
    before = len(s.outbox)
    run_weeks(s, 10)
    assert s.rec["SYN-T0001"]["status"] == DECLINED and len(s.outbox) == before


def test_housebound_to_home_visit():
    s = FluSeason([person(housebound=True, keenness=0.99)])
    run_weeks(s, 7)
    assert not s.outbox
    assert s.rec["SYN-T0001"]["status"] in (HOME, "vaccinated")


def test_no_contact_to_phone_list():
    s = FluSeason([person(contact="none")])
    run_weeks(s, 7)
    assert not s.outbox and s.rec["SYN-T0001"]["status"] in (PHONE, "vaccinated")


def test_unapproved_not_sent():
    s = FluSeason([person(), person(nhs_ref="SYN-T0002")])
    run_weeks(s, 7, approve=False)
    assert not s.outbox and len(s.pending) == 2   # drafted once each, held until approved, not duplicated
    s.approve()
    assert len(s.outbox) == 2


def test_audit_tamper_detected():
    a = AuditLog(salt="x")
    a.add(date(2026, 10, 1), "nurse", "approved", "3 messages", "SYN-1")
    a.add(date(2026, 10, 2), "nurse", "approved", "4 messages")
    assert a.verify()
    assert "SYN-1" not in str(a.entries)          # patient appears only as a fingerprint
    a.entries[0]["detail"] = "changed"
    assert not a.verify()


@pytest.mark.parametrize("kw,tier", [
    (dict(care_home=True), 1), (dict(housebound=True), 1), (dict(frailty="severe"), 1),
    (dict(discharged_days_ago=10), 1), (dict(discharged_days_ago=45), None),
    (dict(frailty="moderate"), 2), (dict(lives_alone=True, clinical_risk=True), 2),
    (dict(lives_alone=True), 3), (dict(), None),
])
def test_vulnerable_tiers(kw, tier):
    assert vulnerable_tier(person(**kw)) == tier


def test_synthetic_only():
    ps = practice()
    assert len(ps) == 2000 and all(p["nhs_ref"].startswith("SYN-") for p in ps)
    assert practice()[5] == ps[5]                 # same seed, same invented practice


def test_acceptance_targets():
    failed = [c for c, _, ok in evaluate() if not ok]
    assert not failed, failed


@pytest.mark.parametrize("key,value,kw,expected", [
    ("bp", (139, 89), {}, OK), ("bp", (140, 80), {}, WATCH), ("bp", (130, 90), {}, WATCH),
    ("bp", (149, 89), dict(age=80), OK), ("bp", (150, 80), dict(age=80), WATCH),
    ("bp", (180, 90), {}, ACT), ("bp", (150, 120), {}, ACT), ("bp", (88, 62), {}, WATCH),
    ("spo2", 96, {}, OK), ("spo2", 95, {}, WATCH), ("spo2", 92, {}, WATCH), ("spo2", 91, {}, ACT),
    ("hb", 120, {}, OK), ("hb", 119, {}, WATCH), ("hb", 129, dict(sex="M"), WATCH), ("hb", 99, {}, ACT),
    ("chol", 3.9, {}, OK), ("chol", 4.0, {}, WATCH), ("chol", 7.5, {}, WATCH), ("chol", 7.6, {}, ACT),
    ("hba1c", 41, {}, OK), ("hba1c", 42, {}, WATCH), ("hba1c", 75, {}, ACT),
    ("egfr", 60, {}, OK), ("egfr", 59, {}, WATCH), ("egfr", 29, {}, ACT),
])
def test_result_boundaries(key, value, kw, expected):
    assert results.status(key, value, person(**kw)) == expected


def test_ranges_adults_only():
    assert results.readable_by_rules(person(age=17)) and results.readable_by_rules(person(age=30, pregnant=True))
    assert results.readable_by_rules(person(age=18)) == ""
    import app
    child = next(p for p in app.PATIENTS if p["age"] < 18)
    _, body, graphs, table = app.show_results(child["nhs_ref"])
    assert body == "" and graphs == "" and table.empty


def test_pictures_match_table():
    p = next(p for p in practice() if p["age"] >= 65)
    last = results.table(p).iloc[:, -2]
    body, graphs = view3d.body(p), view3d.graphs(p)
    for r, shown in zip(results.latest(p), last):
        assert r["value"] == shown and shown in body and f'{shown} <small>' in graphs
    assert results.results_for(p) == results.results_for(p)      # same patient, same results every time


def test_assets_are_local():
    for f in ("body3d.html", "towers3d.html"):
        html = (view3d.STATIC / f).read_text(encoding="utf-8").replace("http://www.w3.org/2000/svg", "")
        assert "http://" not in html and "https://" not in html
    assert (view3d.STATIC / "three.min.js").stat().st_size > 100_000
    for name in ("gp-sentinel-tour", "ai-healthcare-overview"):
        assert (view3d.MEDIA / f"{name}.mp4").stat().st_size > 100_000 and (view3d.MEDIA / f"{name}-poster.jpg").exists()


def test_patient_text_cannot_break_the_picture():
    assert "</script><b>" not in view3d._frame("body3d.html", {"x": "</script><b>"}, "t", 1).split("srcdoc=")[1][:200000].replace("&lt;", "<").split("const D=")[1].split(";")[0]


def test_examples_exist():
    assert len(results.examples(practice())) == 5


def test_open_data_adds_up():
    """Percent and count imply a list size. Conditions counted over the same ages must imply the same one."""
    for who, slack in (("practice", 0.004), ("england", 0.0005)):
        for i, year in enumerate(trends.DATA["years"]):
            sizes = {}
            for c in trends.DATA["conditions"]:
                if c[who][i] is not None:
                    sizes.setdefault(c["ages"], []).append(100 * c[who + "_count"][i] / c[who][i])
            for ages, s in sizes.items():
                assert max(s) / min(s) - 1 < slack, (who, year, ages, s)
    for c in trends.DATA["conditions"]:
        assert c["low"] < c["practice"][-1] < c["high"] and c["indicator_id"]
        assert (c["practice"][2] is None) == (c["england"][2] is None)


def test_trend_rules():
    base = dict(practice=[5.0, 6.0], england=[5.0, 5.4], low=5.5, high=6.5)
    assert trends.verdict(base) == trends.FLAG
    assert trends.verdict(base | dict(england=[4.0, 5.4])) == trends.HIGH          # England rose more
    assert trends.verdict(base | dict(practice=[5.6, 6.0], england=[5.4, 5.4])) == trends.HIGH    # rise could be chance
    assert trends.verdict(base | dict(england=[5.0, 5.5])) == trends.SAME == trends.verdict(base | dict(england=[5.0, 6.5]))
    assert trends.verdict(base | dict(england=[5.0, 6.6])) == trends.LOW
    assert trends.change([None, 2.0, 3.5]) == 1.5


def test_trends_show_date_and_source(monkeypatch):
    monkeypatch.setitem(trends._CACHE, "at", float("inf"))        # no internet call in this test
    for s in trends.DATA["sources"].values():
        assert s["url"].startswith("https://") and s["published"]
    page = trends.other_cards() + trends.flu(date(2026, 12, 22))
    for key in ("antibiotics", "deprivation", "uptake", "admissions"):
        assert trends.DATA["sources"][key]["published"] in page and trends.DATA["sources"][key]["url"] in page
    assert "not adjusted for age" in trends.summary() and "Stored copy" in page and "weeks old" not in page
    assert "weeks old" in trends.flu(date(2027, 2, 1))


def test_flu_live_or_stored(monkeypatch):
    row = dict(age="all", geography="England", in_reporting_delay_period=False)
    good = lambda url: dict(results=[row | dict(date="2026-12-07", metric_value=13.9), row | dict(date="2026-12-14", metric_value=11.1),
                                     row | dict(date="2026-12-21", metric_value=2.0, in_reporting_delay_period=True)])

    def fresh(download):
        monkeypatch.setattr(trends, "_CACHE", {"at": 0.0, "weeks": None})
        return trends.flu_weeks(date(2026, 12, 23), download)

    weeks, live = fresh(good)
    assert live and weeks[-1] == dict(week="2026-12-14", rate=11.1)               # the unfinished week is left out
    def down(url):
        raise OSError("no internet")
    old = lambda url: dict(results=[row | dict(date="2026-10-05", metric_value=2.1)])
    odd = lambda url: dict(results=[row | dict(date="2026-12-14", metric_value=9999)])
    for bad in (down, old, odd, lambda url: {}):
        assert fresh(bad) == (trends.DATA["flu_admissions"], False)


def test_card_text_is_dark_in_dark_mode():
    assert ".hr-card p" in view3d.CSS and "color:#1d2733 !important" in view3d.CSS and view3d.CSS in trends.CSS


FINE = checkins.FINE


def level(text, choice=FINE):
    return checkins.triage(choice, text)["level"]


@pytest.mark.parametrize("text", [
    "chest pain", "CHEST PAIN!!!", "bit of pain in my chest", "my chest feels tight", "I can't breathe", "I can’t get my breath", "very breathless today",
    "fell in the kitchen and cant get up", "I'm on the floor", "my face has dropped on one side", "slurred speech since lunch", "I cant move my left arm",
    "it wont stop bleeding", "coughing up blood", "I passed out this morning", "my tongue is swollen", "took too many tablets",
    "I'm fine but my husband says my speech is slurred", "all good thanks, chest pain though", "my chest pain has not gone"])
def test_checkin_red_words(text):
    c = checkins.CheckIns(practice())
    ref = next(iter(c.rec))
    c.reply(ref, FINE, text)
    assert c.rec[ref]["status"] == checkins.OPEN_RED and c.rec[ref]["thread"][-1] == ("auto", checkins.AUTO["red"])
    assert any(e["action"] == "duty GP alerted" for e in c.audit.entries) and "Duty GP alert" in checkins.desk(c)


def test_checkin_crisis_reply():
    """Any sign of suicidal thoughts gets the caring 999 and 111 reply, whatever button was pressed or 'no' was used."""
    for text in ("I don't want to be here anymore", "no I dont want to live", "I think about suicide", "no point going on"):
        t = checkins.triage(FINE, text)
        assert t["level"] == checkins.RED and t["crisis"]
    assert "111" in checkins.AUTO["crisis"] and "999" in checkins.AUTO["crisis"]


@pytest.mark.parametrize("text,expected", [
    ("No chest pain, feeling fine", 0), ("I have not had any chest pain", 0), ("I'm not breathless", 0), ("no chest pain or breathlessness", 0), ("I haven't fallen", 0),
    ("No, chest pain", 2), ("no better chest pain", 2), ("not good chest pain", 2), ("no i have chest pain", 2), ("no pain today chest pain yesterday", 2),
    ("no pain but my face has dropped", 2)])
def test_checkin_negation(text, expected):
    assert level(text) == expected


def test_checkin_never_lowers():
    for text in ("banana", "I am not fine", "no good", "chestpain", "qwerty", "не могу дышать", "mujhe dard hai", "मुझे सांस नहीं आ रही", "😭", "???x"):
        assert level(text) == checkins.AMBER, text
    assert level("") == checkins.GREEN and level("Not too bad thanks") == checkins.GREEN
    assert level("", checkins.HELP) == level("all fine", checkins.CALL) == checkins.AMBER
    assert level("chest pain", checkins.HELP) == checkins.RED and level("", None) == checkins.AMBER


def test_checkin_only_staff_close():
    c = checkins.CheckIns(practice())
    ref = next(iter(c.rec))
    c.reply(ref, FINE, "chest pain")
    c.reply(ref, FINE, "I am fine now")
    assert c.rec[ref]["status"] == checkins.OPEN_RED and "999" in c.rec[ref]["thread"][-1][1]
    c.reply(ref, checkins.HELP, "")
    assert c.rec[ref]["status"] == checkins.OPEN_RED and "chest pain" in c.rec[ref]["why"]
    assert not c.close(ref, checkins.NOT_REACHED) and c.rec[ref]["status"] == checkins.OPEN_RED
    assert not c.close(ref, "") and c.close(ref, checkins.OUTCOMES[0]) and c.rec[ref]["status"] == checkins.CLOSED
    c.reply(ref, FINE, "I feel dizzy")                       # a new worry opens the case again
    assert c.rec[ref]["status"] == checkins.OPEN_AMBER and c.audit.verify()


def test_checkin_silence_is_not_fine():
    c = checkins.CheckIns(practice())
    assert c.todo() == [] and all(not r["thread"] for r in c.rec.values())      # nothing goes out before approval
    n = c.send()
    assert n + c.count(checkins.NO_CONTACT) == len(c.rec) and c.count(checkins.NO_CONTACT) > 0 and c.send() == 0
    c.others_reply()
    quiet = c.count(checkins.WAITING)
    assert c.end_of_day() == quiet > 0 and c.count(checkins.NO_REPLY) == quiet and c.count(checkins.WAITING) == 0
    order = [checkins.TODO.index(c.rec[x]["status"]) for x in c.todo()]
    assert order == sorted(order) and len(c.table()) == len(order)


def test_checkin_text_is_escaped():
    c = checkins.CheckIns(practice())
    ref = next(iter(c.rec))
    c.reply(ref, None, "<img src=x onerror=alert(1)>")
    assert "<img" not in checkins.phone(c, ref) + checkins.case(c, ref)


def test_trend_explorer():
    for c in trends.DATA["conditions"]:
        assert "Questions you could ask" in trends.explore(c["key"], trends.READERS[0])
        assert f"{c['practice_count'][-1]:,} patients" in trends.explore(c["key"], trends.READERS[1])
    assert "201 larger" in trends.explore("bp", trends.READERS[1])


# ------------------------------------------------------------------ patient sovereignty, security and trust
def clinic():
    c = checkins.CheckIns(practice())
    return c, next(r for r in c.rec if c.by_ref[r]["contact"] == "mobile")


def test_choice_is_enforced():
    c, ref = clinic()
    c.rights.choose(ref, "checkins", False)
    c.send()
    assert not c.rec[ref]["thread"] and ref in c.todo()                 # no message, but a phone call: never left out
    c.reply(ref, checkins.HELP, "run out of tablets")
    rx = checkins.OUTCOMES[4]
    assert c.needs_permission(ref, rx) == "prescribing" and not c.close(ref, rx) and c.rec[ref]["status"] == checkins.OPEN_AMBER
    c.rights.choose(ref, "prescribing", True)
    assert c.close(ref, rx) and c.rights.history(ref)[-1]["action"] == sov.USED
    c.rights.choose(ref, "prescribing", False)
    assert not c.rights.allowed(ref, "prescribing")                     # a change of mind works straight away


def test_flood_never_blocks_an_emergency():
    c, ref = clinic()
    c.rights.choose(ref, "checkins", False)
    for i in range(100):
        c.reply(ref, FINE, "hello")
    assert sum(w == "patient" for w, _ in c.rec[ref]["thread"]) == checkins.MAX_ANSWERS
    c.reply(ref, FINE, "chest pain")
    assert c.rec[ref]["status"] == checkins.OPEN_RED and c.rec[ref]["thread"][-1][1] == checkins.AUTO["red"]
    assert c.rights.history(ref)[-1]["action"] == sov.EMERGENCY


def test_consent_chain_detects_tampering():
    c, ref = clinic()
    r = c.rights
    assert r.choose(ref, "research", True) and r.choose(ref, "social", True) and all(r.check().values())
    for node in sov.NODES:                                              # whichever party cheats, the other two win
        assert r.tamper(node) and [n for n, ok in r.check().items() if not ok] == [node]
        assert r.allowed(ref, "social") and r.repair() == [node] and all(r.check().values())
    r.copies["Surgery"].pop()                                           # deleting an entry is noticed as well
    assert not r.check()["Surgery"] and r.repair() == ["Surgery"]
    thief, _ = sov.new_key()
    assert not r.choose(ref, "research", False, key=thief) and r.allowed(ref, "research")
    r.tamper("Surgery"), r.tamper("Patient")                            # two bad copies: stop, never guess
    with pytest.raises(RuntimeError):
        r.check()
    assert "stop and investigate" in sov.picture(r, ref)


def test_emergency_works_even_when_the_chain_is_broken():
    c, ref = clinic()
    c.rights.choose(ref, "research", True)
    c.rights.tamper("Surgery"), c.rights.tamper("Patient")
    assert not c.rights.allowed(ref, "research") and not c.rights.choose(ref, "social", True)      # no trust, no sharing
    c.reply(ref, FINE, "chest pain")
    assert any(e["action"] == "consent chain not updated" for e in c.audit.entries)
    assert c.rec[ref]["status"] == checkins.OPEN_RED and c.rec[ref]["thread"][-1][1] == checkins.AUTO["red"]


def test_surgery_cannot_sign_for_the_patient():
    c, ref = clinic()
    r = c.rights
    assert not r._add(r.identity(ref), sov.GRANT, "social", r._surgery_key) and not r.history(ref)


def test_chain_holds_nothing_personal():
    c, ref = clinic()
    c.reply(ref, None, "chest pain")
    c.opened(ref)
    text = str(c.rights.copies).lower()
    p = c.by_ref[ref]
    assert c.rights.history(ref) and not any(w in text for w in (ref.lower(), p["name"].lower(), "chest", str(p["dob"])))
    assert set(c.rights.history(ref)[0]) == {"n", "when", "who", "action", "purpose", "prev", "signature", "hash"}


def test_forget_me():
    c, ref = clinic()
    c.reply(ref, None, "chest pain")
    assert not c.forget(ref) and c.rec[ref]["thread"]                   # a person must look first
    c.close(ref, checkins.OUTCOMES[0])
    n = len(c.rights.copies["Patient"])
    assert c.forget(ref) and not c.rec[ref]["thread"] and ref in c.todo()
    assert c.rights.history(ref) == [] and len(c.rights.copies["Patient"]) == n and all(c.rights.check().values())
    assert not c.rights.choose(ref, "research", True) and not c.rights.allowed(ref, "checkins")
    c.reply(ref, None, "I cannot breathe")                              # still helped in an emergency
    assert c.rec[ref]["status"] == checkins.OPEN_RED


@pytest.mark.parametrize("a", attacks.ATTACKS, ids=lambda a: a.name)
def test_attacks_are_stopped(a):
    ok, story = attacks.run(a.name, practice())
    assert ok, story


def test_trust_score_is_honest():
    assert set(trust.ASSESSMENT) == {c["id"] for c in trust.MODEL["controls"]}
    for cid, (status, why) in trust.ASSESSMENT.items():
        assert status in (trust.MET, trust.GAP) and why
        if why.startswith("test_"):
            assert status == trust.MET and why in globals(), why
    total, dims = trust.scores()
    assert 0 < total < 100 and [d["key"] for d in dims] == list("VEGRCSP")
    assert trust.band(75)[1].endswith("High") and trust.band(74)[1].endswith("Developing") and trust.band(49)[1].endswith("Low")
    assert "Not ready for real patients" in trust.score_card() and trust.essential_gaps()


# ------------------------------------------------------------------ prescription with the virtual team
@pytest.mark.parametrize("ref", [c[0].ref for c in SUITE])
def test_team_suite(ref):
    p, expected, must, not_red = next(c for c in SUITE if c[0].ref == ref)
    r = prescribing.run_case(copy.deepcopy(p))
    assert r.outcome == expected and set(must) <= {f.code for f in r.findings}
    assert not set(not_red) & {f.code for f in r.findings if f.level == "RED"}


def test_team_never_prescribes():
    for name in prescribing.EXAMPLES:
        r, log = prescribing.ask_example(name), TeamLog()
        stop = r.outcome in ("RED", "HARD_STOP")
        assert (r.draft is None) == stop
        assert ("APPROVE" in [k for _, k in prescribing.decisions(r)]) == (not stop)
        assert not prescribing.sign_off(r, "APPROVE", "", "clinician", log)[0]                    # nobody named
        assert not stop or not prescribing.sign_off(r, "APPROVE", "MR", "clinician", log)[0]      # nothing to approve
        assert not stop or not prescribing.sign_off(r, "OVERRIDE", "MR", "clinician", log, reason="because")[0]
        ok, _, rec = prescribing.sign_off(r, "REJECT", "MR", "clinician", log)
        assert ok and "MR" not in (rec["clinician"], rec["patient"]) and log.verify()


def test_team_missing_facts():
    p = person(age=80, sex="F")
    ask = lambda meds, allergy=prescribing.UNKNOWN, words="", drug="Nitrofurantoin for urine infection": prescribing.run_case(prescribing.from_practice(p, drug, meds, allergy, words))
    assert "blank" in prescribing.missing(p, "Ibuprofen for pain", [], prescribing.UNKNOWN)
    assert prescribing.missing(p, "Ibuprofen for pain", [prescribing.NO_MEDS, "warfarin"], prescribing.UNKNOWN)
    assert prescribing.missing(person(age=9), "Ibuprofen for pain", [prescribing.NO_MEDS], prescribing.UNKNOWN)
    assert "AL-000" in {f.code for f in ask([prescribing.NO_MEDS]).findings}                      # allergies not recorded: a caution
    assert ask([prescribing.NO_MEDS], words="I have a fever and I am shivering").triage_signals
    r = prescribing.ask(prescribing.from_practice(p, "Nitrofurantoin for urine infection", [prescribing.NO_MEDS], "No allergies (I have checked)", "I feel feverish"))
    assert r.outcome == "AMBER" and "warning sign" in r.headline and not prescribing.sign_off(r, "APPROVE", "MR", "clinician", TeamLog())[0]
    assert ask(["warfarin"], drug="Ibuprofen for pain").outcome == "RED"
    assert ask([prescribing.NO_MEDS], "Penicillin: severe reaction (anaphylaxis)", drug="Pivmecillinam for urine infection").outcome == "RED"
    for q in prescribing.REQUESTS:                                                                # every choice on screen is known to the team
        assert "PH-UNK-001" not in {f.code for f in ask([prescribing.NO_MEDS], drug=q).findings}


def test_team_needs_permission():
    c = checkins.CheckIns(practice())
    ref = next(x for x in c.rec if c.by_ref[x]["contact"] == "mobile")
    args = (c, c.by_ref[ref], "Nitrofurantoin for urine infection", [prescribing.NO_MEDS], prescribing.UNKNOWN)
    before = len(c.rights.history(ref))
    r, why = prescribing.ask_practice(*args)
    assert r is None and "not agreed" in why and len(c.rights.history(ref)) == before
    c.rights.choose(ref, "prescribing", True)
    r, why = prescribing.ask_practice(*args)
    assert r and not why and c.rights.history(ref)[-1]["action"] == sov.USED
    c.rights.choose(ref, "prescribing", False)
    assert prescribing.ask_practice(*args)[0] is None


def test_team_words_are_escaped():
    c = prescribing.from_practice(person(name="<b>x"), "Ibuprofen for pain", ["warfarin"], prescribing.UNKNOWN, "<script>alert(1)</script> fever")
    r = prescribing.run_case(c)
    assert "<script>" not in prescribing.answer(r) + prescribing.room(r) + prescribing.reasons(r)
