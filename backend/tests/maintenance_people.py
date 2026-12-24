"""People, teams and a filled-in workspace for the tests of who may open Maintenance
(test_maintenance_access.py, test_maintenance_isolation.py): a deployment with sign-in, plans and
Maintenance on, one person of each kind, and a workspace holding one of nearly every record."""

from __future__ import annotations

import re

import mongomock
from fastapi.routing import APIRoute

from backend.maintenance import runtime as maintenance_runtime

M = "/api/maintenance"
#: Everything seeded in a workspace carries its mark, so an answer that shows any of it says whose it is.
MARK = "Zanzibar"
WORK = f"{MARK} job of work"  # the closed work orders

FREE, PRO, ENDED = "u-free", "u-pro", "u-ended"  # ENDED: had Pro, with work in the workspace
OWNER, LAPSED = "u-owner", "u-lapsed"  # own team t-live, whose Pro is current, and t-frozen, whose isn't
MEMBER_PRO, MEMBER_FREE, OPERATOR, LISTED = "u-mpro", "u-mfree", "u-op", "u-listed"

PLANS = {FREE: "free", PRO: "pro", ENDED: "free", OWNER: "pro", LAPSED: "free", MEMBER_PRO: "pro",
         MEMBER_FREE: "free", OPERATOR: "free", LISTED: "free"}


def user_of(uid: str) -> dict:
    return {"uid": uid, "email": f"{uid}@example.org", "name": uid, "email_verified": True}


