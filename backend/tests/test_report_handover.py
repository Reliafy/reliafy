"""A failure report passed between people: who has it, dated notes, attached analyses, the check that will show the
fix worked, something to look at that isn't a failure, and a report moved to the right position."""
from datetime import date, timedelta

import pytest

from backend.maintenance.core.errors import Invalid, LimitReached, NotFound
from backend.maintenance.failure_ranking import put_in, unreported_failures
from backend.maintenance.ops.report_handover import same_person
from backend.maintenance.recent_work import open_reports
from backend.tests.test_maintenance_failure_reports import UID, _file, _plant, api, m  # noqa: F401 - fixtures

ROBIN = {"uid": "u-robin", "name": "Robin Vale", "email": "robin@example.org"}


def _rebuilt(m):  # noqa: F811
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def test_a_report_is_given_to_a_person_and_they_see_it(m):  # noqa: F811
    ids = _plant(m)
    rid = _file(m, ids["pump"], by="Jo")["id"]
    r = m.give_failure_report(rid, "Robin Vale", "Why does it keep losing its seal?", "2030-01-22", to_uid="u-robin", by="Alex")
    assert {k: r["with"][k] for k in ("name", "uid", "note", "due", "by")} == {
        "name": "Robin Vale", "uid": "u-robin", "note": "Why does it keep losing its seal?", "due": "2030-01-22", "by": "Alex"}
    assert r["history"][-1]["change"] == "Given to Robin Vale, by 2030-01-22: Why does it keep losing its seal?"
    # The same again changes nothing; the next person replaces the last.
    assert len(m.give_failure_report(rid, "Robin Vale", "Why does it keep losing its seal?", "2030-01-22")["history"]) == len(r["history"])
    # The question put right: said as that, not as a second hand-over, and kept whole.
    longer = "Why does it keep losing its seal? " + "It's the third since May and the pump beside it lost one too. " * 4
    r = m.give_failure_report(rid, "Robin Vale", longer, "2030-01-22", to_uid="u-robin", by="Alex")
    assert r["history"][-1]["change"] == f"Changed what Robin Vale is asked, by 2030-01-22: {longer.strip()}"
    m.give_failure_report(rid, "Robin Vale", "Why does it keep losing its seal?", "2030-01-22", to_uid="u-robin", by="Alex")
    (row,) = open_reports(m, me=ROBIN)
    assert row["mine"] and row["asked"] == "Why does it keep losing its seal?" and row["next_due"] == "2030-01-22"
    assert (row["with"], row["reported_by"]) == ("Robin Vale", "Jo")
    m.give_failure_report(rid, "Lee Carter", "Sign it off", by="Robin Vale")
    (row,) = open_reports(m, me=ROBIN)
    assert not row["mine"] and row["with"] == "Lee Carter"
    assert m.give_failure_report(rid, "")["with"] is None
    with pytest.raises(Invalid, match="Say who it's for"):
        m.give_failure_report(rid, "", "please look")
    _rebuilt(m)


def test_a_report_isnt_late_with_someone_whose_part_is_done(m):  # noqa: F811
    ids = _plant(m)
    rid = _file(m, ids["pump"], by="Jo", occurred_on="2026-01-01")["id"]
    m.investigate_failure_report(rid, notes="Looked at it", by="Robin Vale")  # before it was given to them
    given = m.give_failure_report(rid, "Robin Vale", "Why this one?", "2026-01-22", to_uid="u-robin", by="Alex")["with"]
    assert "answered" not in given
    assert "answered" not in m.investigate_failure_report(rid, root_cause="Off centre", by="Alex")["with"]  # not by them
    r = m.investigate_failure_report(rid, root_cause="The bush is worn", by="Robin Vale")
    assert r["with"]["answered"]["what"] == "investigated" and r["with"]["due"] == "2026-01-22"
    (row,) = open_reports(m, me=ROBIN)
    # Still theirs, with nothing late and no question left.
    assert row["given"] and row["with"] == "Robin Vale"
    assert (row["asked"], row["given_due"], row["with_due"], row["overdue"]) == ("", None, None, 0)
    # An action of theirs that's open is part of it; the next question starts again.
    r = m.add_corrective_action(rid, "Fit a new bush", owner="Robin Vale")
    assert "answered" not in r["with"]
    r = m.update_corrective_action(rid, r["actions"][0]["id"], status="done", by="Robin Vale")
    assert "answered" in r["with"]
    assert "answered" not in m.give_failure_report(rid, "Robin Vale", "Did it work?", "2026-02-22", to_uid="u-robin", by="Alex")["with"]
    assert m.verify_failure_report(rid, "unclear", by="Robin Vale")["with"]["answered"]["what"] == "checked"
    _rebuilt(m)


