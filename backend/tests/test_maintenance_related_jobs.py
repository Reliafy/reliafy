"""Jobs that have to do with each other (Dec 2026): links between two (job_links.py), a job copied
(job_copy.py), and the Orders page's saved views (order_views.py)."""

import pytest

from backend.maintenance import job_links, order_views
from backend.maintenance.core.errors import Invalid, LimitReached, NotFound, WorkManagementOff
from backend.tests.test_maintenance_assigned import (  # noqa: F401 - fixtures
    ANA, BEN, CAM, ORG, _group, _leaves, _pump, _same_after_rebuild, _types, as_, db, m, today,
)


def _job(m, on, title, **kw):
    return m.open_work_order(on, title, **kw)["id"]


def _next_due(m, task):
    return m._task_view(m.s.node(ORG, task))["next_due"]


def _related(m, id):
    return [(r["how"], r["title"], r["by_hand"]) for r in m.work_order(id)["related"]]


# ---- links -----------------------------------------------------------------------------------

def test_each_job_shows_the_other(m):
    pump = _pump(m)
    fan = m.create_position("Fan")["id"]
    first, second, third = _job(m, pump, "Isolate the line"), _job(m, pump, "Replace the seal"), _job(m, fan, "Balance the fan")
    m.link_jobs(second, first, "waits_for")
    m.link_jobs(second, third, "same_cause")
    assert _related(m, second) == [("waits_for", "Isolate the line", True), ("same_cause", "Balance the fan", True)]
    assert _related(m, first) == [("waited_for_by", "Replace the seal", True)]
    assert _related(m, third) == [("same_cause", "Replace the seal", True)]
    [row] = m.work_order(third)["related"]
    assert (row["subject"]["name"], row["status"]) == ("Feed pump", "open")
    _same_after_rebuild(m)
    # Taken off from either end, both sides are clear, and as they were before.
    m.unlink_jobs(first, second, "waited_for_by")
    m.unlink_jobs(third, second, "same_cause")
    assert _related(m, first) == _related(m, second) == _related(m, third) == []
    assert not m.s.node(ORG, second)["links"] and not m.s.node(ORG, third)["links"]
    _same_after_rebuild(m)


def test_what_a_job_waits_for_is_on_its_row_until_its_done(m):
    pump = _pump(m)
    first = _job(m, pump, "Isolate the line", due="2026-11-20")
    second = _job(m, pump, "Replace the seal")
    m.link_jobs(second, first, "waits_for")
    row = next(w for w in m.work_orders(status="open") if w["id"] == second)
    assert [(w["title"], w["due"]) for w in row["waits_for"]] == [("Isolate the line", "2026-11-20")]
    assert "waits_for" not in next(w for w in m.work_orders(status="open") if w["id"] == first)
    # It's a warning: starting it goes ahead, and the answer still says what it waits for.
    started = m.set_work_status(second, "in_progress")
    assert (started["status"], len(started["waits_for"])) == ("in_progress", 1)
    m.close_work_order(first, [{"kind": "other"}])
    assert "waits_for" not in m.work_order(second)
    assert _related(m, second) == [("waits_for", "Isolate the line", True)]  # the link stays, for what happened
    m.close_work_order(second, [{"kind": "other"}])
    _same_after_rebuild(m)


def test_a_link_that_cant_be(m):
    pump = _pump(m)
    a, b, c = (_job(m, pump, x) for x in ("A", "B", "C"))
    done, gone = _job(m, pump, "Done"), _job(m, pump, "Gone")
    m.close_work_order(done, [{"kind": "other"}])
    m.cancel_work_order(gone)
    m.link_jobs(a, b, "waits_for")
    m.link_jobs(b, c, "waits_for")
    before = len(_types(m))
    for one, other, how, words in (
            (a, a, "same_cause", "itself"), (a, b, "waits_for", "already"), (b, a, "waited_for_by", "Say how"),
            (b, a, "waits_for", "wait for the other"), (c, a, "waits_for", "wait for the other"),
            (a, done, "waits_for", "nothing to wait for"), (a, gone, "waits_for", "nothing to wait for"),
            (done, a, "waits_for", "doesn't wait"), (a, b, "", "Say how"), (a, b, None, "Say how")):
        with pytest.raises(Invalid, match=words):
            m.link_jobs(one, other, how)
    for one, other in ((a, "nope"), ("nope", a), (a, None), (a, pump)):
        with pytest.raises(NotFound):
            m.link_jobs(one, other, "same_cause")
    with pytest.raises(Invalid, match="aren't linked"):
        m.unlink_jobs(a, c, "waits_for")
    assert len(_types(m)) == before
    m.link_jobs(a, done, "same_cause")  # a finished job can still have the same cause
    m.link_jobs(a, b, "same_cause")  # and two jobs can be linked two ways
    assert [r[0] for r in _related(m, b)] == ["waits_for", "waited_for_by", "same_cause"]


