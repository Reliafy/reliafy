"""Requests (backend/maintenance/work_requests.py): somebody reports a problem, a planner raises a job from it, adds
it to a job that's open, or declines it. Who may make one is in test_work_requests_access.py."""

from __future__ import annotations

import io
import json
import re
import uuid
import zipfile
from datetime import date

import mongomock
import pytest
from PIL import Image

from backend import config
from backend.maintenance import captures, export_all, photos, work_requests
from backend.maintenance.core.errors import Changed, Invalid, LimitReached, NotFound
from backend.maintenance.core.limits import LONG_TEXT, MAX_NOTES
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.maintenance.work_requests import Requests, title_of
from backend.services import time_zones
from backend.tests.approvals_support import Crew, sent
from backend.tests.test_maintenance_work_order_numbers import _server, _together

ORG = "team:plant"


@pytest.fixture
def clock(monkeypatch):
    """The day it is; the test may move it."""
    now = {"day": "2026-12-01"}
    monkeypatch.setattr(time_zones, "today", lambda name=None: date.fromisoformat(now["day"]))
    return now


@pytest.fixture
def files(tmp_path):
    return captures.FileCaptureStore(str(tmp_path / "captures")), photos.FilePhotoStore(str(tmp_path / "photos"))


@pytest.fixture
def m(clock):
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "pat")


@pytest.fixture
def on(files):
    """Requests as somebody has them: ``on(m, "sam")``; as ``m``'s own person with no name."""
    db = mongomock.MongoClient()["requests"]

    def of(m, who=None) -> Requests:
        m = Maintenance(m.s, m.org, who) if who else m
        return Requests(m, captures.Captures(m, *files, db))
    return of


def key() -> str:
    return uuid.uuid4().hex


def jpeg(colour=(200, 60, 40)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (640, 480), colour).save(out, "JPEG")
    return out.getvalue()


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _types(m) -> list[str]:
    return [e["type"] for e in m.s.log.since(0)]


# ---- making one -------------------------------------------------------------------------------------

def test_a_problem_needs_only_its_words(m, on):
    made = on(m, "sam").make(key(), "Seal weeping\r\nAbout a drop a second", by_name="Sam")
    assert (made["number"], made["title"], made["words"]) == (1, "Seal weeping", "Seal weeping\nAbout a drop a second")
    assert (made["state"], made["priority"], made["by"], made["by_name"], made["on"]) == ("new", "normal", "sam", "Sam", None)
    assert made["answer"] is None and made["photos"] == [] and made["made_on"] == "2026-12-01"
    assert _types(m) == ["capture.created", "request.made"]
    _same_after_rebuild(m)
    for words, why in (("", "Say what's wrong"), ("  \n ", "Say what's wrong"), ("x" * (LONG_TEXT + 1), "Shorten it")):
        with pytest.raises(Invalid, match=why):
            on(m).make(key(), words)
    for bad in ("", None, "short", "x" * 101):
        with pytest.raises(Invalid, match="key"):
            on(m).make(bad, "Seal weeping")
    with pytest.raises(Invalid, match="urgent"):
        on(m).make(key(), "Seal weeping", None, "asap")
    assert len(_types(m)) == 2


def test_its_words_are_kept_out_of_the_log(m, on):
    on(m, "sam").make(key(), "Zanzibar weeping", by_name="Sam")
    assert "Zanzibar" not in json.dumps(list(m.s.log.since(0)))


def test_what_it_can_be_about(m, on):
    pump = m.create_position("Feed pump", parent_id=m.create_position("Water plant")["id"])["id"]
    item = m.fit(pump, None, {"name": "Pump set"}, "2026-01-10")["fitted"]["item"]["id"]
    yard = m.create_location("Yard")["id"]
    for on_id, kind, path in ((pump, "position", "Water plant"), (item, "item", ""), (yard, "location", "")):
        about = on(m).make(key(), "Loose", on_id)["on"]
        assert (about["id"], about["kind"], about["path"]) == (on_id, kind, path)
    job = m.open_work_order(pump, "Fix it")["id"]
    for bad in ("nope", job):
        with pytest.raises(Invalid, match="isn't there any more"):
            on(m).make(key(), "Loose", bad)
    assert on(m).list(on_id=pump)["total"] == 1
    _same_after_rebuild(m)