def test_your_open_actions_are_yours_on_home_and_come_first(m):  # noqa: F811
    ids = _plant(m)
    mine = _file(m, ids["pump"], "Seal leaking", occurred_on="2026-01-01")["id"]
    _file(m, ids["fan"], "Belt snapped")
    m.add_corrective_action(mine, "Fit the cut-out", owner="robin  vale", due="2026-02-05")
    m.add_corrective_action(mine, "Rewrite the procedure", owner="Alex Reid", due="2026-01-20")
    rows = open_reports(m, me=ROBIN)
    # Newest first otherwise; the older one is Robin's, so it leads, with their own action and its own date.
    assert [r["mine"] for r in rows] == [True, False]
    assert rows[0]["asked"] == "Fit the cut-out" and rows[0]["next_due"] == "2026-02-05" and rows[0]["overdue"] == 1
    # Only an action of theirs: it isn't theirs to see the rest through. Given the report, it is.
    assert rows[0]["given"] is False and rows[0]["actions"] == 2 and rows[0]["actions_late"] == 2
    m.give_failure_report(mine, "Robin Vale", "see it through")
    m.give_failure_report(mine, "Robin Vale", "see it through to the end", due="2030-01-01")
    row = open_reports(m, me=ROBIN)[0]
    assert row["given"] is True and row["given_due"] == {"on": "2030-01-01", "late": False}
    assert row["own_actions"] == [{"what": "Fit the cut-out", "due": {"on": "2026-02-05", "late": True}}]
    # Nobody named: every action's dates, as before.
    assert open_reports(m)[1]["next_due"] == "2026-01-20" and open_reports(m)[1]["overdue"] == 2
    # The hand-over's date is its own, never one more action: one action late, and the report too.
    m.add_corrective_action(mine, "Tell the night shift", owner="Alex Reid", due="2030-02-01")
    for a in m.failure_report(mine)["actions"][:1]:
        m.update_corrective_action(mine, a["id"], status="done")
    m.give_failure_report(mine, "Lee Carter", "agree it", due="2026-01-22")
    row = next(r for r in open_reports(m) if r["id"] == mine)
    assert (row["actions"], row["actions_all"], row["actions_late"], row["actions_due"]) == (2, 3, 1, "2026-01-20")
    assert row["with_due"] == {"on": "2026-01-22", "late": True} and row["overdue"] == 2


@pytest.mark.parametrize("name, uid, same", [
    ("Robin Vale", None, True), ("ROBIN@example.org", None, True), ("Robin", None, False), ("", None, False),
    ("Somebody else", "u-robin", True), ("Robin Vale", "u-other", False)])
def test_who_a_name_is(name, uid, same):
    assert same_person(name, ROBIN, uid) is same


def test_notes_keep_who_and_when_even_on_a_closed_report(m):  # noqa: F811
    ids = _plant(m)
    rid = _file(m, ids["pump"], "Seal leaking", description="Floor wet.")["id"]
    m.note_failure_report(rid, "Tank was empty, seal housing hot.", by="Jo")
    m.set_failure_report_status(rid, "rejected", note="A test")
    r = m.note_failure_report(rid, "Kept the old seal.", by="Robin")
    assert [(n["by"], n["text"], n["on"]) for n in r["notes"]] == [
        ("Jo", "Tank was empty, seal housing hot.", m.today()), ("Robin", "Kept the old seal.", m.today())]
    assert r["description"] == "Floor wet."
    with pytest.raises(Invalid, match="required"):
        m.note_failure_report(rid, "  ")
    _rebuilt(m)


