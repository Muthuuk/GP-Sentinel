"""Requirement-to-test tracing (the V model's horizontal links).

Every requirement names the hazard it controls and the test that checks it. tests/test_trace.py
fails if a named test does not exist, so requirements and tests cannot drift apart.
"""
REQUIREMENTS = [
    # id, requirement, hazard, test in tests/
    ("R1", "Eligibility comes from the dated season table, not from the AI", "H9", "test_eligibility_examples"),
    ("R2", "Warn when the season table is unsigned or out of date", "H9", "test_table_warning"),
    ("R3", "Invite, then at most two reminders 14 days apart, then the phone or letter list", "H4", "test_reminder_sequence"),
    ("R4", "A patient who says no is never messaged again this season", "H4", "test_declined_never_messaged"),
    ("R5", "Housebound and care home patients go to the home-visit list, never invited in", "H5", "test_housebound_to_home_visit"),
    ("R6", "Patients with no mobile or email go straight to the phone or letter list", "H6", "test_no_contact_to_phone_list"),
    ("R7", "No message reaches the outbox without staff approval", "H7", "test_unapproved_not_sent"),
    ("R8", "Audit log changes are detected", "M6", "test_audit_tamper_detected"),
    ("R9", "Vulnerable tiers follow the fixed, visible rules", "M1", "test_vulnerable_tiers"),
    ("R10", "Only invented patients: references are SYN-, never NHS numbers", "H8", "test_synthetic_only"),
    ("R12", "Results are read by a fixed, visible table, with the right edge for every range", "H11", "test_result_boundaries"),
    ("R13", "No colours for children or pregnant patients, whose ranges differ", "H11", "test_ranges_adults_only"),
    ("R14", "3D body, graphs and table all show the same newest readings", "H11", "test_pictures_match_table"),
    ("R15", "3D pictures and tour videos load from this app only, so they work on NHS networks", "H12", "test_assets_are_local"),
    ("R16", "Stored open-data figures agree with their own published counts", "H10", "test_open_data_adds_up"),
    ("R17", "Fixed rules decide above, below and rising faster, with the right edges", "H10", "test_trend_rules"),
    ("R18", "Every open-data figure shows its date and source", "H10", "test_trends_show_date_and_source"),
    ("R19", "Newest flu weeks are used when valid; otherwise the stored copy, marked as such", "H10", "test_flu_live_or_stored"),
    ("R20", "Emergency wording always gives the 999 or 111 reply at once and alerts the duty GP", "H1", "test_checkin_red_words"),
    ("R21", "Unknown words are never sorted as fine; words can only raise a level", "H2", "test_checkin_never_lowers"),
    ("R22", "'No chest pain' is not read as chest pain, but 'no better, chest pain' is", "H3", "test_checkin_negation"),
    ("R23", "An open case closes only when staff record an outcome; not reached stays open", "H1", "test_checkin_only_staff_close"),
    ("R24", "Silence and missing contact details lead to a phone call; nothing is sent without approval", "H6", "test_checkin_silence_is_not_fine"),
    ("R25", "A patient's words cannot change the page", "H2", "test_checkin_text_is_escaped"),
    ("R26", "The patient's choices are enforced across the app", "H14", "test_choice_is_enforced"),
    ("R27", "An emergency is never blocked by a choice or a flood of messages", "H15", "test_flood_never_blocks_an_emergency"),
    ("R28", "A changed or forged consent entry is detected and refused", "H14", "test_consent_chain_detects_tampering"),
    ("R29", "The chain holds no personal or health details", "H14", "test_chain_holds_nothing_personal"),
    ("R30", "A patient can be forgotten, but not while a reply needs a person", "H15", "test_forget_me"),
    ("R31", "All six demonstration attacks are stopped", "H16", "test_attacks_are_stopped"),
    ("R32", "The trust score follows the published model and every claim has evidence", "all", "test_trust_score_is_honest"),
    ("R33", "Every VirtualMDT-Rx example case gives its known right answer inside this app", "H17", "test_team_suite"),
    ("R34", "A stop never comes with a draft; the clinician decides and is recorded", "H17", "test_team_never_prescribes"),
    ("R35", "A blank is never read as none, and warning signs in the patient's words are caught", "H18", "test_team_missing_facts"),
    ("R36", "A practice patient's question is asked only with their permission", "H14", "test_team_needs_permission"),
    ("R11", "Acceptance targets T1 to T9 all pass", "all", "test_acceptance_targets"),
]
