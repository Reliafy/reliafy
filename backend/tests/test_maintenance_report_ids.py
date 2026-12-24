"""A field report's id, and each of its attachments', belongs to the workspace it was first used in
(backend/maintenance/captures.py): anywhere else it's answered as an id that can't be used, and nothing changes."""

import uuid
from concurrent.futures import ThreadPoolExecutor

import mongomock
import pytest

from backend import config
from backend.maintenance import captures, photos
from backend.maintenance import runtime as maintenance_runtime
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance, NotFound
from backend.maintenance.store import GraphStore
from backend.maintenance.work_requests import Requests
from backend.tests import mongo_support
from backend.tests.test_api_tools import A, B, _auth, env, maint  # noqa: F401 - fixtures
from backend.tests.test_maintenance_captures import BASE, jpeg, m4a, new_id, send, sha

pytestmark = pytest.mark.usefixtures("mcp_on")

NORTH, SOUTH = "team:north", "team:south"


class World:
    """Two workspaces on one server, with one place their reports' content is kept."""

    def __init__(self, files, photo_files, db, folder=None):
        self.files, self.photo_files, self.db, self.folder = files, photo_files, db, folder
        self.graph = GraphStore(":memory:", PROJECTORS)

    def of(self, org) -> captures.Captures:
        return captures.Captures(Maintenance(self.graph, org, "pat"), self.files, self.photo_files, self.db)

    def everything(self) -> dict:
        """All there is: the log's length, every record beside it and every file."""
        kept = {n: sorted(map(repr, self.db[n].find({}))) for n in sorted(self.db.list_collection_names())}
        on_disk = {p.name: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()} if self.folder else {}
        return {"events": [self.graph.event_count(o) for o in (NORTH, SOUTH)], "graph": self.graph.snapshot(),
                "kept": kept, "files": on_disk}


@pytest.fixture(params=["files", "mongomock", "mongodb"])
def world(request, tmp_path):
    if request.param == "files":
        yield World(captures.FileCaptureStore(str(tmp_path / "captures")), photos.FilePhotoStore(str(tmp_path / "photos")),
                    mongomock.MongoClient()["reports"], tmp_path)
        return
    if request.param == "mongomock":
        db = mongomock.MongoClient()["reports"]
        yield World(captures.MongoCaptureStore(db), photos.MongoPhotoStore(db), db)
        return
    if not mongo_support.configured():
        pytest.skip("MONGO_TEST_URI isn't set")
    name = mongo_support.database_name()
    db = mongo_support.client()[name]
    yield World(captures.MongoCaptureStore(db), photos.MongoPhotoStore(db), db)
    mongo_support.drop(name)


def refusal(call, *args, **kwargs) -> str:
    with pytest.raises(Invalid) as said:
        call(*args, **kwargs)
    return str(said.value)


def like_a_bad_id(taken, said) -> None:
    """``said(id)`` of an id that's taken is what it is of one that isn't an id at all."""
    bad = "not-an-id"
    assert said(taken).replace(taken, "?") == said(bad).replace(bad, "?")


def report(c, notes="Seal weeping") -> dict:
    """A report with a photo, a recording and a file half sent; their ids."""
    ids = {"report": new_id(), "photo": new_id(), "sound": new_id(), "half": new_id()}
    c.create(ids["report"], notes=notes, location={"lat": -27.4, "lon": 153.0})
    send(c, ids["report"], ids["photo"], jpeg(size=(60, 40)), "photo")
    send(c, ids["report"], ids["sound"], m4a(), "audio")
    c.declare(ids["report"], ids["half"], kind="audio", size=3000)
    c.append(ids["report"], ids["half"], 0, m4a()[:1000])
    return ids


