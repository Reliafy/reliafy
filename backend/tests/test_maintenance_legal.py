"""Work required by law (Dec 2026, legal_results.py, legal_work.py): files on a job, what its close says of who
inspected it, the result and the certificate, and the one list of it all."""

import csv
import io
import time

import pytest

from backend.maintenance import documents
from backend.maintenance.core.errors import LimitReached
from backend.maintenance.service import Invalid, Maintenance, NotFound, PROJECTORS
from backend.maintenance.store import GraphStore
from backend.tests.test_maintenance_sync import Device
from backend.tests.test_restart_links import _events, _same_after_rebuild, m, today  # noqa: F401 - fixtures

LAW = "Pressure Equipment Regulations, reg 12"
CLEANED = {"content_type": "image/jpeg", "size": 10, "width": 10, "height": 10}
LOOKED = {"kind": "inspect", "finding": "ok"}
PASS = {"who": "Harbour Inspections", "result": "passed", "number": "C-104", "expires": "2027-12-31"}


@pytest.fixture()
def vessel(m):  # noqa: F811 - the fixture
    """An air receiver at a site, inspected yearly by law and due now, and drained weekly."""
    site = m.create_location("North site")["id"]
    pos = m.create_position("Air receiver", location_id=site)["id"]
    inspect = m.create_task(pos, "Inspect the vessel", 1, "years", last_done="2025-12-20", source="statutory",
                            reference=LAW)["id"]
    drain = m.create_task(pos, "Drain it", 1, "weeks", last_done="2026-12-20")["id"]
    return {"site": site, "pos": pos, "inspect": inspect, "drain": drain}


def _job(m, task):  # noqa: F811
    return m.open_work_order(None, None, "inspection", task)["id"]


def _row(m, task, **which):  # noqa: F811
    return next(r for r in m.legal_work(**which)["rows"] if r["task_id"] == task)


def _pdf(m, job, title="Certificate"):  # noqa: F811
    return m.add_stored_document("d" * 32, f"{title}.pdf", 900, "ab" * 32, title, "certificate", target_id=job)


# ---- files on jobs ---------------------------------------------------------------------------------

def test_files_and_links_go_on_a_job_open_or_closed(m, today, vessel):  # noqa: F811
    job = _job(m, vessel["inspect"])
    link = m.add_document("https://example.com/plan.pdf", "Inspection plan", "manual", target_id=job)
    assert link["of"] == {"id": job, "kind": "WorkOrder", "name": m.work_order(job)["title"]}
    m.close_work_order(job, [LOOKED])
    today.set("2026-12-29")
    kept = _pdf(m, job)  # the certificate, days later
    assert [(d["title"], d["stored"]) for d in m.work_order(job)["documents"]] == [
        ("Inspection plan", False), ("Certificate", True)]
    m.update_document(kept["id"], title="Certificate 104")
    m.remove_document(link["id"])
    assert [d["id"] for d in m.work_order(job)["documents"]] == [kept["id"]]
    assert m.stored_document(kept["id"])["file_name"] == "Certificate.pdf"
    told = [r["text"] for r in m.job_history(job)["rows"]]
    assert told[:3] == ["Took off the file or link: Inspection plan",
                        "Renamed the file or link: Certificate 104, not Certificate", "File added: Certificate"]
    assert "Link added: Inspection plan" in told
    _same_after_rebuild(m)
    # Taking it off for good leaves nothing to open.
    m.remove_document(kept["id"])
    assert m.work_order(job)["documents"] == []
    with pytest.raises(NotFound):
        m.stored_document(kept["id"])
    _same_after_rebuild(m)


def test_a_jobs_files_have_the_limits_documents_have(m, vessel, monkeypatch):  # noqa: F811
    from backend.maintenance.core import dates_costs

    job = _job(m, vessel["inspect"])
    monkeypatch.setattr(dates_costs, "MAX_DOCUMENTS_EACH", 1)
    m.add_document("https://example.com/a", "A", target_id=job)
    with pytest.raises((Invalid, LimitReached), match="on one work order"):
        m.add_document("https://example.com/b", "B", target_id=job)
    monkeypatch.setattr(dates_costs, "MAX_DOCUMENTS_EACH", 20)
    monkeypatch.setattr(dates_costs, "MAX_STORED_DOCUMENTS", 1)
    _pdf(m, job)
    with pytest.raises(LimitReached, match="at most 1 PDF"):
        m.add_stored_document("e" * 32, "Two.pdf", 9, "cd" * 32, "Two", "other", target_id=job)
    with pytest.raises(Invalid, match="http"):
        m.add_document("javascript:alert(1)", "X", target_id=job)


