"""What failed, said or put right on a job that has closed (backend/maintenance/failure_said.py): it counts from then on
as if it had been said at the close, the job keeps what it said before, and a model fitted to the old answer is said to
be out of date. All synthetic data."""

import mongomock
import pytest

from backend.maintenance import export_all, kept_year, position_models as pm, webhook_events
from backend.maintenance.core.errors import Invalid, NotFound
from backend.maintenance.failure_ranking import failure_ranking
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.tests.maintenance_people import ENDED, FREE, MEMBER_FREE, MEMBER_PRO, OWNER, PRO
from backend.tests.test_maintenance_mcp import _ok, _session, env  # noqa: F401
from backend.tests.test_maintenance_people_api import _asks, on  # noqa: F401
from backend.tests.test_maintenance_performance_visits import _same_after_rebuild, today  # noqa: F401
from backend.tests.test_recorded_failures import YEAR, job, repair, replaced

FOUND = {"kind": "inspect", "finding": "found_failed"}
SWAPPED = {"kind": "replace", "new_item": {"name": "New one"}}  # as a planned one
MODE = "Seal leaking"


def _plant(today, name="a"):  # noqa: F811
    """A line of a pump with a coupling inside it, each with an item, and a fan with nothing fitted."""
    m = Maintenance(GraphStore(":memory:", PROJECTORS), f"user-{name}", "ana")
    m.signed_in_as = "Ana Ruiz"
    today.read = m._memo.clear
    m.line = m.create_position("Line")["id"]
    m.pump = m.create_position("Pump", parent_id=m.line, position_class="Duty pump")["id"]
    m.coupling = m.create_position("Coupling", parent_id=m.pump)["id"]
    m.fan = m.create_position("Fan", parent_id=m.line)["id"]
    today.set("2026-01-01")
    for at in (m.pump, m.coupling):
        m.fit(at, new_item={"name": "Unit"}, on="2026-01-01")
    today.set("2026-10-10")
    return m


@pytest.fixture()
def m(today):  # noqa: F811
    return _plant(today)


def _counts(m):
    """What the failure ranking, Performance and the lives a model is fitted to make of it, without ids."""
    ranked = {r["name"]: r["failures"] for r in failure_ranking(
        m, m.line, group_by="failure_mode", window="range", since=YEAR["start"], until=YEAR["end"])["rows"] if r["failures"]}
    figure = m.performance(**YEAR)["figures"]["availability"]
    listed = [(r["at"]["name"], r["date"], r["text"]) for r in m.performance_rows("availability", part="failures", **YEAR)["rows"]]
    lives = {at: [{k: v for k, v in r.items() if k not in ("fitment_id", "found_failed")} for r in m.life_data(at)]
             for at in (m.pump, m.coupling, m.fan)}
    return ranked, {p["key"]: p["value"] for p in figure["parts"]}, figure["unnamed"], sorted(listed), list(lives.values())


@pytest.mark.parametrize("at", ["pump", "fan"])
@pytest.mark.parametrize(("left_out", "named"), [
    ([repair()], [repair(MODE)]), ([FOUND], [{**FOUND, "failure_mode_text": MODE}]), ([SWAPPED], [replaced(MODE)]),
    ([{**SWAPPED, "reason": "failure"}], [replaced(MODE)]), ([repair("Noisy")], [repair(MODE)]),
    ([replaced("Noisy")], [replaced(MODE)]), ([FOUND, repair()], [FOUND, repair(MODE)])])
def test_it_counts_as_if_it_had_been_said_at_the_close(today, at, left_out, named):  # noqa: F811
    after, at_close = _plant(today, "after"), _plant(today, "close")
    closed = job(after, getattr(after, at), "2026-05-04", *left_out)
    job(at_close, getattr(at_close, at), "2026-05-04", *named)
    assert _counts(after) != _counts(at_close)
    said = after.say_what_failed(closed["id"], closed["actions"][-1]["id"], failure_mode_text=MODE)
    assert said["actions"][-1]["failure_mode"]["text"] == MODE
    assert _counts(after) == _counts(at_close)
    _same_after_rebuild(after, **YEAR)
    assert _counts(after) == _counts(at_close)