def test_a_product_design_isnt_an_asset(m, on):
    m.create_product("Skid")
    [design] = [n["id"] for n in m.s.nodes(m.org, "Position")]
    with pytest.raises(Invalid, match="design"):
        on(m).make(key(), "Loose", design)


def test_a_report_from_a_phone_is_a_request_like_any_other(m, on, files):
    c = captures.Captures(m, *files, mongomock.MongoClient()["phone"])
    c.create(key(), notes="Bearing hot", by_name="Kim", via="app")
    c.create(key(), notes="Guard off", by_name="Kim", via="app", priority="urgent")
    got = on(m).list()["requests"]
    assert [(r["title"], r["priority"], r["state"]) for r in got] == [
        ("Guard off", "urgent", "new"), ("Bearing hot", "normal", "new")]


def test_a_report_from_before_requests_is_one_nobody_has_answered(m, on, files):
    """The log holds no request.made for it."""
    id = key()
    m._emit("capture.created", {"id": id, "number": 1, "title": "Field report 1", "taken_at": "2026-11-01T00:00:00Z",
                                "at": "2026-11-01T00:00:00Z", "about": [], "by": "kim", "by_name": "Kim", "via": "app",
                                "has_notes": True, "on": "2026-11-01", "expires_on": "2027-01-30"})
    files[0].put_content(id, m.org, {"notes": "Bearing hot"})
    [row] = on(m).list()["requests"]
    assert (row["title"], row["state"], row["priority"], row["answer"]) == ("Bearing hot", "new", None, None)
    assert m.requests_new() == 1
    m.set_capture_status(id, "done", "Fixed on the day")
    assert on(m).get(id)["state"] == "taken_up" and m.requests_new() == 0
    job = on(m).raise_job(id, title="Hot bearing", on_id=m.create_position("Fan")["id"])
    assert job["number"] == 1 and on(m).get(id)["answer"]["work_order"]["number"] == 1
    _same_after_rebuild(m)


# ---- raising a job --------------------------------------------------------------------------------------

def test_a_job_takes_over_everything_it_says(m, on):
    pump = m.create_position("Feed pump")["id"]
    asked = on(m, "sam")
    id = asked.make(key(), "Seal weeping\nAbout a drop a second", pump, "high", "Sam")["id"]
    photo = asked.add_photo(id, key(), jpeg())["id"]
    m.signed_in_as = "Pat"
    job = on(m).raise_job(id)
    assert (job["number"], job["title"], job["type"], job["priority"], job["status"]) == (1, "Seal weeping", "corrective", "high", "open")
    assert "Request 1 from Sam, 1 Dec 2026:\nSeal weeping\nAbout a drop a second" in job["notes"]
    assert job["already_raised"] is False and [p["id"] for p in m.photos_of(job["id"])] == [photo]
    assert [(r["id"], r["number"], r["how"], r["by_name"]) for r in job["requests"]] == [(id, 1, "raised", "Sam")]
    told = asked.get(id)
    assert (told["state"], told["status"], told["answer"]["kind"], told["answer"]["by_name"]) == ("taken_up", "done", "raised", "Pat")
    assert (told["answer"]["work_order"]["id"], told["answer"]["work_order"]["number"]) == (job["id"], 1)
    assert m.requests_new() == 0
    _same_after_rebuild(m)
    # Asked again, the first job.
    count = len(_types(m))
    again = on(m).raise_job(id)
    assert (again["id"], again["already_raised"]) == (job["id"], True) and "no second job" in again["message"]
    assert len(_types(m)) == count


def test_what_the_planner_says_goes(m, on):
    pump, fan = m.create_position("Feed pump")["id"], m.create_position("Fan")["id"]
    id = on(m, "sam").make(key(), "Noisy", pump, "low", "Sam")["id"]
    job = on(m).raise_job(id, title="Balance the fan", notes="Take the analyser", on_id=fan, priority="urgent",
                          due="2026-12-09", people=[{"name": "Lee"}])
    assert (job["title"], job["priority"], job["due"], job["position"]["id"]) == ("Balance the fan", "urgent", "2026-12-09", fan)
    assert "Take the analyser" in job["notes"] and [p["name"] for p in job["people"]] == ["Lee"]
    second = on(m, "sam").make(key(), "Noisy", pump, "low", "Sam")["id"]
    assert on(m).raise_job(second, priority="")["priority"] is None  # none, on purpose
    _same_after_rebuild(m)