def deployment(monkeypatch, for_pro: bool, billing: bool = True) -> dict:
    """The app with sign-in on, everyone above and the two teams. ``as_(uid, team)`` signs someone in
    and gives the headers of the workspace they are in."""
    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app
    from backend.maintenance.service import PROJECTORS
    from backend.maintenance.store import GraphStore

    for name, value in {"AUTH_DISABLED": False, "BILLING_ENABLED": billing, "MAINTENANCE_ENABLED": True,
                        "MAINTENANCE_FOR_PRO": for_pro, "WORK_MANAGEMENT": True,
                        "ADMIN_EMAILS": {user_of(OPERATOR)["email"]},
                        "MAINTENANCE_EMAILS": {user_of(LISTED)["email"]}}.items():
        monkeypatch.setattr(config, name, value)
    test_db = mongomock.MongoClient()["maintenance_people"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    store = GraphStore(":memory:", PROJECTORS)
    monkeypatch.setattr(maintenance_runtime, "_store", store)
    for uid, plan in PLANS.items():
        test_db.users.insert_one({"_id": uid, "email": user_of(uid)["email"], "name": uid, "email_verified": True,
                                  "plan": plan})
    for team, owner in (("t-live", OWNER), ("t-frozen", LAPSED)):
        test_db.teams.insert_one({"_id": team, "name": team, "owner_uid": owner, "members": [
            {"uid": uid, "email": user_of(uid)["email"], "role": "owner" if uid == owner else "member"}
            for uid in (owner, MEMBER_PRO, MEMBER_FREE)]})

    def as_(uid: str | None, team: str | None = None) -> dict:
        app.dependency_overrides.pop(get_current_user, None)
        if uid is not None:
            app.dependency_overrides[get_current_user] = lambda: user_of(uid)
        return {"X-Workspace-Id": team} if team else {}

    return {"app": app, "db": test_db, "store": store, "as_": as_}


def routes(app) -> list[APIRoute]:
    """Every maintenance route the app serves, the signed-in app's, the API's and the public pages'."""
    def walk(found):
        for r in found:
            if isinstance(r, APIRoute):
                yield r
            else:
                yield from walk(getattr(getattr(r, "original_router", r), "routes", []))
    return [r for r in walk(app.routes) if "/maintenance" in r.path or r.path.startswith("/photos/up/")]


def params(path: str) -> list[str]:
    return re.findall(r"\{(\w+)[^}]*\}", path)


def filled(path: str, ids: dict) -> str:
    """A route's address with the ids of what was seeded in it. A visit's target is the package's."""
    if path.startswith(f"{M}/visits/"):
        ids = ids | {"target_id": ids.get("package_id")}
    for name in params(path):
        path = path.replace("{" + name + "}", str(ids.get(name, "nope")))
    return path


def ask(client, method: str, path: str, ids: dict, headers: dict, **kw):
    """One route asked with the ids of what was seeded in its path, and an empty body for a change."""
    path = filled(path, ids)
    return client.request(method, path, headers=headers, **({} if method in ("GET", "HEAD") else {"json": {}}), **kw)


def seed(m) -> dict:
    """One of nearly every record, each named with MARK: what the paths and the tools take, by name."""
    from backend.maintenance.captures import Captures  # noqa: F401 - field reports are seeded over the API

    site = m.create_location(f"{MARK} site")["id"]
    plant = m.create_position(f"{MARK} plant", location_id=site)["id"]
    pump = m.create_position(f"{MARK} pump", tag=f"{MARK}-1", parent_id=plant, position_class=f"{MARK} pumps")["id"]
    motor = m.create_position(f"{MARK} motor", parent_id=plant)["id"]
    fitted = m.fit(pump, None, {"name": f"{MARK} pump set", "serial": f"{MARK}-SN"}, "2026-01-10")
    item = fitted["fitted"]["item"]["id"]
    maker = m.create_manufacturer(f"{MARK} works")["id"]
    klass = m.create_item_class(f"{MARK} class")["id"]
    part = m.create_part(f"{MARK}-P1", f"{MARK} seal", f"{MARK} works", "each", 12.5)["id"]
    child = m.create_part(f"{MARK}-P2", f"{MARK} spring")["id"]
    m.add_component(part, child, 2)
    m.adjust_stock(part, site, 5, f"{MARK} delivery")
    m.add_position_part(pump, part, "replacement", 1, True, 1)
    listing = m.s.nodes(m.org, "PartListing")[0]["id"]
    function = m.add_function(pump, f"{MARK} pumps water")["id"]
    standard = m.add_standard(function, f"{MARK} 10 L/s")["id"]
    failure = m.add_functional_failure(function, f"{MARK} no flow")["id"]
    mode = m.add_failure_mode(pump, f"{MARK} seal worn")["id"]
    m.add_mode_task(mode, f"{MARK} seal check", 3, "months")
    task = m.s.nodes(m.org, "Task")[0]["id"]
    order = m.open_work_order(pump, f"{MARK} fix the seal", notes=f"{MARK} notes")["id"]
    package = m.create_package(f"{MARK} service", position_id=pump, every=3, unit="months")["id"]
    point = m.add_point(pump, f"{MARK} vibration", "condition", "mm/s", alarm_above=7.0)["id"]
    m.record_reading(point, 3.2, "2026-02-01", f"{MARK} reading")
    reading = m.s.nodes(m.org, "Reading")[0]["id"]
    report = m.file_failure_report(pump, f"{MARK} pump failed", f"{MARK} description")["id"]
    action = m.add_corrective_action(report, f"{MARK} new seal")["actions"][0]["id"]
    group = m.create_group(f"{MARK} pair", [pump, motor])["id"]
    m.connect(motor, pump, "flow", f"{MARK} power", f"{MARK} cable")
    interface = m.s.nodes(m.org, "Interface")[0]["id"]
    condition = m.create_condition(f"{MARK} dust")["id"]
    m.apply_condition(pump, condition)
    document = m.add_document("https://example.org/zanzibar.pdf", f"{MARK} manual", "manual", pump)["id"]
    product = m.create_product(f"{MARK} skid")["id"]
    channel = m.add_signal_channel(pump, None, f"{MARK} accelerometer", "g")["id"]
    # What the work of Dec 2026 added: a finding with no repair job yet, a restart by a job, a counter with a
    # new meter, a mapping for sheets.
    inspect = m.create_task(pump, f"{MARK} inspection", 6, "months", last_done="2025-07-01")["id"]
    m.set_restart_links(inspect, [{"kind": "task", "id": task}])
    seen = m.open_work_order(pump, WORK, task_id=inspect, type="preventive")["id"]
    m.close_work_order(seen, [{"kind": "inspect", "finding": "ok", "notes": f"{MARK} looked"}])
    found = m.open_work_order(pump, WORK)["id"]
    m.close_work_order(found, [{"kind": "inspect", "finding": "degraded", "notes": f"{MARK} weeping"}])
    hours = m.add_point(motor, f"{MARK} hours", "counter", "hours")["id"]
    m.record_reading(hours, 900, "2026-01-01")
    m.replace_meter(hours, 0, 950, "2026-01-15")
    plan = m.create_plan(plant, name=f"{MARK} plan", owner=f"{MARK} planner")["id"]
    m.mark_plan_version(plan, f"{MARK} as it was")
    draft = m.open_draft(f"{MARK} changes", [{"do": "tasks.update", "args": {"task_id": inspect, "interval": 3,
                                                                              "unit": "months"}}], plan, f"{MARK} why")["id"]
    # Who does the work, how long things stood, the stores' own records, and the hours a trade has.
    m.assign_work_orders([order], [{"name": f"{MARK} fitter"}])
    m.prioritise_work_orders([order], "high")
    m.set_usual(package, [{"name": f"{MARK} rigger"}], "low")
    stop = m.add_stop(pump, hours=3, note=f"{MARK} stood")["id"]
    m.set_place_store(site, site)
    m.plan_job_part(order, part, 2)
    bought = m.place_part_order(part, site, 4, f"{MARK} supplies", note=f"{MARK} rush")["id"]
    m.receive_part_order(bought, 1)
    m.set_trade_hours({f"{MARK} fitters": 38})
    m.add_cost(found, f"{MARK} crane", 15)
    line = m.s.nodes(m.org, "Cost")[0]["id"]
    profile = m.save_import_profile(f"{MARK} mapping", "work_orders", {"title": f"{MARK} text"})["id"]
    return {"location_id": site, "position_id": pump, "item_id": item, "manufacturer_id": maker, "class_id": klass,
            "item_class_id": klass, "part_id": part, "child_id": child, "listing_id": listing,
            "function_id": function, "standard_id": standard, "ff_id": failure, "functional_failure_id": failure,
            "mode_id": mode, "failure_mode_id": mode, "task_id": task, "light_task_id": task, "deep_task_id": task,
            "work_order_id": order, "package_id": package, "point_id": point, "reading_id": reading,
            "report_id": report, "action_id": action, "group_id": group, "interface_id": interface,
            "condition_id": condition, "document_id": document, "product_id": product, "channel_id": channel,
            "stop_id": stop, "order_id": bought, "entry_id": line, "index": 0,
            "profile_id": profile, "plan_id": plan, "draft_id": draft, "subject_id": pump, "fitment_id": m.current_fitment(pump)["id"], "node_id": pump, "target_id": pump, "root_id": plant,
            "within": plant, "of": plant, "cause_id": mode, "kind": "position", "id": pump, "about_id": pump,
            "other_part_id": child, "parent_id": plant, "position_ids": pump}