def test_the_job_keeps_who_said_it_when_and_what_it_said_before(m, today):  # noqa: F811
    closed = job(m, m.pump, "2026-05-04", repair("Noisy"))
    assert closed["what_failed"] == {"can": [{"action_id": closed["actions"][0]["id"], "places": [{"id": m.pump, "name": "Pump"}],
                                              "position_id": m.pump, "reason": None}]}
    leaking = m.add_failure_mode(m.pump, MODE)["id"]
    m.say_what_failed(closed["id"], failure_mode_id=leaking)
    today.set("2026-10-12")
    m.signed_in_as = "Ben Cole"
    said = m.say_what_failed(closed["id"], failure_mode_text="")  # it isn't known after all
    assert said["actions"][0]["failure_mode"] is None
    of = closed["actions"][0]["id"]
    assert said["what_failed"]["changes"] == [
        {"action_id": of, "on": "2026-10-10", "text": MODE, "reason": None, "was": {"text": "Noisy", "reason": None}, "made": False, "by": "Ana Ruiz"},
        {"action_id": of, "on": "2026-10-12", "text": None, "reason": None, "was": {"text": MODE, "reason": None}, "made": False, "by": "Ben Cole"}]
    assert said["close_notes"] == closed["close_notes"] and said["closed"] == "2026-05-04"
    # The close says what it said: only an event of its own was added.
    [recorded] = [e["payload"] for e in m.s.log.since(0) if e["type"] == "action.recorded"]
    assert recorded["failure_mode_id"] != leaking
    [first, second] = [e for e in m.s.log.since(0) if e["type"] == "action.failure_said"]
    assert first["payload"]["was"]["failure_mode_id"] == recorded["failure_mode_id"] and second["payload"]["by"] == "ana"
    _same_after_rebuild(m, **YEAR)


def test_a_replacement_put_down_as_planned_and_one_as_a_failure(m):
    closed = job(m, m.pump, "2026-05-04", SWAPPED)
    assert closed["what_failed"]["can"][0]["reason"] == "planned"
    said = m.say_what_failed(closed["id"], reason="failure")  # it failed: how isn't known
    assert (said["what_failed"]["can"][0]["reason"], said["actions"][0]["failure_mode"]) == ("failure", None)
    assert [r["c"] for r in m.life_data(m.pump)] == [0, 1]
    said = m.say_what_failed(closed["id"], failure_mode_text=MODE)
    said = m.say_what_failed(closed["id"], reason="planned")  # said by mistake
    assert (said["what_failed"]["can"][0]["reason"], said["actions"][0]["failure_mode"]) == ("planned", None)
    assert said["what_failed"]["changes"][-1]["was"] == {"text": MODE, "reason": "failure"}
    assert [r["c"] for r in m.life_data(m.pump)] == [1, 1]
    for given in ({"reason": "planned", "failure_mode_text": MODE}, {"reason": "worn"}, {"reason": "planned"}):
        with pytest.raises(Invalid):
            m.say_what_failed(closed["id"], **given)
    _same_after_rebuild(m, **YEAR)


def test_a_corrective_job_closed_with_nothing_recorded(m):
    """It's a repair, on the day the job closed, of what was fitted then."""
    before = [job(m, m.pump, on) for on in ("2026-03-01", "2026-05-04")]
    job(m, m.pump, "2026-05-04", SWAPPED)
    for closed, item in ((before[0], "Unit"), (before[1], "Unit"), (job(m, m.pump, "2026-06-01"), "New one")):
        [can] = closed["what_failed"]["can"]
        assert (can["action_id"], can["position_id"]) == (None, m.pump) and [p["name"] for p in can["places"]] == ["Pump", "Pump › Coupling"]
        said = m.say_what_failed(closed["id"], failure_mode_text=MODE)
        [did] = said["actions"]
        assert (did["kind"], did["failure_mode"]["text"]) == ("repair", MODE) and said["what_failed"]["changes"][0]["made"] is True
        on_item = [m._fitment_view(f)["item"]["name"] for f in m.s.out(m.org, did["id"], "ON")]
        assert on_item == [item]
        assert [x["action_id"] for x in said["what_failed"]["can"]] == [did["id"]]  # and now it's that repair's
    assert _counts(m)[1]["failures"] == 3
    # On what's inside it, and on an asset with nothing fitted.
    inside = job(m, m.pump, "2026-07-01")
    m.say_what_failed(inside["id"], failure_mode_text="Worn", position_id=m.coupling)
    bare = job(m, m.fan, "2026-07-01", {"kind": "other", "notes": "Had a look"})
    m.say_what_failed(bare["id"], failure_mode_text="Belt slipping")
    assert [x[:2] for x in _counts(m)[3] if x[1] == "2026-07-01"] == [("Coupling", "2026-07-01"), ("Fan", "2026-07-01")]
    _same_after_rebuild(m, **YEAR)
    # Nothing failed on a check, or on a job somebody looked at and found all right.
    assert "what_failed" not in m.close_work_order(m.open_work_order(m.pump, "Check", type="inspection")["id"], on="2026-07-02")
    assert "what_failed" not in job(m, m.pump, "2026-07-03", {"kind": "inspect", "finding": "ok"})