def test_one_that_names_no_asset_needs_one(m, on):
    id = on(m, "sam").make(key(), "Something smells hot in the yard")["id"]
    with pytest.raises(Invalid, match="Say which asset or place"):
        on(m).raise_job(id)
    with pytest.raises(NotFound):
        on(m).raise_job(id, on_id="nope")
    yard = m.create_location("Yard")["id"]
    assert on(m).raise_job(id, on_id=yard)["number"] == 1


def test_a_request_as_long_as_it_can_be_fits_a_job_whole(m, on):
    words = "\n".join(f"Line {n} of what went wrong with it today" for n in range(1000))[:LONG_TEXT]
    id = on(m, "sam").make(key(), words, m.create_position("Feed pump")["id"], by_name="Sam")["id"]
    notes = on(m).raise_job(id)["notes"]
    squeezed = re.sub(r"\s+", "", re.sub(r"\d{4}-\d\d-\d\d: ", "", notes))
    assert re.sub(r"\s+", "", words) in squeezed and len(notes) <= MAX_NOTES
    _same_after_rebuild(m)


@pytest.mark.parametrize("words,title", [
    ("", "Request 7"), ("\n\n  Leak \nby the pump", "Leak"), ("Leak", "Leak")])
def test_a_jobs_title(words, title):
    assert title_of(words, 7) == title


def test_a_very_long_first_line_is_shortened_not_refused(m, on):
    id = on(m, "sam").make(key(), "The pump " + "keeps leaking " * 60, m.create_position("Pump")["id"])["id"]
    job = on(m).raise_job(id)
    assert job["title"].startswith("The pump keeps leaking") and job["title"].endswith("…")


# ---- adding it to a job that's open ----------------------------------------------------------------------

def test_a_second_report_goes_on_the_job_thats_open(m, on):
    pump = m.create_position("Feed pump")["id"]
    first = on(m, "sam").make(key(), "Seal weeping", pump, by_name="Sam")["id"]
    job = on(m).raise_job(first)
    second = on(m, "kim").make(key(), "Puddle under the pump", pump, by_name="Kim")["id"]
    photo = on(m, "kim").add_photo(second, key(), jpeg())["id"]
    already = on(m, "lee").already(pump)
    assert [j["number"] for j in already["jobs"]] == [1] and [r["title"] for r in already["waiting"]] == ["Puddle under the pump"]
    linked = on(m).link(second, job["id"])
    assert linked["id"] == job["id"] and "Request 2 from Kim, 1 Dec 2026:\nPuddle under the pump" in linked["notes"]
    assert [r["how"] for r in linked["requests"]] == ["raised", "linked"]
    assert photo in [p["id"] for p in m.photos_of(job["id"])]
    assert on(m).get(second)["answer"]["work_order"]["number"] == 1
    assert len(m.s.nodes(m.org, "WorkOrder")) == 1
    count = len(_types(m))
    on(m).link(second, job["id"])  # again: nothing more
    assert len(_types(m)) == count
    with pytest.raises(Invalid, match="on job #1 already"):
        on(m).raise_job(second)
    _same_after_rebuild(m)


def test_only_a_job_thats_open_takes_one(m, on):
    pump = m.create_position("Feed pump")["id"]
    shut = m.open_work_order(pump, "Fixed last week")["id"]
    m.close_work_order(shut, [{"kind": "inspect", "finding": "ok"}])
    id = on(m, "sam").make(key(), "Seal weeping", pump)["id"]
    with pytest.raises(Invalid, match="Pick one that's open"):
        on(m).link(id, shut)
    with pytest.raises(NotFound):
        on(m).link(id, "nope")
    full = m.open_work_order(pump, "Full of notes")["id"]
    m._emit("note.appended", {"id": full, "on": "2026-12-01", "text": "x" * (MAX_NOTES - 1000)})
    count = len(_types(m))
    with pytest.raises(Invalid, match="won't fit in the notes"):
        on(m).link(on(m, "kim").make(key(), "y" * LONG_TEXT, pump)["id"], full)
    assert len(_types(m)) == count + 2 and on(m).get(id)["state"] == "new"