def test_an_id_is_used_in_its_own_workspace_only(world):
    north, south = world.of(NORTH), world.of(SOUTH)
    ids = report(north)
    own = new_id()
    south.create(own, notes="Ours")
    before = world.everything()

    like_a_bad_id(ids["report"], lambda i: refusal(south.create, i, notes="Ours"))
    for taken in ids.values():  # the attachments', and the report's own, on a report of theirs
        like_a_bad_id(taken, lambda i: refusal(south.declare, own, i, kind="audio", size=3000))
        like_a_bad_id(taken, lambda i: refusal(south.declare, own, i, kind="photo", size=10))
        like_a_bad_id(taken, lambda i: refusal(south.create, i))
        with pytest.raises(NotFound):  # as one nobody has said anything about
            south.append(own, taken, 0, b"abc")
        assert south.served(own, taken) is None
    # And what's asked of the report itself is answered as for one that isn't there.
    for call in (lambda i: south.get(i), lambda i: south.set_status(i, "done"), lambda i: south.keep(i),
                 lambda i: south.expire(i, "deleted"), lambda i: south.declare(i, new_id(), kind="audio", size=9),
                 lambda i: south.declare(i, ids["photo"], kind="photo", size=9),
                 lambda i: south.append(i, ids["half"], 1000, b"abc")):
        unknown = new_id()
        with pytest.raises(NotFound) as theirs:
            call(ids["report"])
        with pytest.raises(NotFound) as nobodys:
            call(unknown)
        assert str(theirs.value).replace(ids["report"], "?") == str(nobodys.value).replace(unknown, "?")
    assert south.served(ids["report"], ids["sound"]) is None and south.served(ids["report"], ids["photo"]) is None
    assert [r["id"] for r in south.list()["reports"]] == [own]
    assert world.everything() == before

    # Theirs is whole, and what was half sent goes on.
    got = north.get(ids["report"])
    assert got["notes"] == "Seal weeping" and got["location"]["lat"] == -27.4 and got["media_arrived"] == 2
    assert north.served(ids["report"], ids["sound"])[0] == m4a()
    assert north.append(ids["report"], ids["half"], 1000, m4a()[1000:])["complete"] is True


def test_an_id_stays_its_workspaces_when_what_it_held_has_gone(world):
    north, south = world.of(NORTH), world.of(SOUTH)
    ids = report(north)
    north.expire(ids["report"], "deleted")
    world.db["maintenance_capture_uploads"].delete_many({})  # forgotten after a week
    own = new_id()
    south.create(own, notes="Ours")
    before = world.everything()
    like_a_bad_id(ids["report"], lambda i: refusal(south.create, i))
    for name in ("photo", "sound", "half"):
        like_a_bad_id(ids[name], lambda i: refusal(south.declare, own, i, kind="audio", size=3000))
    assert world.everything() == before
    assert north.create(ids["report"])["expired"] is True  # sent again by whoever sent it: the one there is


def test_an_upload_taken_up_after_a_week_carries_on(world):
    north, south = world.of(NORTH), world.of(SOUTH)
    ids = report(north)
    world.db["maintenance_capture_uploads"].delete_many({})
    own = new_id()
    south.create(own)
    refusal(south.declare, own, ids["half"], kind="audio", size=3000)
    assert north.declare(ids["report"], ids["half"], kind="audio", size=3000)["received"] == 1000
    assert north.append(ids["report"], ids["half"], 1000, m4a()[1000:])["complete"] is True


def test_the_store_keeps_to_the_workspace_by_itself(world):
    files, an_id = world.files, new_id()
    files.put_content(an_id, NORTH, {"notes": "n", "location": None})
    files.append(an_id, NORTH, 0, b"abc")
    assert files.holder(an_id) == NORTH and files.claim(an_id, NORTH) and not files.claim(an_id, SOUTH)
    refusal(files.put_content, an_id, SOUTH, {"notes": "x"})
    refusal(files.append, an_id, SOUTH, 0, b"xyz")
    refusal(files.append, an_id, SOUTH, 3, b"xyz")
    assert files.content(an_id, SOUTH) is None and files.contents([an_id], SOUTH) == {}
    assert files.size(an_id, SOUTH) == 0 and files.read(an_id, SOUTH) is None
    files.delete(an_id, SOUTH)
    files.delete_content(an_id, SOUTH)
    assert files.content(an_id, NORTH) == {"notes": "n", "location": None}
    assert files.size(an_id, NORTH) == 3 and files.read(an_id, NORTH) == b"abc"
    files.delete(an_id, NORTH)
    files.delete_content(an_id, NORTH)
    assert files.read(an_id, NORTH) is None and files.content(an_id, NORTH) is None
    assert files.holder(an_id) == NORTH and not files.claim(an_id, SOUTH)
    assert files.holder(new_id()) is None


def test_two_workspaces_at_once_and_one_has_it(world):
    for _ in range(10):
        an_id = new_id()
        with ThreadPoolExecutor(8) as pool:
            won = dict(pool.map(lambda org: (org, world.files.claim(an_id, org)), [f"team:{n}" for n in range(8)]))
        assert [org for org, has in won.items() if has] == [world.files.holder(an_id)]


def _forget_the_ids(world) -> None:
    """Leave the content with no record of its ids beside it."""
    if world.folder:
        for p in (world.folder / "captures").glob("*.org"):
            p.unlink()
        return
    world.db["maintenance_capture_ids"].delete_many({})
    world.db["maintenance_capture_files"].update_many({}, {"$unset": {"org": ""}})


