"""Everything a law, a regulation or a standard requires, in one list (Dec 2026): what's required, when it was last done,
by whom, with what result, the proof, when it's next due and what's overdue.

One row a task whose source is a law (working_days.py), from the last job that did it and what was said of it there
(legal_results.py). Worked out in one pass over the workspace (performance/facts.py), a kind of record at a time, so
2,000 tasks take no more reads than ten.

* What's shown is the last time it was done. What's left out there is ``missing``, never filled in from the time before.
* ``failed``: the last result anybody gave was that it failed. A later job closed with no result doesn't clear it; one
  that passed does, this task's own or the repair job's, inspected again.
* Last done later than any job says (an import, or set by hand): there's no job to hold its result, so it has none.
* Left out: retired tasks, and those on something retired or in a product's design. On something out of service, or in a
  package that's paused, a task is listed and isn't overdue, as everywhere else.
"""

from __future__ import annotations

import tempfile
from collections.abc import Iterator
from typing import IO, TYPE_CHECKING, Any

from backend.maintenance import read_cache
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.measurements import _on_event_only
from backend.maintenance.legal_results import FAILED, FIELDS, RESULTS
from backend.maintenance.working_days import LAW

#: What the list can be narrowed to, and how the page calls it.
SHOW = {"overdue": "Overdue", "failed": "Failed", "missing": "Something missing", "run_out": "Certificate run out"}
#: Rows in one page of the list, unless asked, and at most.
PAGE, MOST_ROWS = 100, 500
FORMATS = ("xlsx", "csv")
COLUMNS = (
    ("Task", "name"), ("Required by", "law"), ("On", "on_name"), ("Where", "where"), ("Location", "place"), ("How often", "timing"),
    ("Last done", "last_done"), ("Inspected by", "who"), ("Result", "result_words"), ("Certificate or report number", "number"),
    ("Certificate runs out", "expires"), ("Files", "files"), ("Work order", "job_number"), ("Closed by", "closed_by_name"),
    ("Next due", "next_due"), ("Overdue", "overdue"), ("Days overdue", "days_late"), ("To know", "to_know"),
    ("Task id", "task_id"), ("On id", "on_id"), ("Work order id", "job_id"))
_WIDTHS = {"name": 34, "law": 34, "on_name": 28, "where": 44, "place": 34, "timing": 34, "who": 28, "result_words": 24, "files": 40,
           "to_know": 60}
MISSING = {"who": "who inspected it", "result": "the result", "proof": "proof"}


class LegalWorkOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: the list of work required by law."""

    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any: ...  # the rest of Maintenance

    def legal_work(self, location_id: str | None = None, show: str | None = None, q: str | None = None,
                   limit: int | None = PAGE, offset: int | None = 0) -> dict:
        """The tasks required by law, overdue first, then failed, then certificates run out, then by when they're next
        due. ``location_id``: only those there or inside it; ``show``: one of :data:`SHOW`; ``q``: words in the task,
        the law, what it's on, where, the inspector or the certificate's number. ``counts`` are of the place and the
        words, whatever ``show`` is."""
        found, counts = self._legal_found(location_id, show, q)
        size, at = max(1, min(int(limit or PAGE), MOST_ROWS)), max(0, int(offset or 0))
        return {"today": self.today(), "total": len(found), "counts": counts, "limit": size, "offset": at,
                "rows": self._closers_named(found[at:at + size])}

    def _legal_found(self, location_id, show, q) -> tuple[list[dict], dict[str, int]]:
        self._need_work_management()
        if show and show not in SHOW:
            raise Invalid(f"show is one of {', '.join(SHOW)}.")
        inside = None
        if location_id:
            self._get(location_id, "Location")
            inside = set(self._location_ids_in(location_id))
        every = read_cache.cached(self.s, ("legal_work", self.org, self.today(), str(self.tz)),
                                  lambda: tuple(_rows(self)), frozen=True, series=True)
        words = (q or "").strip().lower()
        here = [r for r in every if (inside is None or r["location_id"] in inside) and (not words or words in r["find"])]
        counts = {"all": len(here), **{k: sum(1 for r in here if k in r["marks"]) for k in SHOW}}
        return [r for r in here if not show or show in r["marks"]], counts

    def _closers_named(self, rows: list[dict]) -> list[dict]:
        """The rows as they're given: with who closed each job, by the name they have now."""
        jobs = {r["last"]["work_order"]["id"]: r["last"]["closer"] for r in rows if r["last"]}
        names = {w["id"]: w.get("closed_by_name") or "" for w in self.signed_jobs(lambda: iter(jobs.values()))} if jobs else {}
        out = []
        for r in rows:
            last = r["last"] and {**{k: v for k, v in r["last"].items() if k != "closer"},
                                  "closed_by_name": names.get(r["last"]["work_order"]["id"], "")}
            out.append({**{k: v for k, v in r.items() if k not in ("find", "location_id")}, "last": last})
        return out

    def legal_work_file(self, fmt: str = "xlsx", location_id: str | None = None, show: str | None = None,
                        q: str | None = None) -> tuple[IO[bytes], str]:
        """The whole list as it's narrowed, as a file ready to read, and its name."""
        from backend.maintenance.order_list import SPILL
        from backend.services.table_files import XlsxWriter, write_csv

        if fmt not in FORMATS:
            raise Invalid("format is xlsx or csv.")
        rows = self._closers_named(self._legal_found(location_id, show, q)[0])
        cells = [[_cell(r).get(k) for _, k in COLUMNS] for r in rows]
        headings = [h for h, _ in COLUMNS]
        out = tempfile.SpooledTemporaryFile(max_size=SPILL)
        if fmt == "csv":
            write_csv(out, headings, cells)
        else:
            with XlsxWriter(out) as book:
                book.sheet("Required by law", headings, cells, [_WIDTHS.get(k, max(12, len(h) + 2)) for h, k in COLUMNS])
        out.seek(0)
        return out, f"Required by law {self.today()}.{fmt}"