def test_a_report_shows_on_what_its_asset_is_in_and_on_whats_in_that(m, on):
    """The label is on the conveyor: a report on the gearbox inside it, or on the hall it's in, is one to know of
    before sending the same again."""
    site = m.create_location("Dairy")["id"]
    hall = m.create_location("Filling hall", parent_id=site)["id"]
    conveyor = m.create_position("Outfeed conveyor", location_id=hall)["id"]
    gearbox, belt = (m.create_position(n, parent_id=conveyor)["id"] for n in ("Gearbox", "Belt"))
    motor = m.create_position("Motor", parent_id=gearbox)["id"]
    item = m.fit(gearbox, None, {"name": "SEW K77", "serial": "K77-1"}, "2026-01-10")["fitted"]["item"]["id"]
    other = m.create_position("Palletiser", location_id=hall)["id"]
    ids = [on(m, "sam").make(key(), words, at, by_name="Sam")["id"] for words, at in (
        ("Belt slipping", conveyor), ("Grinding", gearbox), ("Leaking", item), ("Oil on the floor", hall),
        ("Gate stuck", site), ("Jammed", other), ("Not sure where", None))]

    def seen(at):
        return [(r["title"], r["on"]["name"], r["where"]) for r in on(m, "lee").already(at)["waiting"]]

    assert seen(conveyor) == [("Belt slipping", "Outfeed conveyor", "here"), ("Leaking", "SEW K77", "inside"),
                              ("Grinding", "Gearbox", "inside"), ("Oil on the floor", "Filling hall", "around")]
    # From the part: what it's part of and the place, not what's beside it, nor the site above the place.
    assert seen(gearbox) == [("Grinding", "Gearbox", "here"), ("Leaking", "SEW K77", "inside"),
                             ("Oil on the floor", "Filling hall", "around"), ("Belt slipping", "Outfeed conveyor", "around")]
    assert [t for t, *_ in seen(motor)] == ["Oil on the floor", "Leaking", "Grinding", "Belt slipping"]
    assert [t for t, *_ in seen(belt)] == ["Oil on the floor", "Belt slipping"]
    assert [t for t, *_ in seen(item)][0] == "Leaking" and {w for *_, w in seen(item)} == {"here", "inside", "around"}
    # A place: what's on the place itself, as its jobs are.
    assert seen(hall) == [("Oil on the floor", "Filling hall", "here")]
    # Answered, it's no longer waiting anywhere.
    on(m).decline(ids[1], "Known, a new one is ordered")
    assert "Grinding" not in [t for t, *_ in seen(conveyor)]
    for n in range(11):
        on(m, "sam").make(key(), f"Noise {n}", gearbox)
    many = on(m).already(conveyor)
    assert (len(many["waiting"]), many["more_waiting"]) == (10, 4) and many["waiting"][0]["title"] == "Belt slipping"


def test_what_is_open_inside_an_asset_counts_as_on_it(m, on):
    plant = m.create_position("Water plant")["id"]
    pump, fan = (m.create_position(n, parent_id=plant)["id"] for n in ("Feed pump", "Fan"))
    m.open_work_order(pump, "Fix the seal")
    m.open_work_order(plant, "Paint it")
    assert [j["title"] for j in on(m).already(plant)["jobs"]] == ["Paint it", "Fix the seal"]
    assert [j["title"] for j in on(m).already(pump)["jobs"]] == ["Fix the seal"]
    assert on(m).already(fan) == {"jobs": [], "more_jobs": 0, "waiting": [], "more_waiting": 0}
    for n in range(12):
        m.open_work_order(fan, f"Job {n}")
    many = on(m).already(fan)
    assert (len(many["jobs"]), many["more_jobs"]) == (10, 2)


# ---- declining, and changing one's mind -------------------------------------------------------------------

def test_declined_says_why_to_whoever_asked(m, on):
    sam = on(m, "sam")
    id = sam.make(key(), "Paint is chipped")["id"]
    with pytest.raises(Invalid, match="reason"):
        on(m).decline(id, "  ")
    done = on(m).decline(id, "The whole line is painted in March")
    assert (done["state"], done["answer"]["reason"], done["status"]) == ("declined", "The whole line is painted in March", "done")
    assert [(r["state"], r["answer"]["reason"]) for r in sam.mine()] == [("declined", "The whole line is painted in March")]
    pump = m.create_position("Pump")["id"]
    for do in (lambda: on(m).raise_job(id, on_id=pump), lambda: on(m).decline(id, "Again"),
               lambda: on(m).link(id, m.open_work_order(pump, "Fix")["id"])):
        with pytest.raises(Invalid, match="Someone declined this request on 1 Dec 2026"):
            do()
    assert on(m).reopen(id)["state"] == "new" and on(m).get(id)["answer"] is None and m.requests_new() == 1
    assert on(m).raise_job(id, on_id=pump)["already_raised"] is False
    _same_after_rebuild(m)


