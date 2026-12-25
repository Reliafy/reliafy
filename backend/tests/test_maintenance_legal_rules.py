"""Work required by law (Dec 2026), as others meet it: a rule on closing covers what a close says of it, somebody who can
only look can't add to it, and the same over the API and as an agent's actions."""

import pytest

from backend.maintenance.approvals.gate import Held
from backend.tests.approvals_support import ORG, Crew, sent
from backend.tests.maintenance_people import MEMBER_FREE, MEMBER_PRO, OWNER
from backend.tests.test_maintenance_documents import pdf
from backend.tests.test_maintenance_mcp import _do, _ok, _session, env  # noqa: F401 - a fixture
from backend.tests.test_maintenance_people_api import _asks, on  # noqa: F401 - a fixture

ANY = [(["eli", "fay"], "any")]
LOOKED = {"kind": "inspect", "finding": "ok"}
LAW = {"source": "statutory", "reference": "Crane code"}


@pytest.fixture()
def crew(monkeypatch):
    return Crew(monkeypatch, ("Alex", "Bea", "Dana", "Eli", "Fay"))


@pytest.fixture()
def job(crew):
    m = crew.system()
    hoist = m.create_position("Hoist")["id"]
    task = m.create_task(hoist, "Load test", 1, "years", last_done="2026-01-02", **LAW)["id"]
    return m.open_work_order(None, None, "inspection", task)["id"]


def test_a_rule_on_closing_covers_the_answers(crew, job):
    crew.rule("close_job", ANY)
    alex = crew.on("alex")
    before = crew.store.event_count(ORG)
    with pytest.raises(Held) as held:
        alex.close_work_order(job, [LOOKED], legal=[{"who": "Mo", "result": "failed", "number": "7"}])
    assert "Load test: failed, by Mo, certificate 7" in held.value.answer["says"]
    assert crew.store.event_count(ORG) == before
    request = sent(lambda: alex.close_work_order(job, [LOOKED], legal=[{"who": "Mo", "result": "failed", "number": "7"}]))
    assert crew.on("eli").answer_approval(request["id"], "approve")["done"] is True
    out = crew.on("alex").work_order(job)
    assert out["status"] == "closed" and out["legal"][0]["result"] == "failed" and out["legal"][0]["who"] == "Mo"
    crew.same_after_rebuild()


def test_what_is_added_later_or_put_right_waits_too(crew, job):
    crew.system().close_work_order(job, [LOOKED])
    crew.rule("close_job", ANY)
    alex = crew.on("alex")
    with pytest.raises(Held) as held:
        alex.add_legal_result(job, [{"result": "passed"}])
    assert held.value.answer["says"] == ["Add to the close of job #1 “Load test”", "Load test: passed"]
    request = sent(lambda: alex.add_legal_result(job, [{"result": "passed"}]))
    assert alex.work_order(job)["legal"][0]["result"] is None
    assert crew.on("eli").answer_approval(request["id"], "approve")["done"] is True
    assert crew.on("alex").work_order(job)["legal"][0]["result"] == "passed"
    with pytest.raises(Held):
        alex.correct_close(job, "It failed", legal=[{"result": "failed"}])
    request = sent(lambda: alex.correct_close(job, "It failed", legal=[{"result": "failed"}]))
    assert crew.on("eli").answer_approval(request["id"], "approve")["done"] is True
    assert crew.on("alex").work_order(job)["legal"][0]["result"] == "failed"
    crew.same_after_rebuild()


def test_a_way_in_that_forgot_to_ask_is_stopped(crew, job):
    from backend.maintenance.approvals.gate import NotLookedAt

    crew.system().close_work_order(job, [LOOKED])
    crew.rule("close_job", ANY)
    alex = crew.on("alex")
    with pytest.raises(NotLookedAt):
        alex._say_legal(alex._get(job, "WorkOrder"), {"x": {"result": "passed"}}, "2027-01-03")


# ---- over the API, and as actions --------------------------------------------------------------------