# ---- the one pass ----------------------------------------------------------------------

def _rows(m) -> Iterator[dict]:
    from backend.maintenance.performance.facts import Facts, in_bulk  # it reads through modules that import the service

    with in_bulk(m):
        f = Facts(m, m.today(), m.today())
        done, files = _doings(f), _files(f)
        index = m._package_index()
        rows = [row for task in f.tasks.values() if (row := _row(f, task, index.get(task["id"]), done, files))]
    yield from sorted(rows, key=_order)


def _order(r: dict) -> tuple:
    urgent = next((n for n, k in enumerate(("overdue", "failed", "run_out")) if k in r["marks"]), 3)
    return urgent, r["next_due"] or "9999-12-31", r["name"].lower(), r["task_id"]


def _doings(f) -> dict[str, list[tuple[dict, dict, bool]]]:
    """Each task's closed jobs, the newest first: (job, what it says of the task, whether it only inspected it again)."""
    by_law = {t["id"] for t in f.tasks.values() if t.get("source") == LAW}
    out: dict[str, list[tuple[dict, dict, bool]]] = {}
    for w in f.jobs:
        if w["status"] != "closed":
            continue
        said = w.get("legal") or {}
        did = {*w["task_ids"], *(x["id"] for x in w.get("credited") or [])}
        for task_id in by_law & {*did, *said}:
            out.setdefault(task_id, []).append((w, said.get(task_id) or {}, task_id not in did))
    for jobs in out.values():
        jobs.sort(key=lambda x: (x[0].get("closed") or "", x[0]["number"]), reverse=True)
    return out


def _files(f) -> dict[str, list[dict]]:
    """The files and links on each job."""
    out: dict[str, list[dict]] = {}
    for d in f.r.nodes("Document"):
        on = f.r.one(d["id"], "OF")
        if on and not d.get("removed"):
            out.setdefault(on, []).append({"id": d["id"], "title": d["title"], "kind": d["kind"], "url": d.get("url"),
                                           "stored": bool(d.get("stored"))})
    for rows in out.values():
        rows.sort(key=lambda d: (d["title"].lower(), d["id"]))
    return out