def test_on_an_items_job_it_was_where_the_item_was_that_day(m):
    unit = m.position(m.pump)["fitted"]["item"]["id"]
    closed = m.close_work_order(m.open_work_order(None, "Leaking", type="corrective", item_id=unit)["id"], on="2026-05-04")
    m.move_item(unit, m.fan, on="2026-06-01")
    [can] = m.work_order(closed["id"])["what_failed"]["can"]
    assert can["places"] == [{"id": m.pump, "name": "Pump"}]
    m.say_what_failed(closed["id"], failure_mode_text=MODE)
    assert _counts(m)[3] == [("Pump", "2026-05-04", f"Repaired: {MODE}")]


def test_a_visit_to_several_assets_asks_which(m):
    yard = m.create_location("Yard")["id"]
    m.update_position(m.line, location_id=yard)
    other = m.create_position("Blower", parent_id=m.line)["id"]
    tasks = [m.create_task(at, "Look at it", 1, "months")["id"] for at in (m.fan, other)]
    m.create_package("Round", location_id=yard, every=1, unit="months", day=1, tasks=tasks)
    [wo] = [w["id"] for w in m.generate(30)["work_orders"]]
    for task in tasks:
        m.mark_line(wo, task, "done")
    closed = m.close_work_order(wo, on="2026-10-10", actions=[repair(position_id=m.fan)])
    [can] = closed["what_failed"]["can"]
    assert can["position_id"] is None and {p["name"] for p in can["places"]} == {"Fan", "Blower"}
    with pytest.raises(Invalid, match="more than one asset"):
        m.say_what_failed(wo, failure_mode_text="Belt slipping")
    with pytest.raises(Invalid, match="doesn't cover that asset"):
        m.say_what_failed(wo, failure_mode_text="Belt slipping", position_id=m.pump)
    said = m.say_what_failed(wo, failure_mode_text="Belt slipping", position_id=m.fan)
    assert said["what_failed"]["can"][0]["position_id"] == m.fan
    # The wrong asset: put right by a failure mode of the other's.
    m.say_what_failed(wo, failure_mode_id=m.add_failure_mode(other, "Noisy")["id"])
    assert _counts(m)[3] == [("Blower", "2026-10-10", "Repaired: Noisy")]
    _same_after_rebuild(m, **YEAR)


def test_what_cant_be_said_changes_nothing(m):
    closed = job(m, m.pump, "2026-05-04", repair(MODE), FOUND)
    first, second = [a["id"] for a in closed["actions"]]
    going = m.open_work_order(m.pump, "Open")["id"]
    gone = m.open_work_order(m.pump, "Gone")["id"]
    m.cancel_work_order(gone)
    checked = job(m, m.pump, "2026-05-05", {"kind": "inspect", "finding": "ok"})
    elsewhere = m.add_failure_mode(m.fan, "Belt slipping")["id"]
    before = m.s.snapshot(), len(m.s.log.since(0))
    for id, given, words in (
            (closed["id"], {"failure_mode_text": MODE}, "say which"),
            (closed["id"], {"action_id": first}, "Say what failed"),
            (closed["id"], {"action_id": first, "failure_mode_text": f"  {MODE.upper()} "}, "says that already"),
            (closed["id"], {"action_id": second, "failure_mode_text": ""}, "says that already"),
            (closed["id"], {"action_id": first, "failure_mode_id": elsewhere}, "is on Fan"),
            (closed["id"], {"action_id": first, "failure_mode_text": "Worn", "position_id": m.coupling}, "done at Pump"),
            (closed["id"], {"action_id": first, "failure_mode_text": "Worn", "reason": "failure"}, "Only a replacement"),
            (closed["id"], {"action_id": "nope", "failure_mode_text": "Worn"}, "isn't something done"),
            (checked["id"], {"failure_mode_text": "Worn"}, "Report the failure"),
            (going, {"failure_mode_text": "Worn"}, "still open"), (gone, {"failure_mode_text": "Worn"}, "was cancelled")):
        with pytest.raises(Invalid, match=words):
            m.say_what_failed(id, **given)
    with pytest.raises(NotFound):
        m.say_what_failed("nope", failure_mode_text="Worn")
    assert (m.s.snapshot(), len(m.s.log.since(0))) == before


