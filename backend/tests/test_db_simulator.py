"""The in-memory database a single-user install runs on: what it must do that mongomock alone doesn't."""

import threading
from concurrent.futures import ThreadPoolExecutor

import mongomock

from backend import db as db_mod


def _records():
    db_mod.get_db()  # sets the simulator up
    records = mongomock.MongoClient()["test"].records
    records.insert_many([{"_id": str(i), "name": f"Pump {i}", "data": [0] * 5, "results": {"plot": 1, "b10": 2}}
                         for i in range(60)])
    return records


def test_a_read_leaves_the_fields_it_was_asked_for_alone():
    records, fields = _records(), {"data": 0, "results.plot": 0}

    class Watched(dict):
        def pop(self, *a):
            raise AssertionError("the shared projection was changed")

    assert records.find_one({"_id": "1"}, Watched(fields)) == {"_id": "1", "name": "Pump 1", "results": {"b10": 2}}
    assert list(records.find({"_id": "2"}, {"_id": 0, "name": 1})) == [{"name": "Pump 2"}]


def test_many_reads_at_once_with_one_shared_list_of_fields():
    records, fields = _records(), {"data": 0, **{f"results.{k}": 0 for k in ("plot", "path", "risk", "curves")}}
    start = threading.Barrier(8)

    def read(_):
        start.wait()
        return [len(list(records.find({}, fields))) for _ in range(15)]

    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(read, range(8))) == [[60] * 15] * 8