def test_a_job_has_twenty_links_at_most(m, monkeypatch):
    monkeypatch.setattr(job_links, "MAX_LINKS", 2)
    pump = _pump(m)
    one = _job(m, pump, "One")
    others = [_job(m, pump, f"Job {n}") for n in range(3)]
    for other in others[:2]:
        m.link_jobs(one, other, "same_cause")
    for pair in ((one, others[2]), (others[2], one)):
        with pytest.raises(Invalid, match="the most there can be"):
            m.link_jobs(*pair, "same_cause")


def test_a_repair_linked_by_hand_is_the_link_a_finding_makes(m):
    pump = _pump(m)
    task = m.create_task(pump, "Check the seal", interval=1, unit="months")["id"]
    look, look2 = _job(m, pump, "Check the seal", task_id=task), _job(m, pump, "Look again")
    repair, spare = _job(m, pump, "Replace the seal"), _job(m, pump, "Paint it")
    m.link_jobs(repair, look, "repair_from")
    assert m.work_order(repair)["raised_from"]["id"] == look
    assert _related(m, look) == [("repair", "Replace the seal", True)]
    with pytest.raises(Invalid, match="one of those"):
        m.link_jobs(repair, look2, "repair_from")
    with pytest.raises(Invalid, match="both ways"):
        m.link_jobs(look, repair, "repair_from")
    m.unlink_jobs(look, repair, "repair")
    assert m.work_order(repair)["raised_from"] is None and _related(m, look) == []
    # One raised from a finding stays with it.
    m.close_work_order(look, [{"kind": "inspect", "finding": "degraded", "notes": "Weeping"}])
    key = m.work_order(look)["follow_ups"][0]["key"]
    raised = m.raise_follow_up(look, key)
    raised = raised.get("id") or raised["work_order"]["id"]
    [link] = _related(m, raised)
    assert (link[0], link[2]) == ("repair_from", False)
    for one, other, how in ((raised, look, "repair_from"), (look, raised, "repair")):
        with pytest.raises(Invalid, match="stay linked"):
            m.unlink_jobs(one, other, how)
    with pytest.raises(Invalid, match="already"):
        m.link_jobs(raised, look, "repair_from")
    assert spare and _related(m, spare) == []
    _same_after_rebuild(m)


# ---- a copy -----------------------------------------------------------------------------------

def _whole_job(m):
    """A job with something of everything a copy takes: (pump, seal, store, the job)."""
    store = m.create_location("Main store")["id"]
    pump = _pump(m)
    seal = m.create_part("S-100", "Mechanical seal", unit_cost=120)["id"]
    m.adjust_stock(seal, store, 5, "bought")
    task = m.create_task(pump, "Replace the seal", interval=6, unit="months", start="2026-11-12", instructions="Drain it first.",
                         checklist=[{"text": "Gland follower square"},
                                    {"text": "Vibration", "kind": "number", "unit": "mm/s", "highest": 4.5}])["id"]
    m.set_task_resources(task, {"tools": [{"name": "Seal puller"}], "labour": [{"trade": "Fitter", "people": 2, "hours": 1.5}],
                                "access": {"permits": ["Isolation"], "isolation": "Lock out MCC 4"},
                                "spares": [{"part_id": seal, "qty": 1}, {"name": "O-ring 40 mm", "qty": 2}]})
    job = _job(m, pump, "Replace the seal", task_id=task, due="2026-11-12", notes="Ask for the crane.", trade="Fitter")
    m.assign_work_orders([job], [{"uid": BEN["uid"]}, {"name": "Acme Pumps"}])
    m.prioritise_work_orders([job], "high")
    return pump, seal, store, task, job