def test_a_model_fitted_to_the_old_answer_is_said_to_be_out_of_date(m, today):  # noqa: F811
    """It isn't fitted again; nor is the decision that rests on it touched."""
    from backend.services import samples

    db = mongomock.MongoClient()["failure_said"]
    samples.seed_samples(db)
    for i, day in enumerate(("2026-02-10", "2026-04-01", "2026-05-01", "2026-07-20")):
        wear = job(m, m.pump, day, replaced("Worn", f"Unit {i + 2}"))
    worn = next(x["id"] for x in m.position(m.pump)["failure_modes"] if x["text"] == "Worn")
    link = pm.fit_position_model(m, db, m.pump, failure_mode_ids=[worn])
    whole = pm.fit_position_model(m, db, m.pump)
    m.decide_failure_mode(worn, consequence="operational", decision={
        "outcome": "fixed_interval", "task": "Swap it", "interval": 2, "interval_unit": "months",
        "evidence": {"type": "model", "id": link["model_id"]}})
    decided = m.s.node(m.org, worn)
    assert pm.stale(m, link) is None and "changes" not in m.work_order(wear["id"])["what_failed"]
    said = m.say_what_failed(wear["id"], failure_mode_text=MODE)
    [old] = said["what_failed"]["out_of_date"]
    assert (old["model_id"], old["position"]["name"], old["text"]) == (link["model_id"], "Pump", pm.stale(m, link))
    assert old["text"].startswith("Out of date: fitted on 4 failures") and "now 3 failures" in old["text"]
    assert old["decisions"] == [{"text": "Worn", "position": "Pump"}]
    assert m.s.node(m.org, worn) == decided and pm.stale(m, whole) is None  # every failure is still one
    # A planned replacement after all: one failure fewer for both.
    said = m.say_what_failed(wear["id"], reason="planned")
    assert {x["model_id"] for x in said["what_failed"]["out_of_date"]} == {link["model_id"], whole["model_id"]}
    # Put back, nothing is.
    said = m.say_what_failed(wear["id"], failure_mode_id=worn)
    assert said["what_failed"]["out_of_date"] == [] and len(said["what_failed"]["changes"]) == 3


def test_the_model_of_its_class_is_said_to_be_too(m):
    from backend.maintenance import loop
    from backend.services import samples

    db = mongomock.MongoClient()["failure_said_class"]
    samples.seed_samples(db)
    for i, day in enumerate(("2026-02-10", "2026-04-01", "2026-05-01")):
        last = job(m, m.pump, day, replaced("Worn", f"Unit {i + 2}"))
    loop.fit_class_model(m, db, "Duty pump")
    said = m.say_what_failed(last["id"], reason="planned")
    [old] = said["what_failed"]["out_of_date"]
    assert (old["name"], old["class"], old["decisions"]) == ("Duty pump (class)", "Duty pump", [])
    assert old["text"].startswith("Out of date: fitted on 3 failures") and old["text"].endswith("Refit it")


def test_no_date_of_the_plan_moves(m):
    m.create_task(m.pump, "Grease", 1, "months")
    closed = job(m, m.pump, "2026-05-04")
    swapped = job(m, m.pump, "2026-06-04", SWAPPED)
    kept_year.year(m)
    m.say_what_failed(closed["id"], failure_mode_text=MODE)
    m.say_what_failed(swapped["id"], failure_mode_text=MODE)
    m._memo.clear()
    kept, fresh = kept_year.year(m), kept_year._worked_out(m, kept_year.every_subject(m), 0, 0)
    assert kept.tasks == fresh.tasks


def test_the_export_and_a_webhook_say_so(m):
    closed = job(m, m.pump, "2026-05-04", replaced("Noisy"))
    m.say_what_failed(closed["id"], failure_mode_text=MODE)

    def rows(file):
        return list(export_all.table(file).rows(export_all.Reader(m)))
    [row] = rows("what_failed_changed")
    assert (row["number"], row["by"], row["text"], row["was_text"], row["reason"]) == (closed["number"], "Ana Ruiz", MODE, "Noisy", "failure")
    assert [r["failure_mode"] for r in rows("work_done")] == [MODE]
    [event] = [w for e in m.s.log.since(0) for w in webhook_events.of_logged({"at": "2026-10-10T00:00:00Z", "id": str(e["seq"]), **e})
               if w["type"] == "work_order.failure_said"]
    data = webhook_events.body(m, {"id": "u", "name": "Demo"}, event)["data"]
    assert data["work_order"]["number"] == closed["number"] and data["work_order"]["actions"][0]["failure_mode"] == MODE
    assert data["changed"] | {"action_id": None} == {
        "action_id": None, "failure_mode": MODE, "reason": "failure", "was": {"failure_mode": "Noisy", "reason": "failure"},
        "asset": {"kind": "position", "id": m.pump, "name": "Pump", "tag": "", "path": "Line › Pump"}, "on": "2026-10-10", "by": "Ana Ruiz"}


