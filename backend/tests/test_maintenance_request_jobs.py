"""A request's job where it meets the rest of the work: held by an approval rule, then on the calendar and My work,
printed, copied and linked (work_requests.py with work_calendar.py, job_sheets.py, job_copy.py and job_links.py)."""

from __future__ import annotations

import io
import json
import uuid

import mongomock
import pytest
from PIL import Image

from backend.maintenance import captures, photos
from backend.maintenance.work_requests import Requests
from backend.tests.approvals_support import Crew, sent

SAID = "Seal weeping\nWorse when it's hot"


@pytest.fixture
def crew(monkeypatch):
    return Crew(monkeypatch, ("Dana", "Alex", "Eli", "Sam"))  # it's Sunday 3 January 2027


@pytest.fixture
def ask(crew, tmp_path):
    """Requests as somebody in the crew has them."""
    db = mongomock.MongoClient()["requests"]
    files = captures.FileCaptureStore(str(tmp_path / "captures")), photos.FilePhotoStore(str(tmp_path / "photos"))
    return lambda who: Requests(crew.on(who), captures.Captures(crew.on(who), *files, db))


@pytest.fixture
def asked(crew, ask):
    """(the pump, Sam's request about it with a photo)."""
    pump = crew.on("alex").create_position("Feed pump")["id"]
    id = ask("sam").make(uuid.uuid4().hex, SAID, pump, "high", "Sam")["id"]
    out = io.BytesIO()
    Image.new("RGB", (64, 48), (200, 60, 40)).save(out, "JPEG")
    ask("sam").add_photo(id, uuid.uuid4().hex, out.getvalue())
    return pump, id


def _on_paper(m, *ids, **days):
    return m.job_sheets(list(ids) or None, **days)["sheets"]


def test_a_job_held_for_approval_is_nowhere_until_it_is_approved(crew, ask, asked):
    pump, id = asked
    crew.rule("raise_job", [(["eli", "dana"], 1)])
    m, week = crew.on("alex"), {"start": "2027-01-04", "end": "2027-01-10"}
    held = sent(lambda: ask("alex").raise_job(id, due="2027-01-06", people=[{"uid": "alex"}]))
    assert m.calendar(**week)["days"][2]["count"] == 0 and _on_paper(m, **week) == []
    assert m.my_work()["later"] == [] and ask("sam").get(id)["state"] == "new"

    assert crew.on("eli").answer_approval(held["id"], "approve")["done"] is True
    [entry] = crew.on("alex").calendar(**week)["days"][2]["entries"]
    [sheet] = _on_paper(crew.on("alex"), **week)
    [mine] = crew.on("alex").my_work()["later"]
    assert entry["id"] == sheet["id"] == mine["id"] == ask("sam").get(id)["answer"]["work_order"]["id"]
    assert (sheet["day"], sheet["priority"], sheet["within"], sheet["subject"]["name"]) == (
        "2027-01-06", "high", [], "Feed pump")
    crew.same_after_rebuild()


def test_its_sheet_says_what_the_request_did_and_leaves_the_photo_on_the_page(crew, ask, asked):
    job = ask("alex").raise_job(asked[1])
    m = crew.on("alex")
    [sheet] = _on_paper(m, job["id"])
    assert "Request 1 from Sam" in sheet["notes"] and SAID in sheet["notes"]
    [photo] = m.photos_of(job["id"])
    assert [x["name"] for x in photo["also_on"]] == ["Request 1"]
    assert sheet["photos"] == 1 and photo["id"] not in json.dumps(sheet)  # that it has one, for the paper to say
    # When the request's own words have gone, the paper still has them.
    ask("alex").captures.expire(asked[1])
    assert _on_paper(crew.on("alex"), job["id"])[0]["notes"] == sheet["notes"]


def test_a_copy_answers_no_request_and_a_link_leaves_the_answer_as_it_is(crew, ask, asked):
    pump, id = asked
    job = ask("alex").raise_job(id, due="2027-01-06")
    m = crew.on("alex")
    copy = m.copy_work_order(job["id"], due="2027-02-01")
    assert [q["number"] for q in m.work_order(job["id"])["requests"]] == [1] and "requests" not in copy
    assert SAID in copy["notes"] and copy["priority"] == "high" and copy["photos"] == []
    assert [(r["how"], r["id"]) for r in copy["related"]] == [("copy_of", job["id"])]

    first = m.open_work_order(pump, "Isolate the line")
    waits = m.link_jobs(job["id"], first["id"], "waits_for")
    assert [r["how"] for r in waits["related"]] == ["waits_for"] and [q["number"] for q in waits["requests"]] == [1]
    [sheet] = _on_paper(m, job["id"])
    assert [r["id"] for r in sheet["related"]] == [first["id"]]

    # The copy done or not, what Sam sees follows the job raised for it; cancelled, the request can have another.
    m.close_work_order(copy["id"], notes="Done")
    assert ask("sam").get(id)["answer"]["work_order"]["status"] == "open"
    m.cancel_work_order(job["id"], "Wrong pump")
    again = ask("alex").raise_job(id)
    assert again["already_raised"] is False and again["id"] not in (job["id"], copy["id"])
    assert [q["number"] for q in crew.on("alex").work_order(again["id"])["requests"]] == [1]
    crew.same_after_rebuild()


def test_what_failed_is_said_after_its_job_has_closed(crew, ask, asked):
    pump, id = asked
    crew.on("alex").fit(pump, new_item={"name": "Unit"}, on="2026-06-01")
    job = ask("alex").raise_job(id, due="2027-01-03")
    m = crew.on("alex")
    m.link_jobs(job["id"], m.open_work_order(pump, "Order a seal")["id"], "same_cause")
    closed = m.close_work_order(job["id"], actions=[{"kind": "repair"}])
    before, sheet = ask("sam").get(id), _on_paper(crew.on("alex"), job["id"])[0]
    assert before["answer"]["work_order"]["status"] == "closed"

    said = crew.on("alex").say_what_failed(job["id"], closed["actions"][0]["id"], failure_mode_text="Seal leaking")
    assert said["actions"][0]["failure_mode"]["text"] == "Seal leaking"
    # What was asked, how it was answered, its photo and its link stay as they were.
    assert ask("sam").get(id) == before and said["notes"] == closed["notes"]
    assert [r["how"] for r in said["related"]] == ["same_cause"] and len(crew.on("alex").photos_of(job["id"])) == 1
    after = _on_paper(crew.on("alex"), job["id"])[0]
    assert (after["notes"], after["related"]) == (sheet["notes"], sheet["related"])
    crew.same_after_rebuild()