def _row(f, task: dict, entry: dict | None, done: dict, files: dict) -> dict | None:
    from backend.maintenance.export_all import timing_words
    from backend.maintenance.performance.overdue import task_now

    on = f.r.one(task["id"], "ON")
    if task.get("source") != LAW or task.get("retired") or not on:
        return None
    at = f.belongs(on, f.today)
    if f.group(at) is None or f.retired(on):
        return None
    m, by_event = f.m, _on_event_only(task)
    out_now = f.out_today(on)
    due, late, days = (None, False, 0) if out_now else task_now(f, task, entry)
    jobs = done.get(task["id"]) or []
    last, last_done = _last(f, task, jobs, files)
    given = next(((w, said) for w, said, _ in jobs if said.get("result")), None)
    failed = given and given[1]["result"] == FAILED and {"on": given[0]["closed"], "work_order": _job(given[0])}
    job = min(f.open_for.get(task["id"]) or (), key=lambda w: (w.get("due") or "9999-12-31", w["number"]), default=None)
    # A task whose last doing has no job says nothing of it: all three are missing.
    missing = last["missing"] if last else list(MISSING) if last_done else []
    marks = [k for k, is_so in (("overdue", late), ("failed", failed), ("missing", missing),
                                ("run_out", last and last["expired"])) if is_so]
    kind, name, where, location = f.r.kind(on), f.name(on), f.words(at), _place(f, at)
    place = f.words(location) if location else ""
    trigger = m._trigger_view(task.get("trigger")) if task.get("trigger") else None
    law = task.get("reference") or ""
    find = " ".join([task["name"], law, name, where, place, *((last or {}).get(k) or "" for k in ("who", "number"))]).lower()
    return {"task_id": task["id"], "name": task["name"], "law": law, "on": {"kind": kind, "id": on, "name": name},
            "where": where, "place": place, "location_id": location,
            "timing": timing_words(task, f.r.name(entry["package"]["id"]) if entry else "", trigger),
            "last_done": last_done, "last": last, "failed": failed or None, "missing": missing,
            "next_due": due, "overdue": late, "days_late": days, "open_work_order": job and {**_job(job), "status": job["status"]},
            "waits": "out_of_service" if out_now else "event" if by_event and not job else
                     "paused" if entry and not entry["active"] and not due else None,
            "marks": marks, "find": find}


def _place(f, at: str | None) -> str | None:
    """The location something is at: its own, or that of what it's inside."""
    kind = f.r.kind(at)
    if kind == "position":
        return next((x for p in f.chain(at) if (x := f.r.location_of(p))), None)
    return at if kind == "location" else f._stored(at) if at else None


def _job(w: dict) -> dict:
    return {"id": w["id"], "number": w["number"], "title": w["title"]}


def _last(f, task: dict, jobs: list[tuple[dict, dict, bool]], files: dict) -> tuple[dict | None, str | None]:
    """The last time it was done, or inspected again, as its job has it (None: no job has), and the day it was done."""
    held = task.get("last_done")
    # Inspected again with no result given says nothing more than the job before it.
    w, said, again = next((x for x in jobs if not x[2] or x[1].get("result")), (None, {}, False))
    if w is None or (held and held > w["closed"]):
        return None, held
    proof = files.get(w["id"]) or []
    # What naming whoever closed it reads (who_did.py): theirs as they're called now, so it isn't kept here.
    closer = {k: w.get(k) for k in ("id", "number", "status", "imported", "closed_by", "closed_by_name")}
    return {"work_order": _job(w), "on": w["closed"], "again": again, **{k: said.get(k) for k in FIELDS},
            "expired": bool(said.get("expires") and said["expires"] < f.today), "files": proof, "closer": closer,
            "missing": [k for k in ("who", "result") if not said.get(k)]
            + ([] if said.get("number") or proof else ["proof"])}, held or w["closed"]


# ---- as a sheet ------------------------------------------------------------------------

def _cell(r: dict) -> dict:
    """A row of the file: flat, in words."""
    last = r["last"] or {}
    failed, waits = r["failed"], {"out_of_service": "Out of service", "event": "Due when its event happens",
                                  "paused": "Its package is paused"}.get(r["waits"] or "")
    know = [f"Failed on {failed['on']} (work order #{failed['work_order']['number']})" if failed else "",
            "Certificate run out" if last.get("expired") else "",
            f"Not said: {', '.join(MISSING[k] for k in r['missing'])}" if r["missing"] else "",
            "No work order for the last time it was done" if r["last_done"] and not r["last"] else "",
            "No record of it being done" if not r["last_done"] else "",
            f"Inspected again on {last['on']}" if last.get("again") else "",
            f"Work order #{r['open_work_order']['number']} is open" if r["open_work_order"] else "", waits]
    return {**r, "on_name": r["on"]["name"], "on_id": r["on"]["id"], **{k: last.get(k) for k in FIELDS},
            "result_words": RESULTS.get(last.get("result") or "", ""), "closed_by_name": last.get("closed_by_name"),
            "files": "; ".join(x["title"] + (f" ({x['url']})" if x["url"] and not x["stored"] else "") for x in last.get("files") or []),
            "job_number": (last.get("work_order") or {}).get("number"), "job_id": (last.get("work_order") or {}).get("id"),
            "days_late": r["days_late"] or None, "to_know": ". ".join(filter(None, know))}