def test_an_analysis_is_attached_and_taken_off(m, monkeypatch):  # noqa: F811
    ids = _plant(m)
    rid = _file(m, ids["pump"])["id"]
    url = "/data/abc?compare=cleaned&run=1"
    r = m.attach_to_failure_report(rid, url, "Seals by cleaning", "comparison", by="Robin")
    (link,) = r["links"]
    assert (link["title"], link["url"], link["kind"], link["by"]) == ("Seals by cleaning", url, "comparison", "Robin")
    assert r["history"][-1]["change"] == "Attached: Seals by cleaning"
    for bad, why in ((url, "already"), ("javascript:alert(1)", "address"), ("//evil.example", "address"), ("", "required")):
        with pytest.raises(Invalid, match=why):
            m.attach_to_failure_report(rid, bad)
    assert m.attach_to_failure_report(rid, "https://example.org/a")["links"][1]["title"] == "https://example.org/a"
    monkeypatch.setattr("backend.maintenance.core.limits.MAX_LINKS_PER_REPORT", 2)
    with pytest.raises(LimitReached):
        m.attach_to_failure_report(rid, "/models/1")
    assert len(m.detach_from_failure_report(rid, link["id"])["links"]) == 1
    with pytest.raises(NotFound):
        m.detach_from_failure_report(rid, "nope")
    _rebuilt(m)


def test_the_check_says_what_will_show_it_worked_and_the_repeats_count_from_it(m):  # noqa: F811
    ids = _plant(m)
    rid = _file(m, ids["pump"], occurred_on="2026-01-18")["id"]
    a = m.add_corrective_action(rid, "Find out why")["actions"][0]["id"]
    m.add_corrective_action(rid, "Fit the cut-out")
    m.update_corrective_action(rid, a, status="done", done_on="2026-01-20")
    r = m.failure_report(rid)
    # One of two done: the count starts at the last one done, and says another is still open.
    assert (r["repeat_check"]["since"], r["repeat_check"]["waiting"]) == ("2026-01-20", 1)
    r = m.plan_report_check(rid, "3,500 hours on line 2 without a leak", due="2026-08-06", since="2026-02-12", by="Robin")
    assert (r["check"]["due"], r["check"]["since"], r["check"]["by"]) == ("2026-08-06", "2026-02-12", "Robin")
    _file(m, ids["pump"], "Leaking again", occurred_on="2026-02-01")  # before the fix was all in
    assert m.failure_report(rid)["repeat_check"]["repeats"] == 0
    _file(m, ids["pump"], "Leaking again", occurred_on="2026-03-01")
    assert m.failure_report(rid)["repeat_check"] | {"latest": None} == {
        "since": "2026-02-12", "set": True, "repeats": 1, "waiting": 1, "same_mode_repeats": 0, "latest": None}
    with pytest.raises(Invalid, match="before the day it counts from"):
        m.plan_report_check(rid, "x", due="2026-01-01", since="2026-02-01")
    assert m.plan_report_check(rid, due="2026-09-01")["check"]["due"] == "2026-09-01"  # only a day to look again
    assert m.plan_report_check(rid, "")["check"] is None
    _rebuilt(m)


def test_checking_again_keeps_the_earlier_check(m):  # noqa: F811
    ids = _plant(m)
    rid = _file(m, ids["pump"], occurred_on="2026-01-18")["id"]
    one = m.verify_failure_report(rid, "unclear", "Too soon: look again in August", "2026-01-20", by="Robin")
    assert one["earlier_checks"] == []
    two = m.verify_failure_report(rid, "worked", "3,600 hours", "2026-08-09", by="Lee")
    assert (two["verification"]["by"], two["verification"]["result"]) == ("Lee", "worked")
    assert [(c["by"], c["verified_on"], c["notes"]) for c in two["earlier_checks"]] == [
        ("Robin", "2026-01-20", "Too soon: look again in August")]
    _rebuilt(m)


def test_how_long_reports_take_to_close(m):  # noqa: F811
    ids = _plant(m)
    for occurred, closed in (("2026-01-01", True), ("2026-02-01", True), ("2026-03-01", False)):
        rid = _file(m, ids["pump"], occurred_on=occurred)["id"]
        if closed:
            m.verify_failure_report(rid, "worked")
            m.set_failure_report_status(rid, "closed")
    got = m.failure_reports(status="all")["closing"]
    assert got["closed"] == 2 and got["median_days"] == 0 and got["longest_days"] == 0  # filed and closed today
    assert m.failure_reports(since="2026-02-15")["closing"] == {"closed": 0, "median_days": None, "longest_days": None}