def test_over_the_api_and_somebody_who_can_only_look_cant(on):  # noqa: F811 - the fixture
    owner, member, viewer = _asks(on, OWNER), _asks(on, MEMBER_PRO), _asks(on, MEMBER_FREE)
    hoist = owner("POST", "positions", {"name": "Hoist"})["id"]
    task = owner("POST", f"positions/{hoist}/tasks", {"name": "Load test", "interval": 1, "unit": "years", **LAW})["id"]
    job = owner("POST", "work-orders", {"task_id": task, "title": "Load test"})["id"]
    answer = {"task_id": task, "who": "Mo", "result": "passed"}
    assert viewer("POST", f"work-orders/{job}/legal", {"legal": [answer]}, ok=False).status_code in (402, 403)
    early = member("POST", f"work-orders/{job}/legal", {"legal": [answer]}, ok=False)
    assert early.status_code == 422 and "still open" in early.json()["detail"]
    out = member("POST", f"work-orders/{job}/close", {"actions": [LOOKED], "legal": [answer]})
    assert out["legal"][0]["missing"] == ["proof"]

    # A PDF on a closed job: put there by whoever can change it, opened by the team and by nobody else.
    url = f"/api/maintenance/documents/upload?target_id={job}&kind=certificate&filename=Certificate.pdf"
    client, as_ = on["client"], on["as_"]
    assert client.post(url, content=pdf(), headers=as_(MEMBER_FREE, "t-live")).status_code in (402, 403)
    kept = client.post(url, content=pdf(), headers=as_(MEMBER_PRO, "t-live"))
    assert kept.status_code == 200, kept.text
    file = f"/api/maintenance/documents/{kept.json()['id']}/file"
    assert client.get(file, headers=as_(MEMBER_FREE, "t-live")).content == pdf()
    assert client.get(file, headers=as_(OWNER, None)).status_code == 404  # the owner's own workspace, not the team's
    assert client.delete(f"/api/maintenance/documents/{kept.json()['id']}", headers=as_(MEMBER_FREE, "t-live")).status_code in (402, 403)

    late = member("POST", f"work-orders/{job}/legal", {"legal": [{"task_id": task, "number": "C-1", "expires": "2099-01-01"}]})
    assert late["legal"][0]["missing"] == [] and late["legal"][0]["expires"] == "2099-01-01"
    read = viewer("GET", "legal-work")
    assert read["total"] == 1 and read["rows"][0]["last"]["files"][0]["title"] == "Certificate"
    assert viewer("GET", "legal-work?show=failed")["total"] == 0
    assert viewer("GET", "legal-work?show=nope", ok=False).status_code == 422
    assert viewer("GET", "legal-work?location_id=nope", ok=False).status_code == 404
    got = client.get("/api/maintenance/legal-work/export?format=csv", headers=as_(MEMBER_FREE, "t-live"))
    assert got.status_code == 200 and "Load test" in got.text and "Mo" in got.text
    assert "Required by law" in got.headers["content-disposition"]
    assert client.get("/api/maintenance/legal-work/export?format=pdf", headers=as_(OWNER, "t-live")).status_code == 422
    # Marked where people look: the list of orders, and the Orders page's own file.
    assert [w["by_law"] for w in viewer("GET", "work-orders?status=done")["work_orders"]] == [True]
    owner("POST", "work-orders", {"position_id": hoist, "title": "Paint it"})
    again = owner("POST", "work-orders", {"task_id": task, "title": "Load test"})["number"]
    law = client.get("/api/maintenance/work-orders/export?format=csv&kind=law", headers=as_(OWNER, "t-live"))
    assert law.status_code == 200 and "Paint it" not in law.text and f",{again}," in law.text
    right = member("POST", f"work-orders/{job}/correct-close", {"reason": "It failed", "legal": [{**answer, "result": "failed"}]})
    assert "the result was failed, not passed" in right["corrected"]["words"]


def test_as_an_agents_actions(env):  # noqa: F811 - the fixture
    async def go(client):
        async def do(action, **args):
            return _ok(await _do(client, "maintenance", action, **args))

        hoist = (await do("positions.create", name="Hoist"))["id"]
        task = (await do("tasks.create", position_id=hoist, name="Load test", interval=1, unit="years", **LAW))["id"]
        job = (await do("work_orders.open", task_id=task, title="Load test"))["id"]
        await do("work_orders.close", work_order_id=job, actions=[LOOKED], legal=[{"task_id": task, "who": "Mo"}])
        out = await do("work_orders.legal_result", work_order_id=job, legal=[{"task_id": task, "result": "failed"}])
        await do("attachments.add_document", target_id=job, url="https://example.com/cert", title="Report")
        read = await do("job_data.legal_work", show="failed")
        right = await do("work_orders.correct_close", work_order_id=job, reason="It passed",
                         legal=[{"task_id": task, "who": "Mo", "result": "passed"}])
        missing = await _do(client, "maintenance", "work_orders.legal_result", work_order_id=job)
        guide = await _do(client, "maintenance", "guide", topic="run")
        return out, read, right, missing, guide.content[0].text

    out, read, right, missing, guide = _session(env["token"], go)
    assert out["legal"][0]["missing"] == ["proof"]
    assert read["total"] == 1 and read["rows"][0]["last"]["files"][0]["title"] == "Report"
    assert right["legal"][0]["result"] == "passed" and right["legal"][0]["missing"] == []
    assert missing.is_error and "legal" in missing.content[0].text
    for name in ("work_orders.legal_result", "job_data.legal_work"):
        assert name in guide, name