def test_a_job_raised_is_undone_by_cancelling_the_job(m, on):
    pump = m.create_position("Feed pump")["id"]
    id = on(m, "sam").make(key(), "Seal weeping", pump)["id"]
    job = on(m).raise_job(id)
    with pytest.raises(Invalid, match="Cancel the job first"):
        on(m).reopen(id)
    m.cancel_work_order(job["id"], "Wrong pump")
    seen = on(m, "sam").mine()[0]["answer"]["work_order"]
    assert (seen["status"], seen["cancel_reason"]) == ("cancelled", "Wrong pump")
    again = on(m).raise_job(id)
    assert again["number"] == 2 and again["already_raised"] is False
    assert "requests" not in m.work_order(job["id"]) and len(again["requests"]) == 1
    m.close_work_order(again["id"], [{"kind": "inspect", "finding": "ok"}])
    with pytest.raises(Invalid, match="report it again"):
        on(m).reopen(id)
    _same_after_rebuild(m)


def test_one_added_to_the_wrong_job_can_be_moved(m, on):
    pump = m.create_position("Feed pump")["id"]
    a, b = (m.open_work_order(pump, t)["id"] for t in ("Seal", "Coupling"))
    id = on(m, "sam").make(key(), "Rattles", pump)["id"]
    on(m).link(id, a)
    with pytest.raises(Invalid, match="Open it again first to answer it another way"):
        on(m).link(id, b)
    on(m).reopen(id)
    assert "requests" not in m.work_order(a)
    on(m).link(id, b)
    assert [r["id"] for r in m.work_order(b)["requests"]] == [id]
    _same_after_rebuild(m)


# ---- two at once ------------------------------------------------------------------------------------------

def _one_job(m, id, got):
    """However many asked, one job; the others were told or given it."""
    jobs = [g for g in got if isinstance(g, dict)]
    assert len(m.s.nodes(m.org, "WorkOrder")) == 1 and jobs and len({j["id"] for j in jobs}) == 1
    assert sum(not j["already_raised"] for j in jobs) == 1
    assert all(isinstance(g, (dict, Changed)) for g in got), got
    assert [r["id"] for r in m.work_order(jobs[0]["id"])["requests"]] == [id]
    _same_after_rebuild(m)


def test_four_planners_on_one_server(m, on):
    id = on(m, "sam").make(key(), "Seal weeping", m.create_position("Pump")["id"])["id"]
    _one_job(m, id, _together(*[lambda p=p: on(m, p).raise_job(id) for p in ("a", "b", "c", "d")]))


def test_two_planners_on_two_servers(shared_mongo, on):
    a, b = _server(shared_mongo), _server(shared_mongo)
    id = on(a).make(key(), "Seal weeping", a.create_position("Pump")["id"])["id"]
    b.s.sync()
    got = _together(lambda: on(a).raise_job(id), lambda: on(b).raise_job(id))
    for m in (a, b):
        m.s.sync()
        _one_job(m, id, got)
    assert a.s.snapshot() == b.s.snapshot()


@pytest.mark.parametrize("theirs", ["raise", "link", "decline"])
def test_the_later_answer_loses_and_opens_nothing(shared_mongo, on, monkeypatch, theirs):
    """The exact race: the other server's answer lands between this one's check and its own."""
    a, b = _server(shared_mongo), _server(shared_mongo)
    pump = a.create_position("Pump")["id"]
    other = a.open_work_order(pump, "Open already")["id"]
    id = on(a).make(key(), "Seal weeping", pump)["id"]
    b.s.sync()
    emit, done = a._emit, []

    def beaten(kind, payload):
        if kind.startswith("request.") and not done:
            done.append(1)
            {"raise": lambda: on(b).raise_job(id), "link": lambda: on(b).link(id, other),
             "decline": lambda: on(b).decline(id, "No")}[theirs]()
        return emit(kind, payload)

    monkeypatch.setattr(a, "_emit", beaten)
    with pytest.raises(Changed, match="Somebody else has just answered"):
        on(a).raise_job(id)
    a.s.sync()
    b.s.sync()
    assert len(a.s.nodes(a.org, "WorkOrder")) == (2 if theirs == "raise" else 1)
    assert on(a).get(id)["answer"]["kind"] == {"raise": "raised", "link": "linked", "decline": "declined"}[theirs]
    assert a.s.snapshot() == b.s.snapshot()
    _same_after_rebuild(a)