def test_the_list_says_how_many_arent_failures_and_times_only_the_failures(m):  # noqa: F811
    ids = _plant(m)
    failed = _file(m, ids["pump"], "Seal leaking", occurred_on="2026-01-01")["id"]
    m.set_failure_report_status(_file(m, ids["fan"], "Rattle")["id"], "no_fault_found", "Ran it for an hour: quiet")
    m.verify_failure_report(failed, "worked", verified_on="2026-02-01")
    m.set_failure_report_status(failed, "closed", "")
    got = m.failure_reports(status="all")
    assert got["not_failures"] == 1 and got["undecided"] == 0 and got["closing"]["closed"] == 1
    # Something to look at isn't decided until somebody closes it, one way or the other.
    look = m.file_failure_report(ids["fan"], "Hums", to_look_at=True)["id"]
    got = m.failure_reports(status="all")
    assert (got["not_failures"], got["undecided"]) == (2, 1)
    m.set_failure_report_status(look, "closed", "The guard was loose")
    got = m.failure_reports(status="all")
    assert (got["not_failures"], got["undecided"]) == (2, 0)
    by = {r["title"]: r for r in got["reports"]}
    assert by["Seal leaking"]["failure"] is True and by["Seal leaking"]["closed_on"] == m.today()
    assert by["Rattle"]["failure"] is False and by["Rattle"]["closed_on"] is None


def test_what_changed_says_whose_reports_moved_on(api):  # noqa: F811
    M = "/api/maintenance"
    top = api.post(f"{M}/positions", json={"name": "Pump"}).json()["id"]
    r = api.post(f"{M}/failure-reports", json={"position_id": top, "title": "Seal leaking"}).json()
    api.post(f"{M}/failure-reports/{r['id']}/notes", json={"text": "Tank was empty", "by": "Jo"})
    got = api.get("/api/changes").json()
    (row,) = got["failure_reports"]
    assert row["name"] == "FR-1 · Seal leaking" and row["changes"] == 2 and row["last"] == "Note: Tank was empty"
    assert row["by"] == ["Frances", "Jo (recorded by Frances)"] and row["url"].endswith(f"report={r['id']}")
    assert "1 failure report changed" in got["sentence"] and got["counts"]["failure_reports"] == 1


def test_an_action_done_says_what_was_done_and_how_it_was_checked(m):  # noqa: F811
    ids = _plant(m)
    rid = _file(m, ids["pump"])["id"]
    aid = m.add_corrective_action(rid, "Fit the cut-out")["actions"][0]["id"]
    r = m.update_corrective_action(rid, aid, status="done", done_note="Stopped in 4 s, three times out of three.")
    assert r["actions"][0]["done_note"] == "Stopped in 4 s, three times out of three."
    assert r["history"][-1]["change"] == "Action done: Fit the cut-out (Stopped in 4 s, three times out of three.)"
    # Never said, and nothing sent: no empty field appears.
    bid = m.add_corrective_action(rid, "Tell nights")["actions"][1]["id"]
    assert "done_note" not in m.update_corrective_action(rid, bid, status="done", done_note="")["actions"][1]
    _rebuilt(m)


def test_something_to_look_at_ends_no_life_until_its_confirmed(m):  # noqa: F811
    ids = _plant(m)
    r = _file(m, ids["pump"], "Rattle from the guard", occurred_on="2026-01-18", to_look_at=True, by="Jo")
    assert r["to_look_at"] and not r["life_data"]["counts"] and "to look at" in r["life_data"]["why"]
    assert r["history"][0]["change"] == "Reported as something to look at"
    assert [x["c"] for x in m.life_data(ids["pump"])] == [1]
    # Dealt with: what was found closes it, with no verification to invent.
    with pytest.raises(Invalid, match="what was found"):
        m.set_failure_report_status(r["id"], "closed")
    assert m.set_failure_report_status(r["id"], "closed", note="One loose bolt, tightened.")["status"] == "closed"
    assert [x["c"] for x in m.life_data(ids["pump"])] == [1]
    # Another turns out to be a failure: it counts from then, on the day it occurred.
    b = _file(m, ids["pump"], "Rattle again", occurred_on="2026-02-01", to_look_at=True)
    b = m.confirm_failure_report(b["id"], by="Alex")
    assert b["life_data"]["counts"] and b["life_data"]["on"] == "2026-02-01" and not b["to_look_at"]
    assert [x["c"] for x in m.life_data(ids["pump"])] == [0]
    assert b["can"]["reasons"]  # a failure needs its verification again
    _rebuilt(m)


