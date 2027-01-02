"""Making a workspace's export (``export_all.py``) off the request, and keeping it a day.

A large workspace's files take minutes, longer than a request may, so an export is a job:
asked for, made in the background, then downloaded. With the queue set up it runs as a
call to this app's own private route (:data:`PATH`), else on a thread in this process.

One document per workspace and format in ``maintenance_exports`` holds the last file made
and the job making the next, so asking twice gives one job::

    {_id: "<workspace>:<format>", org, format, delete_at,
     job: {id, status: queued | running | done | failed, by, started_at, beat_at, table, done, of},
     file: {id, name, size, rows, made_at}}

The bytes are in ``maintenance_export_chunks``, 1 MiB each, written as the file is made: it
is never whole in memory or on disk. Both carry ``delete_at`` with a TTL index, so a file
goes a day after it was made; making a new one takes the last one's place.
"""

from __future__ import annotations

import io
import logging
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import IO, Iterator, cast

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from backend.clock import utc_now as _now
from backend.maintenance import export_all
from backend.maintenance.core.errors import Invalid
from backend.maintenance.webhook_runner import workspace_of
from backend.services import compute_queue, time_zones
from backend.services.table_files import XLSX

logger = logging.getLogger(__name__)

PATH = "/internal/maintenance/export/run"
FORMATS = {"xlsx": (export_all.write_xlsx, XLSX), "zip": (export_all.write_zip, "application/zip")}
#: How long a file is kept, and how old one may be and still answer the API.
KEEP = timedelta(hours=24)
FRESH = timedelta(minutes=15)
#: A job not heard from in this long has died (a server that stopped): the next asker starts again.
QUIET = timedelta(minutes=10)
#: The queue's longest wait for a call's answer.
DEADLINE_S = 1800
CHUNK = 1024 * 1024
FAILED = "The export couldn't be made. Try again."
STOPPED = "The export stopped before it was finished. Try again."

#: One at a time in a process: each is all processor.
_one = threading.Lock()


_indexed: set[int] = set()


def _ensure_indexes(db) -> None:
    """Once a database a process (backend/db.py knows nothing of Maintenance)."""
    if id(db) in _indexed:
        return
    _indexed.add(id(db))
    db["maintenance_exports"].create_index("delete_at", expireAfterSeconds=0)
    db["maintenance_export_chunks"].create_index("delete_at", expireAfterSeconds=0)
    db["maintenance_export_chunks"].create_index("file")
    db["maintenance_export_chunks"].create_index("org")


def _utc(value: datetime | None) -> datetime | None:
    return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


def _key(org: str, fmt: str) -> str:
    if fmt not in FORMATS:
        raise Invalid("format is xlsx (an Excel workbook) or zip (CSV and JSON files).")
    return f"{org}:{fmt}"


# ---- asking ------------------------------------------------------------------------------

def _alive(job: dict | None) -> bool:
    beat = _utc((job or {}).get("beat_at"))
    return job is not None and job.get("status") in ("queued", "running") and beat is not None and _now() - beat < QUIET


def view(doc: dict | None, fmt: str) -> dict:
    """An export as a reader sees it: what's being made, and the file there is."""
    doc = doc or {}
    job, file = doc.get("job") or {}, doc.get("file")
    made = _utc((file or {}).get("made_at"))
    out: dict = {"format": fmt, "status": "none", "progress": None, "error": None, "file": None}
    if file and made and _now() - made < KEEP:
        out["file"] = {"name": file["name"], "size": file["size"], "rows": file["rows"], "made_at": made.isoformat(),
                       "until": (made + KEEP).isoformat()}
    if _alive(job):
        out |= {"status": "making", "progress": {"table": job.get("table"), "done": job.get("done", 0),
                                                 "of": job.get("of", 0)}}
    elif job.get("status") == "failed" or job.get("status") in ("queued", "running"):
        out |= {"status": "failed", "error": FAILED if job["status"] == "failed" else STOPPED}
    elif out["file"]:
        out["status"] = "ready"
    return out


def current(db, org: str, fmt: str) -> dict:
    return view(db["maintenance_exports"].find_one({"_id": _key(org, fmt)}), fmt)


def start(db, store, org: str, by: str, fmt: str) -> dict:
    """Have the workspace's export made, unless it's being made already. Returns its view."""
    key, now = _key(org, fmt), _now()
    _ensure_indexes(db)
    job_id = uuid.uuid4().hex
    job = {"id": job_id, "status": "queued", "by": by, "started_at": now, "beat_at": now}
    idle = {"$or": [{"job.status": {"$nin": ["queued", "running"]}}, {"job.beat_at": {"$lt": now - QUIET}}]}
    try:
        doc = db["maintenance_exports"].find_one_and_update(
            {"_id": key, **idle}, {"$set": {"org": org, "format": fmt, "job": job, "delete_at": now + KEEP}},
            upsert=True, return_document=ReturnDocument.AFTER)
    except DuplicateKeyError:  # one is being made
        return current(db, org, fmt)
    try:
        if compute_queue.own_url(PATH) is not None:
            compute_queue.enqueue_own(f"export-{job_id}", PATH, {"workspace": org, "format": fmt, "job": job_id},
                                      now, deadline_s=DEADLINE_S)
        else:
            threading.Thread(target=run, args=(db, store, org, fmt, job_id), daemon=True,
                             name="maintenance-export").start()
    except Exception:  # noqa: BLE001 - said on the export
        logger.exception("maintenance: an export for %s wasn't started", org)
        _end(db, key, job_id, {"job.status": "failed"})
        return current(db, org, fmt)
    return view(doc, fmt)


