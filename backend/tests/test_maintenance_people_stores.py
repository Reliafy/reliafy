"""Who does the work and what the stores hold, together: My work says which of my jobs will be short of parts,
as each job's own page does, and what a job says of both is in the full export and sent to a webhook."""

import io
import json
import zipfile

from backend.maintenance import export_all, webhook_events
from backend.maintenance.service import Maintenance
from backend.tests.test_maintenance_assigned import (  # noqa: F401 - fixtures
    ANA, BEN, CAM, ORG, _group, _same_after_rebuild, as_, db, m, today,
)


def _world(m):
    site = m.create_location("North site")["id"]
    store = m.create_location("Main store")["id"]
    pump = m.create_position("Pump 1", location_id=site)["id"]
    seal = m.create_part("S-100", "Mechanical seal", unit_cost=120)["id"]
    m.adjust_stock(seal, store, 1, "bought")
    return pump, store, seal


def _job(m, pump, title, due, people, seal=None, store=None, many=1):
    job = m.open_work_order(pump, title, due=due)["id"]
    m.assign_work_orders([job], people)
    if seal:
        m.plan_job_part(job, seal, many)
        m.set_job_store(job, store)
    return job


def _rows(work):
    return {w["id"]: w for key in ("late", "this_week", "later") for w in work[key]}


def _as_its_page_says(m, work):
    """My work and each job's own page agree on what's short."""
    for id, w in _rows(work).items():
        page = [(x["part"]["id"], x["short"], x["lands"]) for r in m.job_parts(id)["parts"] for x in r["from"] if x["short"]]
        assert [(x["part"]["id"], x["short"], x["lands"]) for x in w.get("short_parts", [])] == page, w["title"]


def test_my_work_says_which_of_my_jobs_are_short_of_parts(m, as_):
    pump, store, seal = _world(m)
    fitters = _group(m, "g-fit", "Fitters", BEN, CAM)
    first = _job(m, pump, "Replace the seal", "2026-11-13", [{"uid": BEN["uid"]}], seal, store)
    second = _job(m, pump, "Replace the other seal", "2026-11-30", [fitters], seal, store, 2)
    plain = _job(m, pump, "Clean the strainer", "2026-11-13", [{"uid": BEN["uid"]}])
    for who in (BEN, CAM):
        work = as_(who).my_work()
        assert ("short_parts" in _rows(work)[second]) and "short_parts" not in _rows(work).get(first, {})
        _as_its_page_says(m, work)
    [short] = _rows(as_(CAM).my_work())[second]["short_parts"]
    assert (short["part"]["part_number"], short["short"], short["lands"]) == ("S-100", 2, None)
    assert "short_parts" not in _rows(as_(BEN).my_work())[plain]
    # On order in time, it isn't short; late, it is, and the day it lands is said.
    order = m.place_part_order(seal, store, 2, "Acme Pumps", expected="2026-11-20")["id"]
    assert "short_parts" not in _rows(as_(CAM).my_work())[second]
    m.update_part_order(order, expected="2026-12-10")
    work = as_(CAM).my_work()
    assert _rows(work)[second]["short_parts"][0]["lands"] == "2026-12-10"
    _as_its_page_says(m, work)
    _same_after_rebuild(m)


def test_what_comes_first_takes_the_parts_somebody_elses_or_a_visit(m, as_):
    """A job of mine is short because of work that isn't mine: another's job, or a visit the plan has coming."""
    pump, store, seal = _world(m)
    mine = _job(m, pump, "Replace the seal", "2026-12-20", [{"uid": BEN["uid"]}], seal, store)
    assert "short_parts" not in _rows(as_(BEN).my_work())[mine]
    other = _job(m, pump, "Seal for the spare pump", "2026-11-12", [{"uid": CAM["uid"]}], seal, store)
    work = as_(BEN).my_work()
    assert _rows(work)[mine]["short_parts"][0]["short"] == 1
    _as_its_page_says(m, work)
    m.cancel_work_order(other)
    assert "short_parts" not in _rows(as_(BEN).my_work())[mine]
    m.set_place_store(m.s.out(m.org, pump, "LOCATED_AT")[0]["id"], store)
    task = m.create_task(pump, "Change the seal", interval=1, unit="months", start="2026-12-01")["id"]
    m.set_task_resources(task, {"spares": [{"part_id": seal, "qty": 1}]})
    work = as_(BEN).my_work()
    assert _rows(work)[mine]["short_parts"][0]["short"] == 1
    _as_its_page_says(m, work)