def test_a_report_moves_to_the_position_its_really_about(m):  # noqa: F811
    ids = _plant(m)
    r = _file(m, ids["area"], "Floor wet", failure_mode_text="Leaks")
    assert r["item"] is None
    moved = m.move_failure_report(r["id"], ids["pump"], by="Alex")
    assert moved["position"]["id"] == ids["pump"] and moved["item"]["id"] == ids["item"]
    assert moved["failure_mode"]["text"] == "Leaks"  # analysed one level up: still nameable from here
    assert moved["history"][-1]["change"] == "Moved from Area to Pump"
    assert [x["c"] for x in m.life_data(ids["pump"])] == [0]
    assert not m.failure_reports(position_id=ids["fan"])["reports"]
    # Somewhere the mode isn't: it's cleared rather than left pointing at another part's.
    away = m.move_failure_report(r["id"], ids["fan"])
    assert away["failure_mode"] is None and away["item"] is None
    _rebuilt(m)


def test_a_duplicate_names_the_other_and_the_other_names_it(m):  # noqa: F811
    ids = _plant(m)
    a = _file(m, ids["pump"], "Leaking at the seal")["id"]
    b = _file(m, ids["area"], "Wet floor", found_by="Sam")["id"]
    m.set_failure_report_status(b, "rejected", note="Same leak", duplicate_of=a)
    assert m.failure_report(b)["rejected"]["duplicate_report"]["label"] == "FR-1"
    (dup,) = m.failure_report(a)["duplicates"]
    assert (dup["label"], dup["title"], dup["found_by"]) == ("FR-2", "Wet floor", "Sam")


def test_what_went_in_since_and_the_failures_nobody_reported(m):  # noqa: F811
    ids = _plant(m)
    r = _file(m, ids["pump"], occurred_on="2026-01-18")
    assert r["fitted_since"] is None and unreported_failures(m, ids["pump"]) == {"total": 0, "failures": []}
    m.replace(ids["pump"], new_item={"name": "Pump unit 8", "serial": "MU-8"}, on="2026-01-18", reason="failure")
    since = m.failure_report(r["id"])["fitted_since"]
    assert (since["item"]["serial"], since["from"]) == ("MU-8", "2026-01-18")
    assert put_in(m, {since["fitment_id"]}) == {since["fitment_id"]: m.actor}  # who recorded it, from the log
    m.replace(ids["pump"], new_item={"name": "Pump unit 9", "serial": "MU-9"}, on="2026-03-01", reason="failure",
              failure_mode_text="Leaks")
    # Asked at the area above it: the one nobody reported, not the one FR-1 is about.
    got = unreported_failures(m, ids["area"])
    assert got["total"] == 1
    (x,) = got["failures"]
    assert (x["on"], x["item"], x["serial"], x["failure_mode"]) == ("2026-03-01", "Pump unit 8", "MU-8", "Leaks")
    assert x["by"] == m.actor is not None  # who took the part off, from the log
    assert x["position"]["id"] == ids["pump"] and [a["id"] for a in x["position"]["path"]] == [ids["plant"], ids["area"]]
    assert unreported_failures(m, ids["area"], until="2026-02-28")["total"] == 0
    # Reported: it's off the list.
    _file(m, ids["pump"], "Leaking again", occurred_on="2026-03-01")
    assert unreported_failures(m, ids["area"])["total"] == 0