# ---- making ------------------------------------------------------------------------------

class _Superseded(Exception):
    """Another job took this one's place while it was making its file."""


class ChunkWriter(io.RawIOBase):
    """A file that is only written to, kept in the database a mebibyte at a time."""

    def __init__(self, db, org: str, file_id: str):
        self._chunks, self._file, self._until = db["maintenance_export_chunks"], file_id, _now() + KEEP
        self._org = org  # a team's go when it's deleted (backend/services/teams.py)
        self._held, self._n, self.size = bytearray(), 0, 0

    def writable(self) -> bool:
        return True

    def write(self, data) -> int:
        self._held += data
        self.size += len(data)
        while len(self._held) >= CHUNK:
            self._put(CHUNK)
        return len(data)

    def _put(self, size: int) -> None:
        self._chunks.insert_one({"_id": f"{self._file}:{self._n:06d}", "org": self._org, "file": self._file, "n": self._n,
                                 "data": bytes(self._held[:size]), "delete_at": self._until})
        del self._held[:size]
        self._n += 1

    def finish(self) -> None:
        if self._held:
            self._put(len(self._held))


def _end(db, key: str, job_id: str, changes: dict) -> bool:
    """Finish a job, if it's still the one running."""
    return db["maintenance_exports"].update_one({"_id": key, "job.id": job_id}, {"$set": changes}).matched_count == 1


def run(db, store, org: str, fmt: str, job_id: str) -> bool:
    """Make one export. Never raises: what went wrong is on the job. True if its file was made."""
    key = _key(org, fmt)
    with _one:
        claimed = db["maintenance_exports"].find_one_and_update(
            {"_id": key, "job.id": job_id, "job.status": "queued"},
            {"$set": {"job.status": "running", "job.beat_at": _now()}})
        if claimed is None:
            return False
        file_id = uuid.uuid4().hex
        try:
            file = _make(db, store, org, fmt, key, job_id, file_id)
        except _Superseded:
            _drop(db, file_id)
            return False
        except Exception:  # noqa: BLE001 - said on the export
            logger.exception("maintenance: the export of %s as %s failed", org, fmt)
            _drop(db, file_id)
            _end(db, key, job_id, {"job.status": "failed"})
            return False
        if not _end(db, key, job_id, {"job.status": "done", "file": file, "delete_at": file["made_at"] + KEEP}):
            _drop(db, file_id)
            return False
        if claimed.get("file"):
            _drop(db, claimed["file"]["id"])
        return True


def _make(db, store, org: str, fmt: str, key: str, job_id: str, file_id: str) -> dict:
    from backend.maintenance.service import Maintenance

    store.sync()
    m = Maintenance(store, org, None, time_zone=time_zones.of_owner(db, org))
    workspace = workspace_of(db, org)["name"]

    def progress(table: str, done: int, of: int) -> None:
        if not _end(db, key, job_id, {"job.beat_at": _now(), "job.table": table, "job.done": done, "job.of": of}):
            raise _Superseded()

    out = ChunkWriter(db, org, file_id)
    counts = FORMATS[fmt][0](m, cast(IO[bytes], out), workspace, progress)
    out.finish()
    return {"id": file_id, "name": export_all.filename("" if workspace == "Personal" else workspace, fmt, m.today()),
            "size": out.size, "rows": sum(counts.values()), "made_at": _now()}


def _drop(db, file_id: str) -> None:
    db["maintenance_export_chunks"].delete_many({"file": file_id})


# ---- reading -----------------------------------------------------------------------------

def ready_file(db, org: str, fmt: str, newer_than: timedelta = KEEP) -> dict | None:
    """The workspace's last file in this format ({id, name, size, made_at}), if it's no older
    than that."""
    file = (db["maintenance_exports"].find_one({"_id": _key(org, fmt)}) or {}).get("file")
    made = _utc((file or {}).get("made_at"))
    return file if made and _now() - made < newer_than else None


def read(db, file: dict) -> Iterator[bytes]:
    """The file's bytes, a chunk at a time."""
    sent, n = 0, 0
    while sent < file["size"]:
        chunk = db["maintenance_export_chunks"].find_one({"_id": f"{file['id']}:{n:06d}"})
        if chunk is None:
            raise OSError("The export was replaced while it was being read.")
        data = bytes(chunk["data"])
        sent, n = sent + len(data), n + 1
        yield data