def test_content_with_no_record_of_its_ids_is_still_its_workspaces(world):
    north, south = world.of(NORTH), world.of(SOUTH)
    ids = report(north)
    _forget_the_ids(world)
    own = new_id()
    south.create(own)
    before = world.everything()
    like_a_bad_id(ids["report"], lambda i: refusal(south.create, i))
    for forgotten in (False, True):  # while the upload is remembered, and after
        for name in ("photo", "sound", "half"):
            like_a_bad_id(ids[name], lambda i: refusal(south.declare, own, i, kind="audio", size=3000))
        if not forgotten:
            assert world.everything() == before
            half = north.append(ids["report"], ids["half"], 1000, m4a()[1000:2000])  # one under way goes on
            assert half["received"] == 2000
            _forget_the_ids(world)
            world.db["maintenance_capture_uploads"].delete_many({})
    assert north.get(ids["report"])["notes"] == "Seal weeping"
    assert north.served(ids["report"], ids["sound"])[0] == m4a() and north.served(ids["report"], ids["photo"])
    out = north.expire(ids["report"], "deleted")
    assert out["media_removed"] == 1 and world.files.read(ids["sound"], NORTH) is None


def test_an_assets_photo_has_its_id_already(world):
    """A photo added to an asset keeps its bytes in the same place as a report's."""
    m = Maintenance(world.graph, NORTH, "pat")
    pump, photo_id = m.create_position("Feed pump")["id"], new_id()
    cleaned = photos.clean(jpeg(size=(60, 40)))
    for size in ("full", "thumb"):
        world.photo_files.put(photo_id, size, cleaned[size])
    m.add_photo(photo_id, pump, cleaned)
    south, own = world.of(SOUTH), new_id()
    south.create(own)
    raw = jpeg(size=(50, 50), colour=(0, 0, 0))
    like_a_bad_id(photo_id, lambda i: refusal(south.declare, own, i, kind="photo", size=len(raw), sha256=sha(raw)))
    assert world.photo_files.get(photo_id, "full") == cleaned["full"]
    # In its own workspace the answer still says what it is.
    north = world.of(NORTH)
    mine = new_id()
    north.create(mine)
    assert "already used by something else in this workspace" in refusal(north.declare, mine, photo_id, kind="photo", size=9)


def test_a_photo_sent_with_a_request_is_its_workspaces(world):
    c = world.of(NORTH)
    asked = Requests(c.m, c)
    made = asked.make(uuid.uuid4().hex, "Seal leaking")
    photo_id = asked.add_photo(made["id"], uuid.uuid4().hex, jpeg(size=(60, 40)))["id"]
    assert world.files.holder(made["id"]) == world.files.holder(photo_id) == NORTH
    c.expire(made["id"], "deleted")
    south, own = world.of(SOUTH), new_id()
    south.create(own)
    refusal(south.declare, own, photo_id, kind="photo", size=9)
    refusal(south.create, made["id"])


# ---- over HTTP --------------------------------------------------------------------------------

@pytest.fixture()
def http(maint, monkeypatch, tmp_path):
    """The API with two people, each in a workspace of their own."""
    monkeypatch.setattr(maintenance_runtime, "_capture_store", captures.FileCaptureStore(str(tmp_path / "captures")))
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"a@example.org", "b@example.org"})
    return maint


