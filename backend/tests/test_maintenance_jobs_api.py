"""Jobs on paper, copied and linked, and the Orders page's saved views, over the API and as actions (Dec 2026):
who may, what's refused, and what the full export and a webhook say of them."""

from backend.maintenance import export_all, webhook_events
from backend.maintenance.service import Maintenance
from backend.tests.maintenance_people import ENDED, FREE, MEMBER_FREE, MEMBER_PRO, OWNER, PRO
from backend.tests.test_maintenance_assigned import (  # noqa: F401 - fixtures
    ANA, BEN, CAM, ORG, _pump, _same_after_rebuild, as_, db, m, today,
)
from backend.tests.test_maintenance_mcp import _ok, _session, env  # noqa: F401
from backend.tests.test_maintenance_people_api import TEAM, _asks, on  # noqa: F401


def _two(ask):
    pump = ask("POST", "positions", {"name": "Feed pump"})["id"]
    return [ask("POST", "work-orders", {"position_id": pump, "title": t, "due": "2030-01-02"})["id"] for t in ("Isolate", "Replace")]


def test_a_team_prints_copies_links_and_saves_a_view(on):  # noqa: F811 - the fixture
    owner, member, viewer = _asks(on, OWNER), _asks(on, MEMBER_PRO), _asks(on, MEMBER_FREE)
    first, second = _two(owner)
    assert member("POST", f"work-orders/{second}/links", {"other_id": first, "how": "waits_for"})["waits_for"][0]["id"] == first
    copy = member("POST", f"work-orders/{second}/copy", {"title": "Replace the other", "due": "2030-02-01"})
    assert (copy["title"], copy["due"], copy["related"][0]["how"]) == ("Replace the other", "2030-02-01", "copy_of")
    assert member("POST", f"work-orders/{second}/copy")["due"] is None  # no body: as it is, with no date

    # Whoever may only look prints, and sees everyone's views; they change nothing.
    sheets = viewer("GET", f"work-orders/sheets?ids={second},{first}")
    assert [s["title"] for s in sheets["sheets"]] == ["Isolate", "Replace"]
    assert sheets["sheets"][1]["waits_for"][0]["title"] == "Isolate"
    assert [s["title"] for s in viewer("GET", "work-orders/sheets?start=2030-02-01&end=2030-02-07")["sheets"]] == ["Replace the other"]
    view = owner("POST", "work-orders/views", {"name": "Urgent", "tab": "open", "filters": {"priority": "urgent"}, "everyone": True})
    owner("POST", "work-orders/views", {"name": "Mine", "tab": "open", "filters": {"person": "me"}})
    assert [v["name"] for v in viewer("GET", "work-orders/views")["views"]] == ["Urgent"]
    assert member("PATCH", f"work-orders/views/{view['id']}", {"name": "The urgent ones"})["views"][0]["everyone"] is True
    for method, path, body in (("POST", f"work-orders/{second}/copy", {}), ("POST", f"work-orders/{second}/links", {"other_id": first, "how": "same_cause"}),
                               ("DELETE", f"work-orders/{second}/links/{first}?how=waits_for", None),
                               ("POST", "work-orders/views", {"name": "Hers"}), ("PATCH", f"work-orders/views/{view['id']}", {"name": "No"}),
                               ("DELETE", f"work-orders/views/{view['id']}", None)):
        refused = viewer(method, path, body, ok=False)
        assert refused.status_code == 402, (method, path, refused.text)
    assert member("DELETE", f"work-orders/{second}/links/{first}?how=waits_for")["related"] == []
    assert member("DELETE", f"work-orders/views/{view['id']}")["views"] == []

    for method, path, body, status in (
            ("GET", "work-orders/sheets", None, 422), ("GET", "work-orders/sheets?ids=nope", None, 404),
            ("GET", "work-orders/sheets?start=soon", None, 422), ("POST", "work-orders/nope/copy", {}, 404),
            ("POST", f"work-orders/{second}/links", {"other_id": "nope", "how": "same_cause"}, 404),
            ("POST", f"work-orders/{second}/links", {"other_id": first}, 422),
            ("DELETE", f"work-orders/{second}/links/{first}?how=same_cause", None, 422),
            ("DELETE", "work-orders/views/nope", None, 404), ("POST", "work-orders/views", {}, 422)):
        got = owner(method, path, body, ok=False)
        assert got.status_code == status, (method, path, got.text)