def test_a_jobs_files_are_hidden_with_the_jobs(m, vessel):  # noqa: F811
    job = _job(m, vessel["inspect"])
    doc = m.add_document("https://example.com/a", "A", target_id=job)
    m.set_work_orders(False)
    assert not m.document(doc["id"])["of"]
    with pytest.raises(Invalid):
        m.add_document("https://example.com/b", "B", target_id=job)


# ---- what a close says -----------------------------------------------------------------------------

def test_a_close_says_who_the_result_and_the_certificate(m, today, vessel):  # noqa: F811
    job = _job(m, vessel["inspect"])
    asked = m.work_order(job)["legal"]
    assert [(x["name"], x["law"], x["missing"]) for x in asked] == [("Inspect the vessel", LAW, [])]
    done = m.close_work_order(job, [LOOKED], legal=[PASS])  # one task: which is plain
    assert done["legal"][0] | {"on": None} == {
        "task_id": vessel["inspect"], "name": "Inspect the vessel", "law": LAW, "on": None, "again": False, **PASS,
        "expired": False, "missing": []}
    row = _row(m, vessel["inspect"])
    assert (row["last_done"], row["last"]["who"], row["last"]["result"], row["last"]["number"], row["last"]["expires"]) == (
        "2026-12-23", "Harbour Inspections", "passed", "C-104", "2027-12-31")
    assert (row["where"], row["place"]) == ("Air receiver", "North site")
    assert row["next_due"] == "2027-12-23" and row["marks"] == [] and not row["overdue"]
    assert "Inspect the vessel: passed, by Harbour Inspections, certificate C-104, runs out on 31 Dec 2027" in \
        m.job_history(job)["rows"][0]["more"]
    _same_after_rebuild(m)
    today.set("2028-01-05")
    assert set(_row(m, vessel["inspect"])["marks"]) == {"overdue", "run_out"}
    assert m.work_order(job)["legal"][0]["expired"] is True


def test_a_close_that_knows_nothing_of_it_still_closes_and_the_list_says_whats_missing(m, vessel):  # noqa: F811
    job = _job(m, vessel["inspect"])
    m.close_work_order(job, [LOOKED])
    assert m.work_order(job)["legal"][0]["missing"] == ["who", "result", "proof"]
    row = _row(m, vessel["inspect"])
    assert row["missing"] == ["who", "result", "proof"] and row["last"]["result"] is None and row["marks"] == ["missing"]
    assert m.legal_work(show="missing")["total"] == 1
    # The certificate comes days later, as a file; then what else was left out. Neither needs a reason.
    _pdf(m, job)
    assert m.work_order(job)["legal"][0]["missing"] == ["who", "result"]
    out = m.add_legal_result(job, [{"who": "Jo Lee", "result": "conditions"}])
    assert out["legal"][0]["missing"] == [] and out["corrections"] == []
    assert _row(m, vessel["inspect"])["marks"] == []
    _same_after_rebuild(m)
    # What's been said is changed by correcting the close.
    with pytest.raises(Invalid, match="already says the result: passed with conditions. To change it, correct the close"):
        m.add_legal_result(job, [{"result": "passed"}])
    m.add_legal_result(job, [{"result": "conditions", "number": "R-9"}])  # the same again, and one more
    assert m.work_order(job)["legal"][0]["number"] == "R-9"
    with pytest.raises(Invalid, match="says that already"):
        m.add_legal_result(job, [{"number": "R-9"}])


