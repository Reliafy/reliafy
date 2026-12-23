"""History pushed by another system (POST /api/ingest/maintenance/history): the sheet import's rows,
sent by a script that may send them again."""
import mongomock
import pytest
from fastapi.testclient import TestClient

from backend.maintenance import runtime
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore

UID = "user-feed"
PATH = "/api/ingest/maintenance/history"
OLD = {"position": "Mill > Line 1 > Fan", "external_id": "E-21", "item": "Howden 21", "serial": "H-21",
       "fitted": "2020-01-02", "removed": "2024-05-06", "failed": True, "failure_mode": "Bearing seized"}
NOW = {"position": "Mill > Line 1 > Fan", "external_id": "E-22", "item": "Howden 22", "serial": "H-22",
       "fitted": "2024-05-07"}
PUMP = {"position": "Mill > Line 1 > Pump", "position_id": "FL-7", "external_id": "00031", "item": "KSB 80",
        "fitted": "2021-03-01"}


@pytest.fixture()
def feed(monkeypatch):
    from backend import config, db
    from backend.main import app
    from backend.routers import ingest as ingest_router
    from backend.services import tokens

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"f@example.org"})
    test_db = mongomock.MongoClient()["history_feed"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    monkeypatch.setattr(runtime, "_store", GraphStore(":memory:", PROJECTORS))
    ingest_router._hits.clear()
    test_db.users.insert_one({"_id": UID, "email": "f@example.org", "name": "F", "email_verified": True})

    class Feed:
        client = TestClient(app)
        db = test_db

        @property
        def m(self):
            return Maintenance(runtime.get_store(), UID)

        def token(self, *scopes):
            return tokens.create_token(test_db, UID, "feed", scopes=list(scopes))["token"]

        def send(self, body, token=None, query="", **headers):
            headers["Authorization"] = f"Bearer {token or self.ingest}"
            how = {"content": body} if isinstance(body, (str, bytes)) else {"json": body}
            return self.client.post(PATH + query, headers=headers, **how)

        def count(self, label):
            return len(self.m.s.nodes(UID, label))

    made = Feed()
    made.ingest = made.token("ingest")
    return made


def _rebuilt(feed):
    s = runtime.get_store()
    before = s.snapshot()
    s.rebuild()
    assert s.snapshot() == before


def test_rows_come_in_and_the_same_request_twice_adds_nothing(feed):
    body = {"rows": [OLD, NOW, PUMP]}
    r = feed.send(body)
    assert r.status_code == 200, r.text
    done = r.json()
    assert (done["new"], done["already_there"], done["refused"], done["dry_run"]) == (3, 0, 0, False)
    assert done["summary"] == ("3 new rows, 0 already here. Added 4 positions, 3 items, 3 fitments and 1 failure.")
    fan = next(p for p in feed.m.s.nodes(UID, "Position") if p["name"] == "Fan")
    first, second = sorted(feed.m._fitments_at(fan["id"]), key=lambda f: f["from"])
    assert (first["to"], first["end_reason"], second["to"]) == ("2024-05-06", "failure", None)
    seen = feed.m.s.event_count(UID)
    again = feed.send(body).json()
    assert (again["new"], again["already_there"], again["refused"]) == (0, 3, 0) and "import_id" not in again
    assert feed.m.s.event_count(UID) == seen
    assert (feed.count("Position"), feed.count("Item"), feed.count("Fitment")) == (4, 3, 3)
    assert [p["name"] for p in feed.m.s.nodes(UID, "Position") if p.get("external_id") == "FL-7"] == ["Pump"]
    _rebuilt(feed)


def test_overlapping_batches_and_what_happened_since(feed):
    """The fan is fitted in one batch; the next has it again, out and failed, and its replacement."""
    assert feed.send({"rows": [{k: v for k, v in OLD.items() if k in ("position", "external_id", "item", "fitted")},
                               PUMP]}).json()["new"] == 2
    done = feed.send([OLD, NOW, PUMP]).json()
    assert (done["new"], done["already_there"]) == (2, 1)
    assert (done["removals"], done["failures"], done["items_created"], done["fitments"]) == (1, 1, 1, 1)
    assert feed.send([NOW, OLD]).json()["already_there"] == 2  # in any order
    assert (feed.count("Item"), feed.count("Fitment"), feed.count("FailureMode")) == (3, 3, 1)
    _rebuilt(feed)


def test_a_dry_run_writes_nothing(feed):
    for tried in (feed.send({"rows": [OLD, PUMP], "dry_run": True}), feed.send([OLD, PUMP], query="?dry_run=true")):
        assert tried.status_code == 200 and tried.json()["dry_run"] and tried.json()["new"] == 2
    assert feed.m.s.event_count(UID) == 0
    assert feed.send({"rows": [OLD], "dry_run": "false"}).status_code == 422  # a word isn't true or false


def test_a_row_without_an_id_is_refused_with_the_reason(feed):
    r = feed.send({"rows": [NOW, {k: v for k, v in PUMP.items() if k != "external_id"}]})
    assert r.status_code == 422 and r.json()["refused"] == 1 and r.json()["count"] == 1
    assert r.json()["detail"].startswith("Row 2, external_id: There's no ID. Each row sent here needs one")
    assert feed.m.s.event_count(UID) == 0
    # The sheet import still takes it; and a position with nothing fitted goes by its own ID.
    from backend.maintenance import importer
    assert importer.run(feed.m, [{"position": "Mill > Line 1 > Pump", "item": "KSB 80", "fitted": "2021-03-01"}],
                        dry_run=True)["new"] == 1
    assert feed.send([{"position": "Mill > Line 2", "position_id": "FL-9"}]).json()["positions_created"] == 2


def test_a_bad_row_rolls_back_the_whole_request(feed):
    bad = [OLD, {**NOW, "fitted": "2024-13-07"}, {**PUMP, "failed": "maybe"}]
    r = feed.send({"rows": bad})
    assert r.status_code == 422 and r.json()["refused"] == 2
    assert [(p["rows"], p["column"]) for p in r.json()["problems"]] == [([2], "fitted"), ([3], "failed")]
    twice = feed.send({"rows": [{**NOW, "removed": "2025-01-01"}, NOW]})
    assert twice.status_code == 422 and twice.json()["refused"] == 2 and "Rows 1 and 2" in twice.json()["detail"]
    assert feed.m.s.event_count(UID) == 0 and feed.count("Position") == 0


def test_csv_through_a_saved_mapping(feed):
    feed.m.save_import_profile("Plant system", "history", {
        "position": "Functional Loc.", "external_id": "Equipment", "item": "Description", "fitted": "Start-up date",
        "removed": "Date removed", "failed": "Damage code"}, {"failed": {"B01": "yes", "*": "no"}}, "day_first")
    sheet = ("Functional Loc.;Equipment;Description;Start-up date;Date removed;Damage code\n"
             "PLT1 > P-201;000451;KSB 80;03.04.2018;09.11.2020;B01\nPLT1 > P-201;000452;KSB 80;10.11.2020;;\n")
    r = feed.send(sheet, query="?profile=plant%20system", **{"Content-Type": "text/csv"})
    assert r.status_code == 200, r.text
    assert r.json()["new"] == 2 and r.json()["failures"] == 1 and r.json()["read_as"]["profile"] == "Plant system"
    assert {i["external_id"] for i in feed.m.s.nodes(UID, "Item")} == {"000451", "000452"}  # its zeros kept
    wrong = feed.send(sheet, query="?profile=Nope", **{"Content-Type": "text/csv"})
    assert wrong.status_code == 422 and "Plant system" in wrong.json()["detail"]
    rows = [{"Functional Loc.": "PLT1 > P-201", "Equipment": "000452", "Description": "KSB 80",
             "Start-up date": "10.11.2020", "Date removed": "", "Damage code": ""}]
    assert feed.send({"rows": rows, "profile": "Plant system"}).json()["already_there"] == 1
    _rebuilt(feed)


def test_a_time_with_an_offset_is_the_workspaces_day(feed):
    feed.db.users.update_one({"_id": UID}, {"$set": {"time_zone": "Australia/Sydney"}})
    assert feed.send([{**PUMP, "fitted": "2024-05-06T20:30:00Z"}]).status_code == 200
    assert [f["from"] for f in feed.m.s.nodes(UID, "Fitment")] == ["2024-05-07"]
    assert feed.send([{**PUMP, "fitted": "2024-05-07"}]).json()["already_there"] == 1


def test_what_isnt_rows_is_refused_in_words(feed):
    for body, headers, says in (("{nope", {}, "must be JSON"), ({"items": []}, {}, "Send the rows"),
                                (["x"], {}, "Row 1"), ({"rows": [OLD], "profile": 3}, {}, "saved mapping's name"),
                                ([OLD] * 5001, {}, "5000")):
        r = feed.send(body, **headers)
        assert r.status_code == 422 and says in r.json()["detail"], r.text
    assert feed.send({"rows": []}).json()["summary"] == "No rows were sent."


def test_who_may_send(feed, monkeypatch):
    from backend import config

    assert feed.client.post(PATH, json=[OLD]).status_code == 401
    assert feed.send([OLD], token="rlf_nope").status_code == 401
    denied = feed.send([OLD], token=feed.token("read"))
    assert denied.status_code == 403 and "ingest" in denied.json()["detail"]
    monkeypatch.setattr(config, "BILLING_ENABLED", True)  # and no Pro plan on the account
    assert feed.send([OLD]).status_code == 402
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", set())
    assert feed.send([OLD]).status_code == 404
    assert runtime.get_store().event_count(UID) == 0


def test_too_many_requests_are_turned_away(feed, monkeypatch):
    monkeypatch.setattr("backend.services.api_rate._RATE_LIMIT", 2)
    codes = [feed.send([PUMP]).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