def test_a_free_account_has_no_jobs_and_an_ended_plan_still_prints(on):  # noqa: F811 - the fixture
    from backend.tests.maintenance_people import seed

    pro, free, ended = _asks(on, PRO, None), _asks(on, FREE, None), _asks(on, ENDED, None)
    first, second = _two(pro)
    job = seed(Maintenance(on["store"], ENDED, ENDED))["work_order_id"]
    changes = (("POST", "work-orders/{}/copy", {}), ("POST", "work-orders/{}/links", {"other_id": second, "how": "same_cause"}),
               ("POST", "work-orders/views", {"name": "Mine"}), ("DELETE", "work-orders/views/x", None))
    for path in ("work-orders/sheets?ids=x", "work-orders/views"):
        assert free("GET", path, ok=False).status_code == 402, path
    for method, path, body in changes:
        assert free(method, path.format(first), body, ok=False).status_code == 402, path
        got = ended(method, path.format(job), body, ok=False)
        assert (got.status_code, got.json()["code"]) == (402, "maintenance_ended"), path
    assert ended("GET", f"work-orders/sheets?ids={job}")["sheets"][0]["id"] == job
    assert ended("GET", "work-orders/views") == {"views": []}
    # Nor does one workspace's job open in another.
    assert ended("GET", f"work-orders/sheets?ids={first}", ok=False).status_code == 404
    assert ended("GET", f"work-orders/sheets?ids={job},{first}", ok=False).status_code == 404


def test_off_with_work_orders(on):  # noqa: F811 - the fixture
    pro = _asks(on, PRO, None)
    first, _ = _two(pro)
    pro("PATCH", "settings", {"work_orders": False})
    for method, path, body in (("GET", f"work-orders/sheets?ids={first}", None), ("GET", "work-orders/views", None),
                               ("POST", f"work-orders/{first}/copy", {}), ("POST", "work-orders/views", {"name": "Mine"})):
        assert pro(method, path, body, ok=False).status_code == 409, path


def test_the_rules_for_approval_let_them_through(on):  # noqa: F811 - the fixture
    owner, member = _asks(on, OWNER), _asks(on, MEMBER_PRO)
    first, second = _two(owner)
    owner("POST", "approvals/rules", {"rule": {"what": ["plan_change", "close_job"], "steps": [{"people": [OWNER, MEMBER_FREE], "need": "any"}]}})
    member("POST", f"work-orders/{first}/copy", {})
    member("POST", f"work-orders/{first}/links", {"other_id": second, "how": "same_cause"})
    member("POST", "work-orders/views", {"name": "Mine"})