def test_a_photo_isnt_proof_and_a_link_is(m, vessel):  # noqa: F811
    job = _job(m, vessel["inspect"])
    m.close_work_order(job, [LOOKED], legal=[{"who": "Jo", "result": "passed"}])
    m.add_photo("p" * 32, job, CLEANED)
    assert m.work_order(job)["legal"][0]["missing"] == ["proof"]
    link = m.add_document("https://example.com/cert", "Certificate", "certificate", target_id=job)
    assert m.work_order(job)["legal"][0]["missing"] == []
    assert _row(m, vessel["inspect"])["last"]["files"][0]["url"] == "https://example.com/cert"
    m.remove_document(link["id"])
    assert _row(m, vessel["inspect"])["missing"] == ["proof"]


@pytest.mark.parametrize("legal, words", [
    ([{"result": "ok"}], "passed, conditions"),
    ([{"who": "Jo", "outcome": "passed"}], "not outcome"),
    ([{"result": "passed", "expires": "2026-12-01"}], "before the work was done"),
    ([{"task_id": "nope", "result": "passed"}], "isn't a task required by law"),
    ([{"result": "passed"}, {"result": "failed"}], "given twice"),
    ("passed", "legal answers"),
])
def test_what_isnt_an_answer_is_refused_and_nothing_closes(m, vessel, legal, words):  # noqa: F811
    job = _job(m, vessel["inspect"])
    with pytest.raises(Invalid, match=words):
        m.close_work_order(job, [LOOKED], legal=legal)
    assert m.work_order(job)["status"] == "open"


def test_a_job_with_nothing_required_by_law_takes_no_answer(m, vessel):  # noqa: F811
    job = _job(m, vessel["drain"])
    assert "legal" not in m.work_order(job)
    with pytest.raises(Invalid, match="No task on this job is required by law"):
        m.close_work_order(job, [], legal=[PASS])
    m.close_work_order(job, [])
    with pytest.raises(Invalid, match="No task on this job is required by law"):
        m.add_legal_result(job, [PASS])


def _package(m, vessel, n=3):  # noqa: F811
    """A yearly visit with ``n`` tasks required by law and one that isn't."""
    laws = [m.create_task(vessel["pos"], f"Test valve {i + 1}", 1, "years", source="statutory", reference="Reg 5")["id"]
            for i in range(n)]
    pkg = m.create_package("Yearly visit", position_id=vessel["pos"], every=1, unit="years", anchor="2026-12-23",
                           tasks=[*laws, vessel["drain"]])["id"]
    job = m.raise_package_visit(pkg)["work_order"]["id"]
    return pkg, laws, job


def test_a_visit_answers_for_each_line_and_not_for_one_left_undone(m, vessel):  # noqa: F811
    _, (a, b, c), job = _package(m, vessel)
    assert [x["task_id"] for x in m.work_order(job)["legal"]] == [a, b, c]
    left = [{"task_id": c, "reason": "Seized"}, {"task_id": vessel["drain"], "reason": "No time"}]
    for line in (a, b):
        m.mark_line(job, line, "done")
    with pytest.raises(Invalid, match="Say which task each result is for"):
        m.close_work_order(job, not_done=left, legal=[{"result": "passed"}])
    with pytest.raises(Invalid, match="Test valve 3 is given as not done, so it has no result"):
        m.close_work_order(job, not_done=left, legal=[{"task_id": c, "result": "passed"}])
    out = m.close_work_order(job, not_done=left, legal=[{"task_id": a, "who": "Jo", "result": "passed", "number": "1"},
                                                       {"task_id": b, "who": "Jo", "result": "failed"}])
    assert {x["task_id"]: (x["result"], x["missing"]) for x in out["legal"]} == {
        a: ("passed", []), b: ("failed", ["proof"])}
    rows = {r["task_id"]: r for r in m.legal_work()["rows"]}
    assert rows[a]["marks"] == [] and rows[b]["marks"] == ["failed", "missing"] and rows[c]["last"] is None
    _same_after_rebuild(m)