def test_a_part_that_took_anothers_place_is_the_one_thats_short(m, as_):
    pump, store, seal = _world(m)
    new = m.create_part("S-200", "Mechanical seal, mark 2")["id"]
    m.supersede_part(seal, new)
    job = _job(m, pump, "Replace the seals", "2026-11-30", [{"uid": BEN["uid"]}], seal, store, 3)
    work = as_(BEN).my_work()
    assert [(x["part"]["part_number"], x["short"]) for x in _rows(work)[job]["short_parts"]] == [("S-200", 2)]
    _as_its_page_says(m, work)


def test_with_no_store_or_no_parts_nothing_is_said_or_worked_out(m, as_, monkeypatch):
    from backend.maintenance import part_needs

    def never(*_a, **_k):
        raise AssertionError("the stores were read")

    def quietly():
        with monkeypatch.context() as patch:
            patch.setattr(part_needs, "_Stores", never)
            return _rows(as_(BEN).my_work())[job]
    pump = m.create_position("Pump 1")["id"]
    seal = m.create_part("S-100", "Mechanical seal")["id"]
    job = _job(m, pump, "Replace the seal", None, [{"uid": BEN["uid"]}])
    m.plan_job_part(job, seal, 1)  # a part, and no store
    assert "short_parts" not in quietly()
    m.plan_job_part(job, seal, None)
    m.adjust_stock(seal, m.create_location("Main store")["id"], 1, "bought")  # a store, and no part
    assert "short_parts" not in quietly()


def test_the_export_and_the_webhooks_hold_both(m):
    pump, store, seal = _world(m)
    m.set_usual_rate(BEN["uid"], 73.31)
    job = _job(m, pump, "Replace the seal", "2026-11-30", [{"uid": BEN["uid"]}, {"uid": CAM["uid"]}], seal, store, 2)
    m.prioritise_work_orders([job], "urgent")
    m.log_labour(job, 2, uid=BEN["uid"])
    order = m.place_part_order(seal, store, 2, "Acme Pumps", expected="2026-11-20")["id"]
    m.receive_part_order(order, 1)

    quiet = Maintenance(m.s, ORG, None)
    out = io.BytesIO()
    export_all.write_zip(quiet, out)
    with zipfile.ZipFile(io.BytesIO(out.getvalue())) as z:
        tables = {n: json.loads(z.read(f"json/{n}.json")) for n in ("work_orders", "planned_parts", "part_orders", "part_receipts")}
    [row] = tables["work_orders"]
    assert (row["assignee"], row["others"], row["priority"], row["private_hours"], row["store"]) == (
        "Ben Okafor", ["Cam Doyle"], "urgent", 2, "Main store")
    assert all(len(tables[n]) == 1 for n in ("planned_parts", "part_orders", "part_receipts"))

    kinds = webhook_events.EVENT_TYPES
    assert {"work_order.assigned", "work_order.priority_set", "part_order.placed", "part_order.received"} <= set(kinds)
    sent = [webhook_events.body(quiet, {"id": ORG, "name": "Northside"}, w) for e in m.s.log.since(0)
            for w in webhook_events.of_logged({"id": str(e["seq"]), "at": "2026-11-11T00:00:00Z", **e})]
    assert [x["type"] for x in sent] == ["work_order.opened", "work_order.assigned", "work_order.priority_set",
                                        "part_order.placed", "part_order.received"]