def test_a_workspace_that_never_says_so_is_as_it_was(m):
    closed = job(m, m.pump, "2026-05-04", repair(MODE))
    assert "changes" not in closed["what_failed"] and "out_of_date" not in closed["what_failed"]
    assert "failure_changes" not in m.s.node(m.org, closed["id"])
    assert "what_failed" not in m.open_work_order(m.pump, "Next")


# ---- over the API and as an action --------------------------------------------------------------

def _closed(ask, *actions):
    pump = ask("POST", "positions", {"name": "Feed pump"})["id"]
    wo = ask("POST", "work-orders", {"position_id": pump, "title": "Leaking", "type": "corrective"})["id"]
    return ask("POST", f"work-orders/{wo}/close", {"actions": list(actions)})


def test_who_may(on):  # noqa: F811 - the fixture
    owner, member, viewer = _asks(on, OWNER), _asks(on, MEMBER_PRO), _asks(on, MEMBER_FREE)
    # A rule for changes to the plan and for closing a job is about neither: it's a record of what happened.
    owner("POST", "approvals/rules", {"rule": {"what": ["plan_change"], "steps": [{"people": [OWNER, MEMBER_FREE], "need": "any"}]}})
    wo = _closed(owner, {"kind": "repair"})["id"]
    path = f"work-orders/{wo}/what-failed"
    assert viewer("POST", path, {"failure_mode_text": MODE}, ok=False).status_code == 402
    said = member("POST", path, {"failure_mode_text": MODE})
    assert said["actions"][0]["failure_mode"]["text"] == MODE and said["what_failed"]["changes"][0]["by"]
    assert viewer("GET", f"work-orders/{wo}")["what_failed"]["changes"] == said["what_failed"]["changes"]
    for body, status in (({}, 422), ({"failure_mode_text": MODE}, 422), ({"failure_mode_id": "nope"}, 422)):
        assert member("POST", path, body, ok=False).status_code == status, body
    assert member("POST", "work-orders/nope/what-failed", {"failure_mode_text": MODE}, ok=False).status_code == 404


def test_not_on_free_or_an_ended_plan_or_with_work_orders_off(on):  # noqa: F811 - the fixture
    from backend.tests.maintenance_people import seed

    pro, free, ended = _asks(on, PRO, None), _asks(on, FREE, None), _asks(on, ENDED, None)
    wo = _closed(pro, {"kind": "repair"})["id"]
    old = seed(Maintenance(on["store"], ENDED, ENDED))["work_order_id"]
    assert free("POST", f"work-orders/{wo}/what-failed", {"failure_mode_text": MODE}, ok=False).status_code == 402
    got = ended("POST", f"work-orders/{old}/what-failed", {"failure_mode_text": MODE}, ok=False)
    assert (got.status_code, got.json()["code"]) == (402, "maintenance_ended")
    pro("PATCH", "settings", {"work_orders": False})
    assert pro("POST", f"work-orders/{wo}/what-failed", {"failure_mode_text": MODE}, ok=False).status_code == 409


def test_as_an_action(env):  # noqa: F811 - the fixture
    async def go(client):
        async def call(action, **args):
            return await client.call_tool("maintenance", {"action": action, "args": args})
        pump = _ok(await call("positions.create", name="Feed pump"))["id"]
        wo = _ok(await call("work_orders.open", position_id=pump, title="Leaking"))["id"]
        _ok(await call("work_orders.close", work_order_id=wo, actions=[{"kind": "repair"}]))
        said = _ok(await call("work_orders.what_failed", work_order_id=wo, failure_mode_text=MODE))
        refused = (await call("work_orders.what_failed", work_order_id=wo)).content[0].text
        listed = {t.name: t for t in (await client.list_tools()).tools}["maintenance"]
        guide = (await client.call_tool("guide", {"action": "maintenance.work_orders.what_failed"})).content[0].text
        return said, refused, str(listed.input_schema), guide

    said, refused, listed, guide = _session(env["token"], go)
    assert said["actions"][0]["failure_mode"]["text"] == MODE and len(said["what_failed"]["changes"]) == 1
    assert "failure_mode_text" in refused and "what_failed" not in listed and "never" in guide