def test_a_task_the_job_did_as_well_is_answered_for_too(m, vessel):  # noqa: F811
    job = m.open_work_order(vessel["pos"], "Rebuilt it")["id"]
    also = next(x for x in m.close_preview(job)["also_did"] if x["id"] == vessel["inspect"])
    assert also["by_law"] is True and also["law"] == LAW
    out = m.close_work_order(job, [{"kind": "repair"}], restarts={"also_did": [vessel["inspect"]]}, legal=[PASS])
    assert out["legal"][0]["result"] == "passed"
    assert _row(m, vessel["inspect"])["last"]["work_order"]["id"] == job
    with pytest.raises(Invalid, match="isn't a task required by law|No task on this job"):  # not without saying it did it
        other = m.open_work_order(vessel["pos"], "Painted it")["id"]
        m.close_work_order(other, [{"kind": "other"}], legal=[{"task_id": vessel["inspect"], "result": "passed"}])
    _same_after_rebuild(m)


# ---- a failed inspection ---------------------------------------------------------------------------

def test_failed_moves_the_date_and_stays_failed_until_something_passes(m, today, vessel):  # noqa: F811
    first = _job(m, vessel["inspect"])
    m.close_work_order(first, [LOOKED], legal=[{"who": "Jo", "result": "failed", "number": "R-1"}])
    row = _row(m, vessel["inspect"])
    assert row["next_due"] == "2027-12-23" and not row["overdue"]  # it was done
    assert row["marks"] == ["failed"] and row["failed"]["work_order"]["id"] == first
    # A later one with no result clears nothing.
    today.set("2027-12-23")
    second = _job(m, vessel["inspect"])
    m.close_work_order(second, [LOOKED])
    row = _row(m, vessel["inspect"])
    assert row["last"]["work_order"]["id"] == second and row["last"]["result"] is None
    assert row["failed"]["work_order"]["id"] == first and row["marks"] == ["failed", "missing"]
    m.add_legal_result(second, [{"result": "passed"}])
    assert _row(m, vessel["inspect"])["failed"] is None


def test_the_repair_job_can_inspect_it_again_and_moves_no_date(m, today, vessel):  # noqa: F811
    first = _job(m, vessel["inspect"])
    out = m.close_work_order(first, [LOOKED], legal=[{"who": "Jo", "result": "failed", "number": "R-1"}])
    assert [(f["key"], f["finding"], f["job"]["title"]) for f in out["follow_ups"]] == [
        (f"legal:{vessel['inspect']}", "failed", "Fix Air receiver: failed “Inspect the vessel”")]
    repair = m.raise_follow_up(first, f"legal:{vessel['inspect']}")
    assert [(x["task_id"], x["again"]) for x in repair["legal"]] == [(vessel["inspect"], True)]
    today.set("2027-01-10")
    # Closed without inspecting it again: nothing is asked for or missing there, and it's still failed.
    m.close_work_order(repair["id"], [{"kind": "repair"}])
    assert "legal" not in m.work_order(repair["id"]) and _row(m, vessel["inspect"])["failed"]
    m.add_legal_result(repair["id"], [{"who": "Jo", "result": "passed", "number": "C-2"}])
    row = _row(m, vessel["inspect"])
    assert row["failed"] is None and row["last"]["again"] and row["last"]["on"] == "2027-01-10"
    assert row["last_done"] == "2026-12-23" and row["next_due"] == "2027-12-23"
    _same_after_rebuild(m)


# ---- putting it right, and opening the job again ---------------------------------------------------

def test_what_was_said_is_put_right_with_a_reason(m, vessel):  # noqa: F811
    job = _job(m, vessel["inspect"])
    m.close_work_order(job, [LOOKED], legal=[PASS])
    out = m.correct_close(job, "Read the wrong line", legal=[{**PASS, "result": "failed", "number": ""}])
    assert (out["legal"][0]["result"], out["legal"][0]["number"], out["legal"][0]["who"]) == ("failed", None, PASS["who"])
    said = m.job_history(job)["rows"][0]
    assert said["text"].startswith("Close corrected: ") and "the result was failed, not passed" in said["text"]
    assert _row(m, vessel["inspect"])["marks"] == ["failed", "missing"]
    _same_after_rebuild(m)