def test_something_to_look_at_goes_out_and_comes_back_in_a_sheet_as_no_failure(m):  # noqa: F811
    from backend.maintenance import report_import

    ids = _plant(m)
    r = _file(m, ids["pump"], "Rattle", to_look_at=True)
    (row,) = report_import.export_rows(m, [r["id"]])
    assert row["to_look_at"] == "yes"
    fan = {**row, "id": "", "position": "Plant > Other area > Fan", "item_serial": ""}
    with pytest.raises(Invalid, match="to_look_at"):
        report_import.run(m, [{**fan, "to_look_at": "perhaps"}], dry_run=True)
    (got,) = report_import.run(m, [fan], dry_run=False)["imported"]
    back = m.failure_report(got["id"])
    assert back["to_look_at"] is True
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def test_a_failure_from_the_history_is_reported_on_the_item_that_failed(m):  # noqa: F811
    """A later item is fitted now; the failures were on the ones before it, swapped the same day."""
    pos = m.create_position("Fan belt")["id"]
    m.fit(pos, new_item={"name": "Belt", "serial": "B-1"}, on="2025-01-01")
    m.replace(pos, new_item={"name": "Belt", "serial": "B-2"}, on="2025-06-16", reason="failure", failure_mode_text="Snaps")
    m.replace(pos, new_item={"name": "Belt", "serial": "B-3"}, on="2026-01-14", reason="failure", failure_mode_text="Snaps")
    rows = unreported_failures(m, pos)["failures"]
    mode = m.position(pos)["failure_modes"][0]["id"]
    assert [(x["on"], x["serial"], x["failure_mode_id"]) for x in rows] == [("2026-01-14", "B-2", mode), ("2025-06-16", "B-1", mode)]
    for x in rows:
        r = m.file_failure_report(pos, "Snapped", occurred_on=x["on"], failure_mode_id=x["failure_mode_id"])
        assert r["item"]["serial"] == x["serial"] == r["life_data"]["item"]["serial"]
        assert r["failure_mode"]["text"] == "Snaps"
    assert unreported_failures(m, pos)["total"] == 0
    # Another day: the item that was there then. Moved to here, the same rule.
    later = m.file_failure_report(pos, "Slipping", occurred_on="2025-06-17")
    assert later["item"]["serial"] == "B-2"
    other = m.create_position("Motor")["id"]
    rid = m.file_failure_report(other, "Snapped again", occurred_on="2026-01-14")["id"]
    assert m.move_failure_report(rid, pos)["item"]["serial"] == "B-2"
    # Swapped on a planned visit, not for a failure: what fails that day is the one that went in.
    m.replace(pos, new_item={"name": "Belt", "serial": "B-4"}, on="2026-02-01", reason="planned")
    assert m.file_failure_report(pos, "Squeals", occurred_on="2026-02-01")["item"]["serial"] == "B-4"
    _rebuilt(m)