def test_as_actions(env):  # noqa: F811 - the fixture
    async def go(client):
        async def call(action, **args):
            return await client.call_tool("maintenance", {"action": action, "args": args})

        pump = _ok(await call("positions.create", name="Feed pump"))["id"]
        first, second = [_ok(await call("work_orders.open", position_id=pump, title=t))["id"] for t in ("Isolate", "Replace")]
        linked = _ok(await call("work_orders.link", work_order_id=second, other_id=first, how="waits_for"))
        batch = _ok(await call("apply", dry_run=False, operations=[
            {"do": "work_orders.copy", "ref": "new", "args": {"work_order_id": second, "due": "2030-01-02"}},
            {"do": "work_orders.link", "args": {"work_order_id": "@new", "other_id": first, "how": "same_cause"}}]))
        sheets = _ok(await call("job_data.sheets", start="2030-01-01", end="2030-01-05"))
        view = _ok(await call("order_views.save", name="Urgent", filters={"priority": "urgent"}, everyone=True))
        views = _ok(await call("job_data.views"))
        left = _ok(await call("order_views.remove", view_id=view["id"]))
        off = _ok(await call("work_orders.unlink", work_order_id=first, other_id=second, how="waited_for_by"))
        refused = [(await call(a, **args)).content[0].text for a, args in (
            ("work_orders.link", {"work_order_id": first}), ("work_orders.copy", {}),
            ("work_orders.link", {"work_order_id": first, "other_id": second, "how": "because"}), ("job_data.sheets", {}))]
        in_batch = (await call("apply", operations=[{"do": "job_data.sheets", "args": {"start": "2030-01-01"}}])).content[0].text
        listed = {t.name: t for t in (await client.list_tools()).tools}["maintenance"]
        guide = (await client.call_tool("guide", {"action": "maintenance.work_orders.link"})).content[0].text
        return linked, batch, sheets, views, left, off, refused, in_batch, str(listed.input_schema), guide

    linked, batch, sheets, views, left, off, refused, in_batch, listed, guide = _session(env["token"], go)
    assert [r["how"] for r in linked["related"]] == ["waits_for"] and linked["waits_for"][0]["title"] == "Isolate"
    assert batch["counts"] if "counts" in batch else batch
    assert [s["title"] for s in sheets["sheets"]] == ["Replace"]
    assert [r["how"] for r in sheets["sheets"][0]["related"]] == ["same_cause", "copy_of"]
    assert views["views"][0]["filters"] == {"priority": "urgent"} and left["views"] == []
    assert [r["how"] for r in off["related"]] == ["same_cause"]
    assert "other_id" in refused[0] and "work_order_id" in refused[1] and "how" in refused[2] and "which jobs" in refused[3].lower()
    assert "job_data.sheets" in in_batch
    assert "work_orders.link" not in listed and "job_data" not in listed and "same_cause" in guide


def test_the_export_and_the_webhook_say_so(m):  # noqa: F811 - the fixture
    pump = _pump(m)
    first, second = (m.open_work_order(pump, t)["id"] for t in ("Isolate", "Replace"))
    third = m.copy_work_order(second)
    m.link_jobs(second, first, "waits_for")
    m.link_jobs(second, third["id"], "same_cause")
    m.link_jobs(first, third["id"], "repair_from")
    m.save_order_view("Urgent", "open", {"priority": "urgent"}, everyone=True)
    m.save_order_view("Mine", "open", {"person": "me"})
    m.save_order_view("Gone", everyone=True)
    m.remove_order_view(next(v["id"] for v in m.order_views()["views"] if v["name"] == "Gone"))

    def rows(file):
        table = export_all.table(file)
        return list(table.rows(export_all.Reader(m)))
    n = {x: m.work_order(x)["number"] for x in (first, second, third["id"])}
    assert sorted((r["number"], r["how"], r["other_number"]) for r in rows("work_order_links")) == sorted([
        (n[second], "waits for", n[first]), (n[first], "repair from", n[third["id"]]),
        min((n[second], "same cause", n[third["id"]]), (n[third["id"]], "same cause", n[second]),
            key=lambda r: {n[second]: second, n[third["id"]]: third["id"]}[r[0]])])
    assert [r["name"] for r in rows("saved_views")] == ["Urgent"]
    assert [r["copied_from_number"] for r in rows("work_orders")] == [None, None, n[second]]

    # A copy is a job opened, as any other is; a link and a view send nothing.
    sent = [w["type"] for e in m.s.log.since(0) for w in webhook_events.of_logged({"at": "2026-11-11T00:00:00Z", "id": e["seq"], **e})]
    assert sent == ["work_order.opened"] * 3