def test_a_server_that_stopped_before_the_job_opened_holds_nothing_up(m, on):
    id = on(m, "sam").make(key(), "Seal weeping", m.create_position("Pump")["id"])["id"]
    m._emit("request.raised", {"id": id, "after": 0, "work_order_id": "never-opened", "by": "pat", "by_name": "Pat",
                               "on": "2026-12-01"})
    assert on(m).get(id)["state"] == "new" and on(m).get(id)["answer"] is None and m.requests_new() == 1
    _same_after_rebuild(m)
    assert on(m).raise_job(id)["number"] == 1
    _same_after_rebuild(m)


# ---- the report's own last day ----------------------------------------------------------------------------

def test_the_job_keeps_what_was_said_after_the_report_has_gone(m, on, files, clock):
    pump = m.create_position("Feed pump")["id"]
    sam = on(m, "sam")
    id = sam.make(key(), "Seal weeping badly", pump, by_name="Sam")["id"]
    photo = sam.add_photo(id, key(), jpeg())["id"]
    job = on(m).raise_job(id)
    late = sam.add_photo(id, key(), jpeg((1, 2, 3)))["id"]  # still on its way when the job was raised
    refused = on(m, "kim").make(key(), "Never answered", pump)["id"]
    lost = on(m, "kim").add_photo(refused, key(), jpeg((9, 9, 9)))["id"]
    clock["day"] = "2026-12-31"  # 30 days after it was answered: the last day it's kept
    assert on(m).captures.expire_due() == 1 and files[0].content(id, m.org) is None
    clock["day"] = "2027-03-01"  # and 90 days for one nobody answered
    assert on(m).captures.expire_due() == 1
    assert files[0].content(id, m.org) is None and files[0].content(refused, m.org) is None
    seen = m.work_order(job["id"])
    assert "Seal weeping badly" in seen["notes"] and {p["id"] for p in m.photos_of(job["id"])} == {photo, late}
    assert files[1].get(photo, "full") and files[1].get(late, "full") and not files[1].get(lost, "full")
    assert seen["requests"][0]["expired"] is True
    # The list drops them; whoever asked still reads what became of theirs, by the job's name, while it's open.
    assert on(m).list()["total"] == 0 and m.requests_new() == 0
    [mine] = sam.mine()
    assert (mine["title"], mine["words"], mine["answer"]["work_order"]["number"]) == ("Seal weeping badly", "", 1)
    assert on(m, "kim").mine() == []
    _same_after_rebuild(m)


def test_two_weeks_before_its_last_day_a_request_nobody_has_answered_says_so(m, on, clock):
    pump = m.create_position("Feed pump")["id"]
    sam = on(m, "sam")
    waits, taken, refused, kept, read = (sam.make(key(), f"Problem {n}", pump)["id"] for n in range(5))
    clock["day"] = "2026-12-03"
    later = sam.make(key(), "Two days on", pump)["id"]
    on(m).raise_job(taken)
    on(m).decline(refused, "Not ours")
    sam.captures.keep(kept, True)
    sam.captures.set_status(read, "parsed")

    def soon() -> dict:
        seen = on(m).list()
        rows = {r["id"]: r["deletes_soon_on"] for r in seen["requests"]}
        assert all(on(m).get(i)["deletes_soon_on"] == day for i, day in rows.items())
        found = {i: day for i, day in rows.items() if day}
        assert seen["deletes_soon"] == {"count": len(found), "first_on": min(found.values(), default=None)}
        # The same count whatever's listed.
        assert on(m).list(state="declined", limit=1)["deletes_soon"] == seen["deletes_soon"]
        return found

    assert soon() == {}
    clock["day"] = "2027-02-14"  # 15 days before 1 March, 90 days after it was made
    assert soon() == {}
    clock["day"] = "2027-02-15"
    assert soon() == {waits: "2027-03-01"}
    clock["day"] = "2027-02-17"
    assert soon() == {waits: "2027-03-01", later: "2027-03-03"}
    clock["day"] = "2027-02-28"
    on(m).reopen(refused)  # waiting again, with a day left
    assert soon()[refused] == "2027-03-01"
    sam.captures.keep(waits, True)  # kept, it goes quiet; let go again, it's back on its day
    assert waits not in soon()
    sam.captures.keep(waits, False)
    assert soon()[waits] == "2027-03-01"
    on(m).link(later, m.open_work_order(pump, "Look at it")["id"])
    assert later not in soon()
    clock["day"] = "2027-03-01"  # the day itself, until the night's run
    assert soon()[waits] == "2027-03-01"
    on(m).captures.expire_due()
    assert on(m).get(waits)["deletes_soon_on"] is None and waits not in soon()
    _same_after_rebuild(m)