def test_a_copy_says_what_the_job_said(m):
    pump, seal, store, task, job = _whole_job(m)
    m.plan_job_part(job, seal, 3)
    m.set_job_store(job, store)
    m.check_item(job, 0)
    m.check_item(job, 1, value=2.1)
    m.close_work_order(job, [{"kind": "other"}], on="2026-11-11")
    due = _next_due(m, task)

    new = m.copy_work_order(job, due="2026-12-01", planned_for="2026-11-30")
    assert new["id"] != job and new["number"] > m.work_order(job)["number"]
    assert {k: new[k] for k in ("title", "type", "status", "trade", "notes", "priority", "due", "planned_for", "instructions")} \
        == {"title": "Replace the seal", "type": m.work_order(job)["type"], "status": "planned" if new["status"] == "planned" else "open",
            "trade": "Fitter", "notes": "Ask for the crane.", "priority": "high", "due": "2026-12-01",
            "planned_for": "2026-11-30", "instructions": "Drain it first."}
    assert (new["subject"]["id"], new["opened"]) == (pump, "2026-11-11")
    assert [x["uid"] or x["name"] for x in new["people"]] == [BEN["uid"], "Acme Pumps"]
    assert [(c["text"], c["done"], "answer" in c) for c in new["checklist"]] == [
        ("Gland follower square", False, False), ("Vibration", False, False)]
    assert new["checklist"][1]["ask"]["highest"] == 4.5
    [needs] = new["needs"]["tasks"]
    assert (needs["task_id"], needs["name"], needs["permits"], needs["isolation"]) == (
        None, "Replace the seal", ["Isolation"], "Lock out MCC 4")
    assert "why" not in needs or not needs["why"]
    parts = m.job_parts(new["id"])
    assert [(r["part"]["id"], r["planned"]) for r in parts["parts"]] == [(seal, 3)] and parts["store"]["id"] == store
    assert parts["unnamed"][0]["name"] == "O-ring 40 mm"
    assert _related(m, new["id"]) == [("copy_of", "Replace the seal", False)]
    assert _related(m, job) == []  # the original is as it was

    # It is for none of its tasks: it isn't a visit, and closing it renews nothing.
    assert new["task"] is None and not new["is_visit"] and m.s.out(ORG, new["id"], "FOR") == []
    m.close_work_order(new["id"], [{"kind": "other"}])
    now = _next_due(m, task)
    assert now == due
    _same_after_rebuild(m)


def test_a_copy_has_no_date_until_its_given_one_and_takes_new_words(m):
    *_, job = _whole_job(m)
    plain = m.copy_work_order(job)
    assert (plain["due"], plain["planned_for"], plain["notes"]) == (None, None, "Ask for the crane.")
    renamed = m.copy_work_order(job, title="Seal on the spare", notes="")
    assert (renamed["title"], renamed["notes"]) == ("Seal on the spare", "")
    for kw, words in (({"title": " "}, "required"), ({"due": "soon"}, "date"), ({"planned_for": "2026-13-01"}, "date")):
        before = len(_types(m))
        with pytest.raises(Invalid, match=words):
            m.copy_work_order(job, **kw)
        assert len(_types(m)) == before
    with pytest.raises(NotFound):
        m.copy_work_order("nope")


def test_a_copy_leaves_out_who_and_what_has_gone(m, db, as_):
    *_, job = _whole_job(m)
    _leaves(db, BEN)
    m = as_(ANA)  # asked again, as each request is
    assert [x["name"] for x in m.copy_work_order(job)["people"]] == ["Acme Pumps"]
    pump = _pump(m)
    seal = m.create_position("Seal", parent_id=pump)["id"]
    round_ = _job(m, pump, "Look round")
    assert m.copy_work_order(round_)["checklist"] == []
    m.retire_position(pump, cascade=True)
    with pytest.raises(Invalid, match="retired"):
        m.copy_work_order(round_)
    assert seal