def test_the_answers_are_put_right_even_when_something_rests_on_the_close(m, today, vessel):  # noqa: F811
    first = _job(m, vessel["inspect"])
    m.close_work_order(first, [LOOKED], legal=[PASS])
    today.set("2027-12-23")
    m.close_work_order(_job(m, vessel["inspect"]), [LOOKED], legal=[{"who": "Jo", "result": "passed"}])
    with pytest.raises(Invalid):
        m.correct_close(first, "Wrong day", on="2026-12-22")
    out = m.correct_close(first, "Wrong number", legal=[{**PASS, "number": "C-105"}])
    assert out["legal"][0]["number"] == "C-105"
    _same_after_rebuild(m)


def test_a_correction_of_the_day_keeps_the_answers(m, vessel):  # noqa: F811
    job = _job(m, vessel["inspect"])
    m.close_work_order(job, [LOOKED], legal=[PASS])
    m.correct_close(job, "It was the day before", on="2026-12-22")
    row = _row(m, vessel["inspect"])
    assert row["last_done"] == "2026-12-22" and row["last"]["number"] == "C-104" and row["next_due"] == "2027-12-22"
    with pytest.raises(Invalid, match="before the work was done"):
        m.correct_close(job, "No", on="2026-12-21", legal=[{**PASS, "expires": "2026-12-01"}])
    _same_after_rebuild(m)


def test_opening_the_job_again_takes_its_result_off_the_list(m, vessel):  # noqa: F811
    job = _job(m, vessel["inspect"])
    m.close_work_order(job, [LOOKED], legal=[PASS])
    out = m.reopen_work_order(job, "The wrong vessel")
    assert out["status"] != "closed" and out["legal"][0]["result"] is None
    row = _row(m, vessel["inspect"])
    assert row["last"] is None and row["last_done"] == "2025-12-20" and row["overdue"]
    _same_after_rebuild(m)
    # Closed again, it's asked again; what was said before doesn't come back.
    m.close_work_order(job, [LOOKED])
    assert m.work_order(job)["legal"][0]["missing"] == ["who", "result", "proof"]
    _same_after_rebuild(m)


def test_one_added_after_the_close_is_undone_with_it(m, vessel):  # noqa: F811
    job = _job(m, vessel["inspect"])
    m.close_work_order(job, [LOOKED])
    m.add_legal_result(job, [PASS])
    m.reopen_work_order(job, "The wrong vessel")
    m.close_work_order(job, [LOOKED])
    assert m.work_order(job)["legal"][0]["who"] is None
    _same_after_rebuild(m)


# ---- the list --------------------------------------------------------------------------------------

def test_the_list_agrees_with_each_tasks_own_page(m, today, vessel):  # noqa: F811
    """When it's due and whether it's late: with a job open or none, in a package, on an event, out of service."""
    pkg, laws, job = _package(m, vessel)
    other = m.create_position("Crane", location_id=vessel["site"])["id"]
    monthly = m.create_task(other, "Test the hoist", 1, "months", last_done="2026-10-01", source="statutory")["id"]
    never = m.create_task(other, "Load test", 5, "years", source="statutory")["id"]
    shut = m.create_position("Boiler")["id"]
    boiler = m.create_task(shut, "Inspect the boiler", 1, "years", last_done="2025-01-01", source="statutory")["id"]
    m.take_out_of_service(shut, "Laid up", start="2026-12-01")
    _job(m, vessel["inspect"])
    for day in ("2026-12-23", "2027-02-20"):
        today.set(day)
        rows = {r["task_id"]: r for r in m.legal_work()["rows"]}
        assert set(rows) == {vessel["inspect"], *laws, monthly, never, boiler}
        for tid, r in rows.items():
            page = m._task_view(m._get(tid, "Task"))
            assert (r["next_due"], r["overdue"]) == (page["next_due"], page["overdue"]), (day, r["name"])
    assert rows[boiler]["waits"] == "out_of_service" and rows[never]["last_done"] is None


