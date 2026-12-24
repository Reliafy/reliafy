"""Reliafy Maintenance: the performance figures by person (Dec 2026), and hours at private rates in them. The numbers
are worked by hand. All synthetic data."""

import io
import json

import pytest
from openpyxl import load_workbook

from backend.maintenance.core.errors import Invalid
from backend.maintenance.performance import sheets
from backend.tests.test_maintenance_assigned import (  # noqa: F401
    ANA, BEN, CAM, _group, _leaves, _same_after_rebuild, as_, db, m, today,
)


def _job(m, today, position, people, due, done=None, hours=(), type="preventive"):
    """A job raised a day before it's due, on a task of its own, closed on ``done``; hours: [(who, hours)]."""
    today.set(f"{due[:8]}{int(due[8:]) - 1:02d}")
    task = m.create_task(position, f"Check {due} {len(m.s.nodes(m.org, 'Task'))}", 6, "months", start=due)["id"] \
        if type == "preventive" else None
    job = m.open_work_order(position, "Check" if task else "Seal leaking", type=type, task_id=task, due=due)["id"]
    if people:
        m.assign_work_orders([job], people)
    if done:
        today.set(done)
        for who, n in hours:
            m.log_labour(job, n, **({"uid": who["uid"]} if "uid" in who else {"who": who.get("name", ""), "rate": who.get("rate")}))
        m.close_work_order(job)
    return job


def _team(m, today):
    """October 2026. Ben: two checks on time, one three days late, and a repair with Acme. Cam: one check on time, one
    still open and late. Nobody: one check on time."""
    p = m.create_position("Feed pump")["id"]
    ben, cam = {"uid": BEN["uid"]}, {"uid": CAM["uid"]}
    _job(m, today, p, [ben], "2026-10-05", "2026-10-05", [(ben, 2)])
    _job(m, today, p, [ben, cam], "2026-10-06", "2026-10-06", [(ben, 1.5), (cam, 1)])
    _job(m, today, p, [ben], "2026-10-12", "2026-10-15", [(ben, 2)])
    _job(m, today, p, [cam], "2026-10-07", "2026-10-07", [(cam, 3)])
    _job(m, today, p, None, "2026-10-08", "2026-10-08", [({}, 1)])
    _job(m, today, p, [ben], "2026-10-20", "2026-10-20", [(ben, 4), ({"name": "Acme Pumps", "rate": 95}, 6)], "corrective")
    late = _job(m, today, p, [cam], "2026-10-22")
    today.set("2026-11-11")
    return p, late


def _of(read):
    return {x["name"]: (x["hours"], x["visits"]["on_time"], x["visits"]["of"], x["overdue"], x["closed"])
            for x in read["figures"]["people"]["listed"]}


def test_who_did_the_work(m, today):
    p, late = _team(m, today)
    read = m.performance()
    x = read["figures"]["people"]
    # Ben 2 + 1.5 + 2 + 4, Acme 6, Cam 1 + 3, and an hour with no name.
    assert x["answer"] == "20.5 h logged on 6 work orders by 3 people." and x["notes"] == ["1 h have no name with them."]
    # On time, overdue and closed are the lead's: Cam helped with one of Ben's, which is Ben's.
    assert _of(read) == {"Ben Okafor": (9.5, 2, 3, 0, 4), "Acme Pumps": (6, 0, 0, 0, 0), "Cam Doyle": (4, 1, 2, 1, 1),
                         "Nobody named": (1, 1, 1, 0, 1)}
    assert list(_of(read))[-1] == "Nobody named"
    assert m.performance() == read  # kept, and the names put on again
    _same_after_rebuild(m)


def test_each_column_adds_up_to_its_figure_and_opens_its_list(m, today):
    p, _ = _team(m, today)
    read = m.performance()
    figures, people = read["figures"], read["figures"]["people"]["listed"]
    value = {k: {p["key"]: p["value"] for p in figures[k]["parts"]} for k in figures}
    assert sum(x["hours"] for x in people) == value["people"]["hours"] == 20.5
    assert sum(x["visits"]["on_time"] for x in people) == figures["visits"]["value"] == 4
    assert sum(x["visits"]["of"] for x in people) == figures["visits"]["of"] == 6
    assert sum(x["overdue"] for x in people) == figures["overdue"]["count"] == 1
    assert sum(x["closed"] for x in people) == figures["work"]["count"] == 6
    for x in people:
        def total(figure, **which):
            return m.performance_rows(figure, person=x["key"], **which)

        assert total("people")["adds"].get("hours", 0) == x["hours"]
        assert total("visits", part="on_time")["total"] == x["visits"]["on_time"]
        assert total("visits", part="due")["total"] == x["visits"]["of"]
        assert total("overdue")["total"] == x["overdue"]
        assert total("work")["total"] == x["closed"]
    # A typed name is found however it was typed, and isn't a member's.
    assert m.performance_rows("people", person="name:ACME  pumps")["adds"] == {"hours": 6}
    assert m.performance_rows("people", person="name:Ben Okafor")["total"] == 0
    [row] = m.performance_rows("people", person=CAM["uid"], month="2026-10", limit=1)["rows"]
    assert (row["name"], row["text"], row["adds"]) == ("Cam Doyle", "", {"hours": 3})
    # The day it was worked, where that isn't the day the job was finished.
    job = m.open_work_order(p, "Belt slipping", opened="2026-11-02")["id"]
    m.log_labour(job, 2, uid=CAM["uid"], on="2026-11-04")
    m.close_work_order(job, on="2026-11-05")
    assert m.performance_rows("people", month="2026-11")["rows"][0]["text"] == "Worked 4 Nov 2026"
    with pytest.raises(Invalid, match="person narrows visits"):
        m.performance_rows("cost", person=CAM["uid"])