def test_a_packages_job_copied_is_one_list_of_steps(m):
    pump = _pump(m)
    motor = m.create_position("Motor", parent_id=pump)["id"]
    oil = m.create_task(pump, "Change the oil", interval=1, unit="months", start="2026-11-16", trade="Fitter",
                        instructions="Warm it up first.", checklist=[{"text": "Magnet clean", "kind": "pass_fail"}])["id"]
    ring = m.create_task(motor, "Check the slip rings", interval=1, unit="months", start="2026-11-16", trade="Electrician")["id"]
    m.set_task_resources(oil, {"tools": [{"name": "Drain pan"}], "access": {"permits": ["Hot oil"]}, "labour": [{"people": 1, "hours": 1}]})
    m.set_task_resources(ring, {"tools": [{"name": "Megger"}], "access": {"permits": ["Electrical"], "isolation": "Lock out MCC 2"}})
    package = m.create_package("Monthly", position_id=pump, anchor="2026-11-16", every=1, unit="months", tasks=[oil, ring])["id"]
    job = m.raise_package_visit(package)
    job = job.get("work_order_id") or job.get("id") or job["work_order"]["id"]
    m.mark_line(job, oil, "done")

    new = m.copy_work_order(job)
    assert "package" not in new and new["due"] is None and not new.get("lines")
    assert [(c["text"], c["done"], c.get("position_id"), c.get("task_id")) for c in new["checklist"]] == [
        ("Change the oil", False, None, None), ("Magnet clean", False, None, None),
        ("Motor: Check the slip rings", False, motor, None)]
    assert new["instructions"] == "Change the oil\nWarm it up first."
    assert [(x["name"], x["permits"]) for x in new["needs"]["tasks"]] == [
        ("Change the oil", ["Hot oil"]), ("Motor: Check the slip rings", ["Electrical"])]
    assert sorted(new["needs"]["together"]["permits"]) == ["Electrical", "Hot oil"]
    # The package still has its one open visit, and closing the copy leaves it there.
    m.close_work_order(new["id"], [{"kind": "other"}])
    assert m.work_order(job)["status"] == "open"
    # A copy of the copy is the same again.
    again = m.copy_work_order(new["id"])
    assert again["checklist"] == new["checklist"] or [c["text"] for c in again["checklist"]] == [c["text"] for c in new["checklist"]]
    assert [x["name"] for x in again["needs"]["tasks"]] == [x["name"] for x in new["needs"]["tasks"]]
    _same_after_rebuild(m)


# ---- saved views ---------------------------------------------------------------------------------

def _views(m):
    return [(v["name"], v["everyone"], v["tab"], v["filters"]) for v in m.order_views()["views"]]


def test_a_view_is_for_whoever_saved_it_or_for_everyone(m, as_):
    ben = as_(BEN)
    place = m.create_location("North site")["id"]
    mine = m.save_order_view("My urgent", "open", {"person": "me", "priority": "urgent", "q": ""})
    m.save_order_view("North site", filters={"location": place, "kind": "hand"}, everyone=True)
    assert _views(m) == [("My urgent", False, "open", {"person": "me", "priority": "urgent"}),
                         ("North site", True, "open", {"location": place, "kind": "hand"})]
    assert _views(ben) == [("North site", True, "open", {"location": place, "kind": "hand"})]
    ben.save_order_view("My urgent", "closed", {"q": "seal"})  # his own may have the same name
    assert [v[0] for v in _views(ben)] == ["My urgent", "North site"] and len(_views(m)) == 2
    for act in (lambda: ben.remove_order_view(mine["id"]), lambda: ben.save_order_view("Ha", view_id=mine["id"])):
        with pytest.raises(NotFound):
            act()
    _same_after_rebuild(m)
    left = m.remove_order_view(mine["id"])
    assert [v["name"] for v in left["views"]] == ["North site"]
    _same_after_rebuild(m)