def test_every_route_answers_another_workspaces_id_as_one_that_cant_be_used(http):
    from backend.auth import get_current_user
    from backend.main import app

    c, first, second = http.client, _auth(http.token[A]), _auth(http.token[B])
    cid, sound, own = new_id(), new_id(), new_id()
    clip = m4a()
    made = c.put(f"{BASE}/{cid}", json={"notes": "Bearing is loud"}, headers=first)
    assert made.json()["created"] is True, made.text
    c.post(f"{BASE}/{cid}/media/{sound}", json={"kind": "audio", "size": len(clip)}, headers=first)
    c.put(f"{BASE}/{cid}/media/{sound}?offset=0", content=clip, headers=first)
    assert c.put(f"{BASE}/{own}", json={"notes": "Ours"}, headers=second).json()["created"] is True

    def same(send, taken, other, status):
        """The taken id and the other are answered alike, but for the id itself."""
        a, b = send(taken), send(other)
        assert (a.status_code, a.text.replace(taken, "?")) == (b.status_code, b.text.replace(other, "?"))
        assert a.status_code == status, a.text

    bad, unknown = "nope", new_id()
    declared = {"kind": "audio", "size": len(clip)}
    same(lambda i: c.put(f"{BASE}/{i}", json={"notes": "x"}, headers=second), cid, bad, 422)
    same(lambda i: c.post(f"{BASE}/{i}", json={"notes": "x"}, headers=second), cid, bad, 422)
    same(lambda i: c.post(f"{BASE}/{own}/media/{i}", json=declared, headers=second), sound, bad, 422)
    same(lambda i: c.post(f"{BASE}/{own}/media/{i}", json=declared, headers=second), cid, bad, 422)
    asks = [("get", "", None), ("post", "/status", {"status": "done"}), ("post", "/keep", {}), ("delete", "", None),
            ("post", f"/media/{new_id()}", declared), ("get", f"/media/{sound}", None)]
    for method, path, body in asks:
        same(lambda i: c.request(method, f"{BASE}/{i}{path}", json=body, headers=second), cid, unknown, 404)
    for path in (f"/media/{sound}", f"/media/{sound}/bytes"):
        verb = "PUT" if path.endswith(sound) else "POST"
        same(lambda i: c.request(verb, f"{BASE}/{i}{path}?offset=0", content=b"abc", headers=second), cid, unknown, 404)
        same(lambda i: c.request(verb, f"{BASE}/{own}{path.replace(sound, i)}?offset=0", content=b"abc", headers=second),
             sound, unknown, 404)
    same(lambda i: c.get(f"{BASE}/{own}/media/{i}", headers=second), sound, unknown, 404)

    # The web app's own list of them, and its requests.
    app.dependency_overrides[get_current_user] = lambda: {
        "uid": B, "email": "b@example.org", "name": "B", "email_verified": True}
    try:
        web = "/api/maintenance/captures"
        for method, path, body in [a for a in asks if a[1] != asks[4][1]]:
            same(lambda i: c.request(method, f"{web}/{i}{path}", json=body), cid, unknown, 404)
        for method, path, body in [("get", "", None), ("post", "/decline", {"reason": "no"}), ("post", "/reopen", {}),
                                   ("post", "/job", {}), ("post", "/link", {"work_order_id": "x"})]:
            same(lambda i: c.request(method, f"/api/maintenance/requests/{i}{path}", json=body), cid, unknown, 404)
        same(lambda i: c.post(f"/api/maintenance/requests/{i}/photos/{new_id()}", content=jpeg(size=(40, 40)),
                              headers={"Content-Type": "image/jpeg"}), cid, unknown, 404)
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    got = c.get(f"{BASE}/{cid}", headers=first).json()
    assert got["notes"] == "Bearing is loud" and got["status"] == "new" and not got["keep"] and not got["expired"]
    assert c.get(f"{BASE}/{cid}/media/{sound}", headers=first).content == clip
    assert [r["id"] for r in c.get(BASE, headers=second).json()["reports"]] == [own]


def test_a_device_that_works_offline_sends_to_its_own_workspace(http):
    """What a device queued is for its own workspace: a report elsewhere is a thing the server doesn't have, and a
    photo's id is the workspace's own whatever id the device made."""
    import json

    c, first, second = http.client, _auth(http.token[A]), _auth(http.token[B])
    cid = new_id()
    c.put(f"{BASE}/{cid}", json={"notes": "Bearing is loud"}, headers=first)
    op = {"op_id": str(uuid.UUID(cid)), "device_seq": 1, "command": "photos.add", "args": {"target_id": cid},
          "device_time": "2026-11-04T00:14:05Z"}
    raw = jpeg(size=(60, 40))
    sent = c.post("/api/v1/maintenance/sync/photo", params={"op": json.dumps(op)}, content=raw,
                  headers={**second, "Content-Type": "image/jpeg"}).json()
    assert sent["op"]["status"] == "needs_decision" and sent["op"]["reason"] == "not_found"
    m = Maintenance(maintenance_runtime.get_store(), B, B)
    pump = m.create_position("Pump")["id"]
    op["args"] = {"target_id": pump}
    sent = c.post("/api/v1/maintenance/sync/photo", params={"op": json.dumps(op)}, content=raw,
                  headers={**second, "Content-Type": "image/jpeg"}).json()
    assert sent["op"]["status"] == "applied" and sent["photo"]["id"] != cid
    pack = c.post("/api/v1/maintenance/sync/pack", json={"tree": True, "keep": [cid]}, headers=second)
    assert pack.status_code == 200 and "Bearing is loud" not in pack.text and cid not in pack.text
    assert c.get(f"{BASE}/{cid}", headers=first).json()["notes"] == "Bearing is loud"