def test_a_name_and_the_team_as_they_are_now(m, as_, today, db):
    _team(m, today)
    assert "Cam Doyle" in _of(m.performance())
    # Neither is in the event log, so nothing in the graph moved: the answer kept isn't told as it was.
    db.teams.update_one({"_id": "t-as", "members.uid": CAM["uid"]}, {"$set": {"members.$.name": "Cam Reid"}})
    assert _of(as_(ANA).performance())["Cam Reid"] == (4, 1, 2, 1, 1)
    _leaves(db, CAM)
    [cam] = [x for x in as_(ANA).performance()["figures"]["people"]["listed"] if x["key"] == CAM["uid"]]
    assert cam["note"] == "left the team" and cam["name"] == "Cam Doyle"  # as the hours have it


def test_a_typed_name_the_same_as_a_members_says_so(m, today):
    p = m.create_position("Feed pump")["id"]
    _job(m, today, p, None, "2026-10-05", "2026-10-05", [({"uid": BEN["uid"]}, 2), ({"name": "ben okafor"}, 1), ({"name": "Acme Pumps"}, 1)])
    today.set("2026-11-11")
    assert [(x["name"], x["hours"], x["note"]) for x in m.performance()["figures"]["people"]["listed"]] == [
        ("Ben Okafor", 2, ""), ("Acme Pumps", 1, ""), ("ben okafor", 1, "typed name"), ("Nobody named", 0, "")]


def test_hours_at_a_private_rate_cost_what_the_reader_is_told(m, as_, today, db):
    p = m.create_position("Feed pump")["id"]
    m.set_usual_rate(BEN["uid"], 71.37)
    ben = {"uid": BEN["uid"]}
    job = _job(m, today, p, [ben], "2026-10-20", "2026-10-20", [(ben, 3), ({"name": "Acme Pumps", "rate": 95}, 2)], "corrective")
    today.set("2026-11-11")

    def cost(who):
        read = as_(who).performance()["figures"]["cost"]
        rows = as_(who).performance_rows("cost")
        assert rows["adds"].get("labour", 0) == read["parts"][0]["value"] and read["total"] == read["parts"][0]["value"]
        assert read["total"] == as_(who).work_order(job)["totals"]["total"]  # as the job's own page has it
        return read["total"], read["notes"], rows["rows"][0]["text"]

    # Ana runs the team: 3 h at 71.37 and 2 h at 95. Everyone else is told only the 2 h.
    assert cost(ANA) == (404.11, [], "")
    said = "Leaves out 3 h at private rates, which only whoever runs the workspace is told."
    assert cost(BEN) == (190, [said], "3 h at a private rate")
    assert cost(ANA) == (404.11, [], "")  # neither is given the other's kept answer
    # Nor is the rate, or what it comes to, anywhere in what anyone else is given.
    for read in (as_(CAM).performance(), as_(CAM).performance_rows("people"), as_(CAM).performance_rows("cost")):
        assert not [x for x in ("71.37", "214.11", "404.11") if x in json.dumps(read)]
    book = load_workbook(io.BytesIO(sheets.write(as_(CAM))[0].read()))
    cells = {c for sheet in book for row in sheet.iter_rows(values_only=True) for c in row}
    assert 190 in cells and not {71.37, 214.11, 404.11} & cells

    # A rate that changes isn't an event. Hours whose own rate was never written down follow the usual one.
    db.maintenance_line_rates.delete_many({})
    assert cost(ANA)[0] == 404.11
    db.maintenance_rates.update_one({"uid": BEN["uid"]}, {"$set": {"rates.0.rate": 80}})
    assert cost(ANA)[0] == 430


def test_a_groups_work_is_the_groups_until_somebody_takes_it(m, as_, today):
    fitters = _group(m, "g-fit", "Fitters", BEN, CAM)
    p = m.create_position("Feed pump")["id"]
    _job(m, today, p, [fitters], "2026-10-05")
    today.set("2026-11-11")
    [group] = m.performance()["figures"]["people"]["listed"]
    assert (group["key"], group["name"], group["is_group"], group["overdue"]) == ("group:g-fit", "Fitters", True, 1)
    [late] = m.performance_rows("overdue", person=group["key"])["rows"]
    as_(CAM).take_work_order(late["work_order"]["id"])
    [cam] = m.performance()["figures"]["people"]["listed"]
    assert (cam["key"], cam["is_group"], cam["overdue"]) == (CAM["uid"], False, 1)


def test_with_nobody_named_and_no_hours_there_is_nothing_to_say(m, today):
    p = m.create_position("Feed pump")["id"]
    _job(m, today, p, None, "2026-10-05", "2026-10-05")
    today.set("2026-11-11")
    x = m.performance()["figures"]["people"]
    assert x["answer"] == "No hours were logged on work finished in this period." and x["count"] == 0
    assert [(r["key"], r["closed"]) for r in x["listed"]] == [("nobody", 1)]


def test_the_workbook_has_a_sheet_by_person(m, today):
    _team(m, today)
    book = load_workbook(io.BytesIO(sheets.write(m)[0].read()))
    head, *rows = book["By person"].iter_rows(values_only=True)
    assert head == ("Person", "Hours logged", "Visits due", "On time", "Overdue now", "Work orders closed")
    assert rows[0] == ("Ben Okafor", 9.5, 3, 2, 0, 4) and len(rows) == 4
    hours = [r for r in book["Who did the work"].iter_rows(values_only=True)][1:]
    assert sum(r[7] for r in hours) == 20.5 and {r[6] for r in hours} == {"Ben Okafor", "Cam Doyle", "Acme Pumps", None}