def test_the_list_is_in_order_and_narrowed(m, today, vessel):  # noqa: F811
    south = m.create_location("South site")["id"]
    crane = m.create_position("Crane", location_id=south)["id"]
    hoist = m.create_task(crane, "Test the hoist", 1, "months", last_done="2026-12-20", source="statutory",
                          reference="Crane code")["id"]
    job = _job(m, hoist)
    m.close_work_order(job, [LOOKED], legal=[{"who": "Mo", "result": "failed", "number": "7"}])
    m.create_task(crane, "Not by law", 1, "months")
    read = m.legal_work()
    assert [r["name"] for r in read["rows"]] == ["Inspect the vessel", "Test the hoist"]  # overdue, then failed
    assert read["counts"] == {"all": 2, "overdue": 1, "failed": 1, "missing": 1, "run_out": 0}
    # Last done before Reliafy had a job for it: its result can't be shown, and it says so.
    assert read["rows"][0]["last"] is None and read["rows"][0]["last_done"] == "2025-12-20"
    assert [r["name"] for r in m.legal_work(location_id=south)["rows"]] == ["Test the hoist"]
    assert m.legal_work(q="crane code")["total"] == 1 and m.legal_work(q="mo")["rows"][0]["task_id"] == hoist
    assert m.legal_work(show="overdue")["rows"][0]["task_id"] == vessel["inspect"]
    assert m.legal_work(limit=1, offset=1)["rows"][0]["task_id"] == hoist
    with pytest.raises(Invalid, match="show is one of"):
        m.legal_work(show="late")
    with pytest.raises(NotFound):
        m.legal_work(location_id="nope")
    m.retire_task(hoist, reason="Scrapped")
    m.retire_position(vessel["pos"], reason="Sold")
    assert m.legal_work()["total"] == 0


def test_the_list_as_a_file(m, vessel):  # noqa: F811
    job = _job(m, vessel["inspect"])
    m.close_work_order(job, [LOOKED], legal=[{**PASS, "result": "failed"}])
    m.add_document("https://example.com/cert", "Certificate", target_id=job)
    file, name = m.legal_work_file("csv")
    assert name == "Required by law 2026-12-23.csv"
    row = next(csv.DictReader(io.TextIOWrapper(file, "utf-8-sig")))
    assert {k: row[k] for k in ("Task", "Required by", "On", "How often", "Last done", "Inspected by", "Result", "Files",
                                "Certificate or report number", "Certificate runs out", "Next due")} == {
        "Task": "Inspect the vessel", "Required by": LAW, "On": "Air receiver", "How often": "every year",
        "Last done": "2026-12-23", "Inspected by": "Harbour Inspections", "Result": "Failed",
        "Files": "Certificate (https://example.com/cert)", "Certificate or report number": "C-104",
        "Certificate runs out": "2027-12-31", "Next due": "2027-12-23"}
    assert row["To know"].startswith("Failed on 2026-12-23 (work order #1)")
    book, name = m.legal_work_file("xlsx")
    assert name.endswith(".xlsx") and book.read(2) == b"PK"
    with pytest.raises(Invalid, match="xlsx or csv"):
        m.legal_work_file("pdf")


def test_the_list_reads_the_store_as_often_for_forty_tasks_as_for_four(m, monkeypatch):  # noqa: F811
    """One pass, whatever the size: what 2,000 tasks cost is a few more rows in the same reads."""
    def reads(n):
        for i in range(n):
            pos = m.create_position(f"Vessel {n}-{i}")["id"]
            task = m.create_task(pos, "Inspect it", 1, "years", last_done="2026-01-01", source="statutory")["id"]
            m.close_work_order(_job(m, task), [LOOKED], legal=[PASS])
        m._memo.clear()
        count = [0]
        for name in ("node", "nodes", "out", "inn", "each", "pairs"):
            was = getattr(type(m.s), name)

            def counted(*a, _was=was, **k):
                count[0] += 1
                return _was(*a, **k)
            monkeypatch.setattr(type(m.s), name, counted)
        assert m.legal_work(limit=500)["total"] >= n
        monkeypatch.undo()
        return count[0]
    few, many = reads(4), reads(40)
    assert many <= few + 5 * 40, (few, many)