def test_a_view_changed_and_refused(m, as_):
    out = m.save_order_view("Due soon", "due", {"weeks": 2})
    assert out["views"][0]["filters"] == {"weeks": "2"}
    before = len(_types(m))
    m.save_order_view(view_id=out["id"])  # nothing changed, nothing kept
    m.save_order_view("Due soon", "due", {"weeks": "2"}, view_id=out["id"])
    assert len(_types(m)) == before
    m.save_order_view("Due in a fortnight", view_id=out["id"])
    m.save_order_view(everyone=True, view_id=out["id"])
    assert _views(as_(BEN)) == [("Due in a fortnight", True, "due", {"weeks": "2"})]
    as_(BEN).save_order_view(tab="closed", filters={"q": "seal"}, view_id=out["id"])  # everyone's is anyone's to change
    assert _views(m) == [("Due in a fortnight", True, "closed", {"q": "seal"})]
    for given, words in ((("",), "required"), (("x" * 61,), "60"), (("A", "later"), "tabs"), (("A", "due", {"person": "me"}), "narrowed"),
                         (("A", "open", {"kind": "mine"}), "kind"), (("A", "open", {"priority": "soon"}), "priority"),
                         (("A", "due", {"weeks": "0"}), "whole number"), (("A", "open", ["q"]), "by name"),
                         (("A", "open", {"q": "x" * 201}), "200"), (("due in a FORTNIGHT", "open", {}, True), "already")):
        with pytest.raises(Invalid, match=words):
            m.save_order_view(*given)
    with pytest.raises(NotFound):
        m.save_order_view("A", "open", {"location": "nowhere"})
    _same_after_rebuild(m)


def test_a_workspace_holds_so_many_views(m, monkeypatch):
    monkeypatch.setattr(order_views, "MAX_VIEWS", 1)
    first = m.save_order_view("One", "open", {"priority": "none"})["id"]
    with pytest.raises(LimitReached, match="saved views"):
        m.save_order_view("Two")
    m.save_order_view("Uno", view_id=first)
    m.remove_order_view(first)
    m.save_order_view("Two")


# ---- the rest of the workspace --------------------------------------------------------------------

def test_a_workspace_that_uses_none_of_it_reads_as_before(m):
    pump = _pump(m)
    job = _job(m, pump, "Replace the seal")
    node = m.s.node(ORG, job)
    assert not {"links", "copied_from"} & set(node)
    assert "waits_for" not in m.work_orders(status="open")[0]
    assert m.work_order(job)["related"] == [] and m.order_views() == {"views": []}


def test_with_work_orders_off_none_of_it_answers(m):
    pump = _pump(m)
    a, b = _job(m, pump, "A"), _job(m, pump, "B")
    view = m.save_order_view("Mine")["id"]
    m.set_work_orders(False)
    for act in (lambda: m.copy_work_order(a), lambda: m.link_jobs(a, b, "same_cause"), lambda: m.unlink_jobs(a, b, "same_cause"),
                m.order_views, lambda: m.save_order_view("Two"), lambda: m.remove_order_view(view), lambda: m.job_sheets([a])):
        with pytest.raises(WorkManagementOff):
            act()


def test_an_assets_history_can_be_erased_and_the_jobs_linked_to_its_own_stay(m):
    """An operator's purge takes whatever holds an id of what goes: a link holds the other job's with a mark, so
    each asset's jobs go or stay with it."""
    from backend.maintenance import purge

    pump, fan = _pump(m), m.create_position("Fan")["id"]
    kept, gone = _job(m, pump, "Replace the seal"), _job(m, fan, "Balance the fan")
    m.link_jobs(kept, gone, "waits_for")
    m.link_jobs(gone, kept, "same_cause")
    m.save_order_view("Mine")
    before = m.s.snapshot(ORG)
    going = purge.closure(m.s, ORG, [fan])
    assert {fan, gone} <= going and not {pump, kept} & going
    plan = purge.plan(m.s, ORG, going)
    assert plan["mixed"] == []
    m.s.log.purge(ORG, plan["seqs"], "2026-11-11")
    m.s.sync()
    check = purge.compare(before, m.s.snapshot(ORG), going)
    assert (check["left"], check["nodes_changed"], check["edges_changed"]) == ([], 0, 0)
    assert _related(m, kept) == [] and "waits_for" not in m.work_order(kept)
    _same_after_rebuild(m)