def test_with_work_orders_off_a_photo_on_a_job_still_outlives_the_report(m, on, files, monkeypatch):
    pump = m.create_position("Feed pump")["id"]
    id = on(m, "sam").make(key(), "Seal weeping", pump)["id"]
    photo = on(m, "sam").add_photo(id, key(), jpeg())["id"]
    job = on(m).raise_job(id)["id"]
    monkeypatch.setattr(config, "WORK_MANAGEMENT", False)
    on(m).captures.expire(id)
    assert files[1].get(photo, "full")
    monkeypatch.setattr(config, "WORK_MANAGEMENT", True)
    assert [p["id"] for p in m.photos_of(job)] == [photo]


# ---- what became of mine, and the lists ---------------------------------------------------------------------

def test_what_became_of_mine(m, on, clock):
    pump, sam = m.create_position("Feed pump")["id"], on(m, "sam")
    waits, raised, declined = (sam.make(key(), t, pump)["id"] for t in ("Waits", "Raised", "Declined"))
    on(m, "kim").make(key(), "Kim's", pump)
    job = on(m).raise_job(raised)["id"]
    m.plan_work_orders([job], "2027-01-04")
    on(m).decline(declined, "No")
    mine = {r["title"]: r for r in sam.mine()}
    assert set(mine) == {"Waits", "Raised", "Declined"} and mine["Waits"]["answer"] is None
    assert mine["Raised"]["answer"]["work_order"]["planned_for"] == "2027-01-04"
    # An answer goes after a month; a job that's still open stays, and so does one waiting.
    clock["day"] = "2027-01-02"
    assert {r["title"] for r in sam.mine()} == {"Waits", "Raised"}
    m.close_work_order(job, [{"kind": "inspect", "finding": "ok"}])
    assert {r["title"] for r in sam.mine()} == {"Waits", "Raised"}
    clock["day"] = "2027-02-03"
    assert {r["title"] for r in sam.mine()} == {"Waits"}


def test_the_list_puts_whats_new_and_urgent_first(m, on, clock):
    for n, (words, priority) in enumerate((("a", "low"), ("b", "urgent"), ("c", None), ("d", "urgent"), ("e", "high"))):
        clock["day"] = f"2026-12-0{n + 1}"
        on(m, "sam").make(key(), words, None, priority)
    got = on(m).list()
    assert "".join(r["title"] for r in got["requests"]) in ("dbeca", "bdeca")
    on(m).decline(got["requests"][0]["id"], "No")
    after = on(m).list()
    assert after["counts"] == {"new": 4, "taken_up": 0, "declined": 1} and after["requests"][-1]["state"] == "declined"
    assert on(m).list("declined")["total"] == 1 and len(on(m).list(limit=2)["requests"]) == 2
    with pytest.raises(Invalid, match="new, taken_up, declined"):
        on(m).list("open")


def test_a_photo_past_the_limit_or_unreadable_is_refused_and_not_kept(m, on, files):
    id = on(m, "sam").make(key(), "Leak")["id"]
    with pytest.raises(Exception):
        on(m, "sam").add_photo(id, key(), b"no")
    assert m.photos_of(id) == []
    for n in range(work_requests.MAX_PHOTOS):
        on(m, "sam").add_photo(id, key(), jpeg((n, n, n)))
    with pytest.raises(LimitReached, match="at most 10"):
        on(m, "sam").add_photo(id, key(), jpeg())


# ---- work orders off, and a workspace that uses none of it ----------------------------------------------------