@pytest.mark.sqlite_only  # it's the kept read that's timed; the test above counts the reads on both stores
def test_two_thousand_tasks_are_listed_in_a_second_or_two(today):  # noqa: F811
    m = Maintenance(GraphStore(":memory:", PROJECTORS), "user-many", "tester", limited=False)  # noqa: F811
    root = m.create_location("Works")["id"]
    with m.s.exclusive():
        for i in range(2000):
            pos, task = f"p{i}", f"t{i}"
            m._emit("position.created", {"id": pos, "name": f"Vessel {i}", "location_id": root, "position_class": "",
                                         "parent_id": None, "tag": "", "on": "2026-01-01"})
            m._emit("task.added", {"id": task, "position_id": pos, "name": f"Inspect {i}", "interval": 6, "unit": "months",
                                   "start": "2026-01-01", "source": "statutory", "reference": "Reg"})
            if i % 2:
                m._emit("work_order.opened", {"id": f"w{i}", "number": i + 1, "title": f"Inspect {i}", "type": "inspection",
                                              "position_id": pos, "task_id": task, "on": "2026-06-01", "due": "2026-06-01"})
                m._emit("work_order.closed", {"id": f"w{i}", "on": "2026-06-01", "notes": ""})
    began = time.perf_counter()
    read = m.legal_work()
    took = time.perf_counter() - began
    assert read["total"] == 2000 and len(read["rows"]) == 100
    assert took < 15, took  # about 1 s alone on a quiet machine: the limit is only there to catch a query a row
    began = time.perf_counter()
    m.legal_work(show="overdue", offset=100)
    assert time.perf_counter() - began < 1  # the read SQLite keeps; Neo4j works it out each time (read_cache.py)


# ---- other ways in ---------------------------------------------------------------------------------

def test_a_device_written_before_this_still_closes_and_one_after_can_say_it(m, vessel):  # noqa: F811
    device = Device()
    first = _job(m, vessel["inspect"])

    def close(job, **said):
        op = device.op("work_orders.close", {"work_order_id": job, "actions": [LOOKED], **said})
        return device.push(m, {**op, "device_time": "2026-12-23T11:59:00Z"})

    out = close(first)
    assert out["ops"][0]["status"] == "applied", out
    assert m.work_order(first)["legal"][0]["missing"] == ["who", "result", "proof"]
    second = _job(m, vessel["inspect"])
    out = close(second, legal=[PASS])
    assert out["ops"][0]["status"] == "applied", out
    assert m.work_order(second)["legal"][0]["result"] == "passed"
    _same_after_rebuild(m)


def test_an_open_plan_draft_isnt_out_of_date_because_a_result_was_given(m, vessel):  # noqa: F811
    from backend.maintenance import plan_drafts

    job = _job(m, vessel["inspect"])
    before = [plan_drafts._fields(m.s.node(m.org, x)) for x in (vessel["inspect"], vessel["pos"], job)]
    m.close_work_order(job, [LOOKED], legal=[PASS])
    m.add_document("https://example.com/cert", "Certificate", target_id=job)
    assert [plan_drafts._fields(m.s.node(m.org, x)) for x in (vessel["inspect"], vessel["pos"], job)] == before


def test_old_logs_have_nothing_new_and_read_as_they_did(m, vessel):  # noqa: F811
    job = _job(m, vessel["drain"])
    m.close_work_order(job, [])
    assert "legal" not in m._get(job, "WorkOrder") and _events(m, "work_order.legal_answered") == []


def test_the_documents_module_still_keeps_the_one_size_limit():
    assert documents.MAX_UPLOAD_BYTES == 20 * 1024 * 1024


def test_it_is_marked_on_the_calendar_and_on_the_job(m, vessel):  # noqa: F811
    job, drain = _job(m, vessel["inspect"]), _job(m, vessel["drain"])
    m.create_task(vessel["pos"], "Check the gauge", 1, "months", last_done="2026-12-01", source="statutory")
    read = m.calendar("2026-12-23", "2027-01-20")
    entries = {(x["kind"], x["name"]): x.get("by_law") for d in [*read["days"], read["late"], read["no_date"]] for x in d["entries"]}
    assert entries[("job", m.work_order(job)["title"])] is True and entries[("job", m.work_order(drain)["title"])] is None
    assert entries[("visit", "Check the gauge")] is True
    assert m.work_order(job)["by_law"] is True and m.work_order(drain)["by_law"] is False
