"""Reliafy Maintenance: a task's own limit against its package's visits, over the app's routes and MCP: the
overview lists it, accepting it needs a reason, taking that back lists it again, and a member who may only
view can't. All synthetic data."""

from backend.tests.test_maintenance_mcp import _do, _ok, _session, env  # noqa: F401
from backend.tests.test_maintenance_rcm_api import api  # noqa: F401
from backend.tests.test_maintenance_write_access import UID
from backend.tests.test_maintenance_write_access import api as members_api  # noqa: F401

M = "/api/maintenance"


def _yearly(client):
    """A task due every 6 months in a package that visits once a year."""
    site = client.post(f"{M}/positions", json={"name": "Drive"}).json()
    seal = client.post(f"{M}/positions/{site['id']}/tasks",
                       json={"name": "Check the seal", "interval": 6, "unit": "months"}).json()
    pkg = client.post(f"{M}/packages", json={"name": "Annual", "position_id": site["id"], "unit": "years",
                                             "tasks": [seal["id"]]}).json()
    return seal["id"], pkg


def test_app_routes(api):  # noqa: F811
    seal, pkg = _yearly(api)
    assert pkg["tasks"][0]["own_limit"]["late"] is True  # creating it says so
    listed = api.get(f"{M}/overview").json()["package_limits"]
    assert [(x["task"]["name"], x["package"]["name"]) for x in listed] == [("Check the seal", "Annual")]
    path = f"{M}/packages/{pkg['id']}/tasks/{seal}/accept-limit"
    bare = api.post(path, json={})
    assert bare.status_code == 422 and "reason" in bare.json()["detail"]
    done = api.post(path, json={"reason": "Runs a few hours a year"})
    assert done.status_code == 200, done.text
    own = done.json()["tasks"][0]["own_limit"]
    assert own["accepted"]["reason"] == "Runs a few hours a year"
    assert api.get(f"{M}/overview").json()["package_limits"] == []
    back = api.post(path, json={"accept": False})
    assert back.json()["tasks"][0]["own_limit"]["accepted"] is None
    assert len(api.get(f"{M}/overview").json()["package_limits"]) == 1
    again = api.post(path, json={"accept": False})
    assert again.status_code == 422 and "Nothing has been accepted" in again.json()["detail"]
    lsa = api.get(f"{M}/tasks/{seal}/lsa").json()["task"]  # the task's own panel
    assert lsa["own_limit"]["late"] is True and lsa["package"]["id"] == pkg["id"]


def test_a_view_only_member_reads_it_and_cannot_accept(members_api):  # noqa: F811
    from backend.services.access import AccessCtx, get_access

    client, app, user = members_api["client"], members_api["app"], members_api["user"]

    def ctx(view_only):
        return lambda: AccessCtx(user=user, uid=UID, workspace="t1", write_owner="team:t1",
                                 read_owners=[UID, "team:t1"], list_owners=["team:t1"], member_view_only=view_only)
    app.dependency_overrides[get_access] = ctx(False)
    seal, pkg = _yearly(client)
    app.dependency_overrides[get_access] = ctx(True)
    path = f"{M}/packages/{pkg['id']}/tasks/{seal}/accept-limit"
    refused = client.post(path, json={"reason": "Fine"})
    assert refused.status_code == 402 and refused.json()["code"] == "member_pro_required"
    read = client.get(f"{M}/packages/{pkg['id']}").json()["tasks"][0]["own_limit"]
    assert read["late"] is True and read["accepted"] is None


def test_over_mcp(env):  # noqa: F811
    async def flow(client):
        site = _ok(await _do(client, "maintenance", "positions.create", name="Drive"))
        seal = _ok(await _do(client, "maintenance", "tasks.create", position_id=site["id"], name="Check the seal",
                             interval=6, unit="months"))
        look = _ok(await _do(client, "maintenance", "tasks.create", position_id=site["id"], name="Look",
                             interval=2, unit="years"))
        pkg = _ok(await _do(client, "maintenance", "packages.create", name="Annual", position_id=site["id"],
                            unit="years", tasks=[seal["id"], look["id"]]))
        overview = _ok(await _do(client, "maintenance", "overview"))
        accepted = _ok(await _do(client, "maintenance", "packages.accept_limit", package_id=pkg["id"],
                                 task_id=seal["id"], reason="Runs a few hours a year"))
        back = _ok(await _do(client, "maintenance", "packages.accept_limit", package_id=pkg["id"],
                             task_id=seal["id"], accept=False))
        often = next(t for t in pkg["tasks"] if t["name"] == "Look")["visited_often"]
        second = _ok(await _do(client, "maintenance", "packages.update", package_id=pkg["id"],
                               tasks=[often["setting"]]))
        return pkg, overview, accepted, back, often, second, await client.list_tools()

    pkg, overview, accepted, back, often, second, listed = _session(env["token"], flow)
    rows = {t["name"]: t for t in pkg["tasks"]}
    assert rows["Check the seal"]["own_limit"]["late"] is True
    assert [x["task"]["name"] for x in overview["package_limits"]] == ["Check the seal"]

    def own(out):
        return next(t for t in out["tasks"] if t["name"] == "Check the seal")["own_limit"]

    assert own(accepted)["accepted"]["reason"] == "Runs a few hours a year" and own(back)["accepted"] is None
    assert often["offer"] == "every 2nd visit"
    look = next(t for t in second["tasks"] if t["name"] == "Look")
    assert (look["visit_rule"], look["every_nth"], look["visited_often"]) == ("nth", 2, None)
    enum = next(t for t in listed.tools if t.name == "maintenance").input_schema["properties"]["action"]["enum"]
    assert "packages.accept_limit" not in enum  # answered, not listed: guide-only