def test_with_work_orders_off_a_problem_is_still_reported_and_declined(m, on, monkeypatch):
    pump = m.create_position("Feed pump")["id"]
    id = on(m, "sam").make(key(), "Seal weeping", pump)["id"]
    job = on(m).raise_job(id)
    monkeypatch.setattr(config, "WORK_MANAGEMENT", False)
    assert "work_order" not in on(m).get(id)["answer"]
    second = on(m, "sam").make(key(), "Loose guard", pump)["id"]
    assert on(m).already(pump)["jobs"] == [] and len(on(m).already(pump)["waiting"]) == 1
    for do in (lambda: on(m).raise_job(second), lambda: on(m).link(second, job["id"])):
        with pytest.raises(Exception):
            do()
    assert on(m).decline(second, "Not ours")["state"] == "declined"
    assert "#1" not in json.dumps(on(m).list())


def test_a_workspace_with_no_requests_reads_as_it_did(m, on):
    pump = m.create_position("Feed pump")["id"]
    job = m.open_work_order(pump, "Fix it")
    assert "requests" not in m.work_order(job["id"]) and m.requests_new() == 0
    assert not [t for t in _types(m) if t.startswith("request.")]
    assert on(m).list() == {"requests": [], "total": 0, "counts": {"new": 0, "taken_up": 0, "declined": 0},
                            "deletes_soon": {"count": 0, "first_on": None}, "keep_days": 90, "keep_days_done": 30}


# ---- approval ----------------------------------------------------------------------------------------------------

@pytest.fixture
def crew(monkeypatch):
    return Crew(monkeypatch, ("Dana", "Alex", "Eli", "Sam"))


def test_a_rule_can_hold_raising_a_job_and_never_declining(crew, on):
    pump = crew.on("alex").create_position("Feed pump")["id"]
    crew.rule("raise_job", [(["eli", "dana"], 1)])
    ask = lambda who: Requests(crew.on(who), on(crew.on(who)).captures)  # noqa: E731
    first, second = (ask("sam").make(key(), t, pump, "high", "Sam")["id"] for t in ("Seal weeping", "Loose guard"))
    held = sent(lambda: ask("alex").raise_job(first))
    assert held["status"] == "waiting" and crew.store.nodes("team:plant", "WorkOrder") == []
    assert ask("sam").get(first)["approval"]["id"] == held["id"] and ask("sam").get(first)["state"] == "new"
    done = crew.on("eli").answer_approval(held["id"], "approve")
    assert done["status"] == "approved"
    seen = ask("sam").get(first)
    assert seen["answer"]["work_order"]["title"] == "Seal weeping" and seen["approval"] is None
    job = crew.on("alex").work_order(seen["answer"]["work_order"]["id"])
    assert job["priority"] == "high" and "Seal weeping" in job["notes"]
    # Declined while it waits for approval: that closes by itself, saying why, and raises nothing.
    held = sent(lambda: ask("alex").raise_job(second))
    assert ask("alex").decline(second, "Fixed already")["state"] == "declined"
    ended = crew.on("alex").approval_request(held["id"])
    assert (ended["status"], ended["withdrawn"]["reason"]) == ("withdrawn", "request #2 was declined")
    assert len(crew.store.nodes("team:plant", "WorkOrder")) == 1
    crew.same_after_rebuild()


# ---- the export -----------------------------------------------------------------------

def test_the_export_has_them_with_what_became_of_each(m, on, files, monkeypatch, clock):
    from backend.maintenance import runtime

    monkeypatch.setattr(runtime, "_capture_store", files[0])
    pump = m.create_position("Feed pump")["id"]
    a, b, c = (on(m, "sam").make(key(), t, pump, "high", "Sam")["id"] for t in ("Seal weeping", "Paint", "=1+1"))
    on(m).raise_job(a)
    on(m).decline(b, "In March")

    def rows():
        out = io.BytesIO()
        export_all.write_zip(m, out)
        with zipfile.ZipFile(io.BytesIO(out.getvalue())) as z:
            return {r["id"]: r for r in json.loads(z.read("json/requests.json"))}

    got = rows()
    assert [got[a][k] for k in ("words", "state", "work_order", "on")] == ["Seal weeping", "taken up", 1, "Feed pump"]
    assert (got[b]["state"], got[b]["declined_because"], got[c]["state"]) == ("declined", "In March", "waiting")
    monkeypatch.setattr(config, "WORK_MANAGEMENT", False)
    off = rows()
    assert off[a].get("work_order") is None and off[a]["words"] == "Seal weeping"
