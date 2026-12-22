"""Verification side of the V model. Each test name is listed in gpsentinel/trace.py."""
from datetime import date, timedelta

import pytest

from gpsentinel import flu_rules
from gpsentinel.audit import AuditLog
from gpsentinel.evaluate import evaluate
from gpsentinel.flu_rules import cohort_for, table_warning
from gpsentinel.flu_tracker import DECLINED, HOME, INVITED, PHONE, REMINDED1, REMINDED2, FluSeason
from gpsentinel.registers import vulnerable_tier
from gpsentinel.synthetic import practice
from gpsentinel import results, trends, view3d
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
