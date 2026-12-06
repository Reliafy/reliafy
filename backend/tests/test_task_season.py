"""Seasons and excluded dates on a task's How often (backend/maintenance/task_season.py, gap 2.7): saved
as an event, next due and the forecast skip the dates out of them, and the refusals."""

from backend.tests.test_maintenance_rcm_api import api  # noqa: F401 - fixture

M = "/api/maintenance"


def _task(api, interval=1, unit="months", **more):
    pos = api.post(f"{M}/positions", json={"name": "Chlorinator"}).json()
    r = api.post(f"{M}/positions/{pos['id']}/tasks", json={"name": "Check the dosing", "interval": interval,
                                                           "unit": unit, **more})
    assert r.status_code == 200, r.text
    return r.json(), pos


def test_a_monthly_task_only_october_to_march(api):
    task, _ = _task(api, last_done="2026-03-15")
    r = api.patch(f"{M}/tasks/{task['id']}", json={"season": {"months": [10, 11, 12, 1, 2, 3]}})
    assert r.status_code == 200, r.text
    view = r.json()
    # Monthly from 15 March: 15 April to 15 September are out of season, so the next is 15 October.
    assert view["next_due"] == "2026-10-15"
    assert view["season"] == {"months": [1, 2, 3, 10, 11, 12]} and "October to March only" in view["season_text"]
    # The same dates in the preview the panel shows, from RePyability.
    pre = api.post(f"{M}/schedule/dates", json={"rule": {"kind": "every", "every": 1, "unit": "months"},
                                                "start": "2026-03-15", "after": True, "count": 4,
                                                "season": {"months": [10, 11, 12, 1, 2, 3]}}).json()
    assert pre["dates"] == ["2026-10-15", "2026-11-15", "2026-12-15", "2027-01-15"]


def test_excluded_dates_skip_a_weekly_pattern_and_replay(api):
    from backend.maintenance.service import Maintenance  # noqa: F401

    task, pos = _task(api, interval=1, unit="weeks", rule={"kind": "weekly", "weekdays": ["Friday"],
                                                         "anchor": "2025-12-05"}, last_done="2025-12-19")
    r = api.patch(f"{M}/tasks/{task['id']}", json={"excluding": [["2025-12-24", "2026-01-02"]]})
    assert r.status_code == 200, r.text
    # Friday 26 December and 2 January are excluded: the next is Friday 9 January.
    assert r.json()["next_due"] == "2026-01-09"
    assert "except 24 Dec 2025 to 2 Jan 2026" in r.json()["season_text"]
    cleared = api.patch(f"{M}/tasks/{task['id']}", json={"excluding": []}).json()
    assert cleared["next_due"] == "2025-12-26" and cleared["excluding"] is None


def test_the_forecast_counts_only_the_dates_in_season(api):
    task, pos = _task(api, interval=1, unit="months", last_done="2026-03-15")
    api.patch(f"{M}/tasks/{task['id']}", json={"season": {"months": [10, 11, 12, 1, 2, 3]}})
    fc = api.get(f"{M}/positions/{pos['id']}/forecast", params={"period": "month", "periods": 12}).json()
    due = [d["date"] for r in fc["rows"] for d in r["due"] if d["task_id"] == task["id"]]
    # Monthly, only on dates in October to March, whatever today is.
    assert due and all(int(d[5:7]) in (10, 11, 12, 1, 2, 3) for d in due)


def test_refusals(api):
    task, _ = _task(api, interval=500, unit="hours")
    bad = api.patch(f"{M}/tasks/{task['id']}", json={"season": {"months": [4, 5]}})
    assert bad.status_code == 422 and "goes by use" in bad.json()["detail"]
    task, _ = _task(api)
    bad = api.patch(f"{M}/tasks/{task['id']}", json={"excluding": ["not a date"]})
    assert bad.status_code == 422 and "excluded date" in bad.json()["detail"]
    bad = api.patch(f"{M}/tasks/{task['id']}", json={"season": {"months": list(range(1, 13))}})
    assert bad.status_code == 422


def test_the_season_is_an_event_and_the_graph_rebuilds_the_same():
    from backend.maintenance.service import PROJECTORS, Maintenance
    from backend.maintenance.store import GraphStore

    m = Maintenance(GraphStore(":memory:", PROJECTORS), "user-a", "tester")
    pos = m.create_position("Chlorinator")
    task = m.create_task(pos["id"], "Check the dosing", 1, "months", last_done="2026-03-15")
    m.set_task_season(task["id"], {"start": "10-01", "end": "03-31"}, ["2026-12-15"])
    view = m._task_view(m._get(task["id"], "Task"))
    # 15 April to 15 September out of season; 15 October and 15 November in; 15 December excluded.
    assert view["next_due"] == "2026-10-15" and view["season"] == {"start": "10-01", "end": "03-31"}
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before