def test_the_routes(api):  # noqa: F811
    M = "/api/maintenance"
    top = api.post(f"{M}/positions", json={"name": "Pump"}).json()["id"]
    r = api.post(f"{M}/failure-reports", json={"position_id": top, "title": "Rattle", "to_look_at": True}).json()
    assert r["to_look_at"]
    at = f"{M}/failure-reports/{r['id']}"
    assert not api.post(f"{at}/confirm").json()["to_look_at"]
    due = (date.today() + timedelta(days=5)).isoformat()
    assert api.put(f"{at}/with", json={"to": "Alex Reid", "note": "Look at it", "due": due}).json()["with"]["name"] == "Alex Reid"
    assert api.post(f"{at}/notes", json={"text": "Seen again"}).json()["notes"][0]["text"] == "Seen again"
    # A record's page is named by the record; one that isn't in this workspace is refused: nobody here could open it.
    from backend import db

    db._db.datasets.insert_one({"_id": "d1", "name": "Milk pump seals", "owner_id": UID})
    db._db.datasets.insert_one({"_id": "d2", "name": "Private", "owner_id": "someone-else"})
    link = api.post(f"{at}/links", json={"url": "/data/d1?compare=cleaned&run=1"}).json()["links"][0]
    assert (link["title"], link["kind"]) == ("Milk pump seals: compared by cleaned", "comparison")
    # A plan for a test says it's one: its name can read as a result.
    db._db.strategy_analyses.insert_one({"_id": "s1", "name": "3,500 hours shows it worked", "kind": "demonstration_test", "owner_id": UID})
    db._db.strategy_analyses.insert_one({"_id": "s2", "name": "When to replace it", "kind": "optimal_replacement", "owner_id": UID})
    plans = [api.post(f"{at}/links", json={"url": f"/strategy/analyses/{x}"}).json()["links"][-1] for x in ("s1", "s2")]
    assert [x["kind"] for x in plans] == ["test_plan", "analysis"]
    for x in plans:
        api.delete(f"{at}/links/{x['id']}")
    refused = api.post(f"{at}/links", json={"url": "/data/d2"})
    assert refused.status_code == 422 and "isn't in this workspace" in refused.json()["detail"] and "Private" not in refused.text
    tool = api.post(f"{at}/links", json={"url": "/strategy/optimal-replacement?eta=100", "title": "Seals"}).json()["links"][1]
    assert (tool["title"], tool["kind"]) == ("Seals", "link")
    api.delete(f"{at}/links/{tool['id']}")
    assert api.delete(f"{at}/links/{link['id']}").json()["links"] == []
    assert api.put(f"{at}/check", json={"text": "A month without one", "due": due}).json()["check"]["due"] == due
    fan = api.post(f"{M}/positions", json={"name": "Fan"}).json()["id"]
    assert api.post(f"{at}/move", json={"position_id": fan}).json()["position"]["id"] == fan
    assert api.put(f"{at}/with", json={"to": "", "note": "x"}).status_code == 422
    # A part taken off for a failure nobody reported: who recorded it, by name and never by an id.
    unit = api.post(f"{M}/items", json={"name": "Fan unit"}).json()["id"]
    assert api.post(f"{M}/positions/{fan}/fit", json={"item_id": unit, "on": "2026-01-01"}).status_code == 200
    api.post(f"{M}/positions/{fan}/replace", json={"new_item": {"name": "Fan unit 2"}, "on": "2026-02-01", "reason": "failure"})
    # The name what you do on it is recorded under, for the sign-off: as the history has it.
    seen = api.get(at).json()
    assert seen["you"] == seen["history"][0]["by"]
    (x,) = api.get(f"{M}/failure-reports/unreported", params={"position_id": fan}).json()["failures"]
    assert x["by"] == api.get(f"{M}/failure-reports/{r['id']}").json()["history"][0]["by"] and x["by"] != UID
    # What's fitted now: who recorded it going in, on the position and on a report of the failure before it.
    assert api.get(f"{M}/positions/{fan}").json()["fitted"]["recorded_by"] == x["by"]
    before = api.post(f"{M}/failure-reports", json={"position_id": fan, "title": "Fan stopped", "occurred_on": "2026-02-01",
                                                    "item_id": unit}).json()
    assert api.get(f"{M}/failure-reports/{before['id']}").json()["fitted_since"]["recorded_by"] == x["by"]


def test_a_team_member_is_found_by_name_or_email(api):  # noqa: F811
    """Picked or typed, a report given to a member is theirs by who they are, not by how the name reads."""
    from backend import db
    from backend.services.access import AccessCtx
    from backend.maintenance.report_requests import person

    db._db.teams.insert_one({"_id": "t1", "name": "Dairy", "owner_uid": UID, "members": [
        {"uid": UID, "name": "Frances", "email": "fr@example.org", "role": "owner"},
        {"uid": "u-robin", "name": "Robin Vale", "email": "robin@example.org", "role": "member"}]})
    ctx = AccessCtx(user={"uid": UID, "name": "Frances"}, uid=UID, workspace="t1", write_owner="team:t1",
                    read_owners=["team:t1"], list_owners=["team:t1"])
    for typed in (("Robin Vale", None), ("ROBIN@example.org", None), ("anything", "u-robin")):
        assert person(db._db, ctx, *typed) == ("Robin Vale", "u-robin")
    assert person(db._db, ctx, "Seal supplier") == ("Seal supplier", None)
    assert person(db._db, ctx, "") == ("", None)


def test_a_failure_reported_after_the_swap_is_on_the_item_that_failed(m):  # noqa: F811
    """A later item is fitted now; the failures were on the ones before it, swapped the same day."""
    pos = m.create_position("Fan belt")["id"]
    m.fit(pos, new_item={"name": "Belt", "serial": "B-1"}, on="2025-01-01")
    m.replace(pos, new_item={"name": "Belt", "serial": "B-2"}, on="2025-06-16", reason="failure", failure_mode_text="Snaps")
    m.replace(pos, new_item={"name": "Belt", "serial": "B-3"}, on="2026-01-14", reason="failure", failure_mode_text="Snaps")
    for x in unreported_failures(m, pos)["failures"]:
        r = m.file_failure_report(pos, "Snapped", occurred_on=x["on"])
        assert r["item"]["serial"] == x["serial"] == r["life_data"]["item"]["serial"]
    assert unreported_failures(m, pos)["total"] == 0
    # Another day: the item that was there then.
    assert m.file_failure_report(pos, "Slipping", occurred_on="2025-06-17")["item"]["serial"] == "B-2"
    # Swapped on a planned visit, not for a failure: what fails that day is the one that went in.
    m.replace(pos, new_item={"name": "Belt", "serial": "B-4"}, on="2026-02-01", reason="planned")
    assert m.file_failure_report(pos, "Squeals", occurred_on="2026-02-01")["item"]["serial"] == "B-4"
    _rebuilt(m)


def test_a_report_isnt_closed_until_a_check_says_it_worked_or_somebody_says_why(m):  # noqa: F811
    """"Too early to say" isn't a check that it worked: the last action done or dropped doesn't close it on its own."""
    ids = _plant(m)
    r = _file(m, ids["pump"])
    rid = r["id"]
    r = m.add_corrective_action(rid, "Replace the seal")
    m.verify_failure_report(rid, "unclear", "Two weeks isn't enough", "2026-02-01")
    can = m.failure_report(rid)["can"]
    assert can["close"] is False and "without_check" not in can  # an open action stops it whatever is said
    assert "too early to say" in can["reasons"][0] and "still open (Replace the seal)" in can["reasons"][1]
    with pytest.raises(Invalid, match="still open"):
        m.set_failure_report_status(rid, "closed", without_check="We're replacing the pump")
    m.update_corrective_action(rid, r["actions"][0]["id"], status="dropped")
    can = m.failure_report(rid)["can"]  # the check is still listed as open
    assert can["close"] is False and can["without_check"] is True and "too early to say" in can["reasons"][0]
    with pytest.raises(Invalid, match="too early to say") as refused:
        m.set_failure_report_status(rid, "closed", note="Signed off")
    assert "without_check" in refused.value.agent and "without_check" not in str(refused.value)
    done = m.set_failure_report_status(rid, "closed", note="Signed off", by="Ana",
                                       without_check="The pump is being replaced in March")
    assert done["status"] == "closed" and done["closed"] == {
        "on": m.today(), "by": "Ana", "note": "Signed off", "check": "unclear",
        "without_check": "The pump is being replaced in March"}
    assert done["history"][-1]["change"] == ("Closed without a verification that worked: The pump is being replaced "
                                             "in March (Signed off)")
    _rebuilt(m)
    # Reopened, nothing is kept of it; checked and worked, it closes as it always did and has nothing to explain.
    assert m.set_failure_report_status(rid, "verifying")["closed"] is None
    m.verify_failure_report(rid, "worked")
    with pytest.raises(Invalid, match="closes on that"):
        m.set_failure_report_status(rid, "closed", without_check="No need")
    assert m.set_failure_report_status(rid, "closed", note="Fine")["closed"] == {
        "on": m.today(), "by": "tester", "note": "Fine"}
    _rebuilt(m)


def test_why_theres_no_check_goes_only_with_closing_a_failure(m):  # noqa: F811
    ids = _plant(m)
    rid = _file(m, ids["pump"])["id"]
    for status in ("rejected", "no_fault_found", "verifying"):
        with pytest.raises(Invalid, match="goes with status closed"):
            m.set_failure_report_status(rid, status, note="x", without_check="why")
    # None made at all, and one that said it didn't work: the same way out.
    done = m.set_failure_report_status(rid, "closed", without_check="Nobody could get to it before it was sold")
    assert done["closed"]["check"] is None
    other = _file(m, ids["pump"])["id"]
    m.verify_failure_report(other, "not_worked")
    assert m.failure_report(other)["can"]["without_check"] is True
    assert m.set_failure_report_status(other, "closed", without_check="We'll live with it")["closed"]["check"] == "not_worked"
    look = m.file_failure_report(ids["pump"], "A noise", to_look_at=True)["id"]
    with pytest.raises(Invalid, match="goes with status closed"):
        m.set_failure_report_status(look, "closed", note="A loose guard", without_check="why")
    assert m.set_failure_report_status(look, "closed", note="A loose guard")["closed"]["note"] == "A loose guard"
    _rebuilt(m)
