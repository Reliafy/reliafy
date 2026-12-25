"""The Reliafy API client: every tool action, files, photos and ingest.

    from reliafy import Client

    rf = Client(token="rlf_...")                       # or RELIAFY_TOKEN / reliafy login
    rf.call("list", "models")                          # any tool action: POST /api/v1/list/models
    rf.call("analyse", "fit", data=[120, 340, 510], censored=[0, 0, 1])
    rf.call("guide", topic="life_data")                # a tool without actions

Every Reliafy MCP tool action is callable with :meth:`Client.call`, with the
same arguments and results as over MCP. ``GET /api/v1/tools`` (``rf.tools()``)
lists them; ``rf.spec()`` is the OpenAPI spec. Pure standard library.
"""

from __future__ import annotations

import json
import mimetypes
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Iterable

DEFAULT_BASE = "https://reliafy.com"
USER_AGENT = "reliafy-client/{version}"
#: The tools API this client needs (``api`` in ``GET /api/v1/tools``).
NEEDS_API = 1
OLD_SERVER = (
    "This Reliafy server doesn't have the tools API (POST /api/v1/{{tool}}/{{action}}), which reliafy-client "
    "{version} needs for this. It's on reliafy.com from the release that adds it; a self-hosted server needs "
    "updating. The 0.2 functions (reliafy.models.*, reliafy.data.*, reliafy.strategy.*, reliafy.fleet.*) "
    "still work against it.")
_FINISHED = ("done", "failed", "error", "cancelled", "canceled", "expired")


class ReliafyError(RuntimeError):
    """A refused or failed call. ``status`` is the HTTP status (None when the
    server couldn't be reached); ``detail`` is the server's message, and
    ``body`` its whole answer (``push_history``'s ``problems``, row by row)."""

    def __init__(self, message: str, status: int | None = None, detail: Any = None, body: dict | None = None):
        super().__init__(message)
        self.status = status
        self.detail = detail if detail is not None else message
        self.body = body or {}


class ServerTooOld(ReliafyError):
    """The server predates the tools API."""


def _origin(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}".lower()


def _version() -> str:
    try:
        from importlib.metadata import version

        return version("reliafy-client")
    except Exception:  # noqa: BLE001
        return "0.3.1"


class Client:
    """A connection to one Reliafy server as one user.

    ``token``: an API token (``rlf_…``, Settings > API access); defaults to
    ``RELIAFY_TOKEN``, then the token saved by ``reliafy login``.
    ``base_url``: defaults to ``RELIAFY_BASE_URL``, the saved one, then
    https://reliafy.com. A local server with sign-in off needs no token.
    """

    def __init__(self, token: str | None = None, base_url: str | None = None, timeout: float = 120.0):
        saved = {}
        if token is None or base_url is None:
            from reliafy import config as _config

            saved = _config.load()
        self.token = token if token is not None else (os.environ.get("RELIAFY_TOKEN") or saved.get("token"))
        # Where the token came from, for a 401's message (never the token itself).
        if token is not None:
            self.token_source = "the token passed to Client"
        elif os.environ.get("RELIAFY_TOKEN"):
            self.token_source = "the RELIAFY_TOKEN environment variable"
        elif saved.get("token"):
            from reliafy import config as _config

            self.token_source = f"the config file {_config.config_path()}"
        else:
            self.token_source = None
        self._saved_base = (saved.get("base_url") or "").rstrip("/") or None if saved.get("token") else None
        self.base_url = (base_url or os.environ.get("RELIAFY_BASE_URL") or saved.get("base_url")
                         or DEFAULT_BASE).rstrip("/")
        self.timeout = timeout
        self._spec: dict | None = None

    def __repr__(self) -> str:
        return f"<reliafy.Client {self.base_url}>"

    # ---- transport ---------------------------------------------------------------

    def _headers(self, extra: dict | None = None) -> dict:
        h = {"User-Agent": USER_AGENT.format(version=_version()), "Accept": "application/json"}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        h.update(extra or {})
        return h

    def request(self, method: str, path: str, payload: Any = None, *, data: Any = None,
                headers: dict | None = None, auth: bool = True, url: str | None = None) -> Any:
        """One HTTP request; JSON in (``payload``) or raw bytes / a file
        (``data``), JSON out. Raises :class:`ReliafyError`."""
        target = url or (self.base_url + path)
        hdrs = self._headers(headers) if auth else {"User-Agent": USER_AGENT.format(version=_version()),
                                                    **(headers or {})}
        if payload is not None:
            data = json.dumps(payload).encode()
            hdrs["Content-Type"] = "application/json"
        req = urllib.request.Request(target, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            answer: dict = {}
            try:
                answer = json.loads(exc.read())
                detail = answer.get("detail", exc.reason)
            except Exception:  # noqa: BLE001
                answer, detail = {}, exc.reason
            where = self._auth_context() if exc.code == 401 and auth else ""
            raise ReliafyError(f"Reliafy returned {exc.code}: {detail}{where}", exc.code, detail, answer) from None
        except urllib.error.URLError as exc:
            raise ReliafyError(f"Couldn't reach Reliafy at {target}: {exc.reason}") from None
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except ValueError:
            raise ReliafyError(f"Reliafy at {target} didn't answer with JSON (is the base URL right?).") from None

    def _auth_context(self) -> str:
        """For a 401: the server asked and where the token came from (never the token)."""
        if not self.token:
            return f" Server: {self.base_url}. No token was sent: run reliafy login, or set RELIAFY_TOKEN."
        source = getattr(self, "token_source", None) or "an unknown source"
        text = f" Server: {self.base_url}. Token from {source}."
        saved = getattr(self, "_saved_base", None)
        if source.startswith("the config file") and saved and saved != self.base_url:
            text += f" That token was saved for {saved}: run reliafy login for this server, or pass --token."
        return text

    def _tools_api(self, exc: ReliafyError) -> ReliafyError:
        """A 404/405 from a tools route: a server without the tools API, or a
        real "no such tool" from one that has it."""
        if exc.status in (404, 405) and exc.detail in ("Not Found", "Method Not Allowed", "Not found."):
            try:
                self.request("GET", "/api/v1/tools")
            except ReliafyError as probe:
                if probe.status in (404, 405):
                    return ServerTooOld(OLD_SERVER.format(version=_version()), probe.status, probe.detail)
        return exc

    # ---- the tools -----------------------------------------------------------

    def call(self, tool: str, action: str | None = None, /, wait: bool | float = False, **args) -> Any:
        """Call a tool action with its arguments (``None`` values are left
        out). ``action`` is the tool's action (or kind); omit it for a tool
        without actions. ``wait=True`` (or a number of seconds) polls a
        long-running result's ``job_id`` until it finishes."""
        args = {k: v for k, v in args.items() if v is not None}
        path = f"/api/v1/{urllib.parse.quote(tool)}" + (f"/{urllib.parse.quote(action)}" if action else "")
        try:
            out = self.request("POST", path, args)
        except ReliafyError as exc:
            raise self._tools_api(exc) from None
        if wait and isinstance(out, dict) and out.get("job_id") and out.get("status") not in _FINISHED:
            out = self.wait(out["job_id"], timeout=None if wait is True else float(wait))
        return out

    def wait(self, job_id: str, timeout: float | None = None, every: float = 2.0) -> dict:
        """Poll a job (``get`` kind ``job``) until it finishes."""
        deadline = None if timeout is None else time.monotonic() + timeout
        delay = 1.0
        while True:
            job = self.call("get", "job", id=job_id)
            if not isinstance(job, dict) or not job.get("job_id") or job.get("status") in _FINISHED:
                return job
            if deadline is not None and time.monotonic() >= deadline:
                return job
            time.sleep(delay)
            delay = min(delay * 1.5, every * 3)

    def tools(self) -> dict:
        """The tools and actions you may call (``GET /api/v1/tools``)."""
        try:
            return self.request("GET", "/api/v1/tools")
        except ReliafyError as exc:
            if exc.status in (404, 405):
                raise ServerTooOld(OLD_SERVER.format(version=_version()), exc.status, exc.detail) from None
            raise

    def spec(self, refresh: bool = False) -> dict:
        """The OpenAPI spec of what you may call (``GET /api/v1/openapi.json``)."""
        if self._spec is None or refresh:
            try:
                self._spec = self.request("GET", "/api/v1/openapi.json")
            except ReliafyError as exc:
                if exc.status in (404, 405):
                    raise ServerTooOld(OLD_SERVER.format(version=_version()), exc.status, exc.detail) from None
                raise
        return self._spec

    # ---- typed shortcuts for the common things -----------------------------------

    def list(self, kind: str, **args) -> dict:
        """``list`` kind (models, datasets, rbds, fleets, …)."""
        return self.call("list", kind, **args)

    def get(self, kind: str, id: str | None = None, **args) -> dict:
        """``get`` kind by id (model, dataset, rbd, job, upload, account, …)."""
        return self.call("get", kind, id=id, **args)

    def fit(self, data=None, *, distribution: str | None = None, censored=None, dataset_id: str | None = None,
            save_as: str | None = None, **args) -> dict:
        """Fit a life distribution to inline ``data`` (with ``censored`` flags:
        0 failed, 1 still running) or a saved ``dataset_id``. ``save_as``
        names and saves the model (``change model_fit``); without it nothing
        is saved."""
        if save_as:
            return self.call("change", "model_fit", name=save_as, data=data, distribution=distribution,
                             censored=censored, dataset_id=dataset_id, **args)
        return self.call("analyse", "fit", data=data, distribution=distribution,
                         censored=censored, dataset_id=dataset_id, **args)

    def reliability(self, model_id: str, times, **args) -> dict:
        """Reliability (and more) of a saved model at times."""
        return self.call("analyse", "reliability_at", model_id=model_id,
                         times=list(times) if isinstance(times, (list, tuple)) else [times], **args)

    def guide(self, topic: str | None = None) -> dict:
        return self.call("guide", topic=topic)

    def apply(self, operations: list, *, dry_run: bool | None = None, on_error: str | None = None,
              idempotency_key: str | None = None) -> dict:
        """Many Reliafy Maintenance changes in one call (``maintenance apply``):
        a list of ``{"do": "<area>.<action>", "args": {...}, "ref"?: "p",
        "confirm"?: "name"}`` run in order, checked first; ``"@p"`` in a later
        argument is op p's id. ``dry_run`` reports what would happen (the
        default when the batch deletes or has over 25 operations)."""
        return self.call("maintenance", "apply", operations=list(operations), dry_run=dry_run, on_error=on_error,
                         idempotency_key=idempotency_key)

    # ---- missions on a position (Reliafy Maintenance) -------------------------

    def save_mission(self, position_id: str, *, name: str | None = None, ref: str | None = None,
                     phases: list | None = None, length: float | None = None, length_unit: str | None = None,
                     clock: str | None = None, label: str | None = None, **more) -> dict:
        """Make a mission on a position, or change the one with this ``ref``
        (or, with no ref, this name): a re-run doesn't make a second.
        ``phases``: ``[{"name": "Take-off", "duration": 0.2}, ...]`` in
        ``length_unit``; ``clock`` "operating" (``label`` e.g. "flight hours")
        or "calendar". ``more``: rbd_id, link_id, tree, start, calendar,
        starting_state (``maintenance models.link`` with ``mission``)."""
        spec = {"name": name, "ref": ref, "phases": phases, "length": length, "length_unit": length_unit,
                "clock": clock, "label": label, **more}
        return self.call("maintenance", "models.link", position_id=position_id,
                         mission={k: v for k, v in spec.items() if v is not None})

    def missions(self, position_id: str) -> dict:
        """A position's missions (``maintenance get.position`` with ``missions`` true)."""
        return self.call("maintenance", "get.position", id=position_id, missions=True)

    def mission_answers(self, rbd_id: str, mission_id: str = "mission") -> dict:
        """A mission's chance of completing, phase by phase, and its two
        answers with their summary (``analyse rbd_mission``, answers true)."""
        return self.call("analyse", "rbd_mission", rbd_id=rbd_id, mission_id=mission_id, answers=True)

    # ---- files (REST only: MCP can't carry bytes) -----------------------------

    def upload_file(self, path: str, purpose: str) -> dict:
        """Send a file to Reliafy without reading it into memory: ``change
        upload_create``, then the file streamed to the single-use link. Returns the
        upload (``upload_id``…), ready to import. ``purpose``: dataset,
        excel, rbd_import, outage_log or document (a PDF)."""
        size = os.path.getsize(path)
        link = self.call("change", "upload_create", purpose=purpose, filename=os.path.basename(path), size_bytes=size)
        last: ReliafyError | None = None
        urls = [u for u in (link["url"], link.get("url_fallback")) if u]
        # The links are only used when one of them is on this server (its fast
        # direct address, then the public one); a server that names another
        # host (a self-hosted install without PUBLIC_BASE_URL) gets the file at
        # the same path on the address this client talks to, never elsewhere.
        if _origin(self.base_url) not in {_origin(u) for u in urls}:
            parts = urllib.parse.urlsplit(link["url"])
            urls = [f"{self.base_url}{parts.path}?{parts.query}"]
        for url in urls:
            if not url:
                continue
            try:
                with open(path, "rb") as fh:
                    self.request("PUT", "", data=fh, url=url, auth=False, headers={
                        "Content-Type": "application/octet-stream", "Content-Length": str(size)})
                return {"upload_id": link["upload_id"], "filename": os.path.basename(path), "size_bytes": size}
            except ReliafyError as exc:
                last = exc
                if exc.status is not None:  # the server answered: retrying elsewhere won't help
                    break
        raise last or ReliafyError("The upload failed.")

    def upload_dataset(self, path: str, name: str | None = None, sheet: str | None = None, **args) -> dict:
        """Upload a CSV or .xlsx file as a dataset."""
        up = self.upload_file(path, "dataset")
        return self.call("change", "dataset_upload", upload_id=up["upload_id"],
                         name=name or os.path.splitext(os.path.basename(path))[0], sheet=sheet, **args)

    def upload_notation(self, text: str, name: str, unit: str, **args) -> dict:
        """Save lives typed as text in SurPyval's notation (``"120, 310, [400, 450], 1000+"``; one
        ``"P1: 120, 310, 1000+"`` history per line for repairable data) as a dataset. ``read_as`` in the
        answer says what was read."""
        return self.call("change", "dataset_upload", notation=text, name=name, unit=unit,
                         **{k: v for k, v in args.items() if v is not None})

    def add_measurements(self, dataset_id: str, path: str, sheet: str | None = None, **args) -> dict:
        """Add a CSV or .xlsx file of readings (unit id, age since new, value)
        to a dataset as its measurements, or replace them (``change
        dataset_add_measurements``)."""
        up = self.upload_file(path, "dataset")
        return self.call("change", "dataset_add_measurements", dataset_id=dataset_id, upload_id=up["upload_id"],
                         sheet=sheet, **args)

    def import_rbd(self, path: str, **args) -> dict:
        """Import a diagram file (BlockSim .rsgz/.rsr, Open-PSA .xml, Galileo
        .dft, RePyability .json) as RBDs."""
        up = self.upload_file(path, "rbd_import")
        return self.call("change", "import_rbd", upload_id=up["upload_id"], **args)

    def import_excel(self, path: str, **args) -> dict:
        """Import an .xlsx workbook (a data sheet, an RCM/FMEA worksheet or
        Reliafy's RBD template): see the uploads guide for the arguments. An
        RCM worksheet needs ``target="rcm", position_id=…``."""
        up = self.upload_file(path, "excel")
        return self.call("change", "import_excel", upload_id=up["upload_id"], **args)

    def import_rcm(self, path: str, position_id: str, **args) -> dict:
        """Add an RCM / FMEA worksheet or a task plan (CSV or .xlsx, one row
        per failure mode) to a maintenance position's RCM (``change
        import_rcm``). ``dry_run=True`` previews it. Only adds."""
        up = self.upload_file(path, "excel")
        return self.call("change", "import_rcm", upload_id=up["upload_id"], position_id=position_id, **args)

    def add_photo(self, path: str, target_id: str, caption: str | None = None) -> dict:
        """Add a photo (JPEG, PNG, HEIC, …) to a maintenance position, item,
        location or work order, streamed from disk. Reliafy Maintenance only."""
        size = os.path.getsize(path)
        query = urllib.parse.urlencode({"target_id": target_id, **({"caption": caption} if caption else {})})
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        with open(path, "rb") as fh:
            try:
                return self.request("POST", f"/api/v1/maintenance/photos?{query}", data=fh, headers={
                    "Content-Type": ctype, "Content-Length": str(size)})
            except ReliafyError as exc:
                raise self._tools_api(exc) from None

    def add_document(self, path: str, target_id: str | None = None, *, position_class: str | None = None,
                     title: str | None = None, kind: str | None = None) -> dict:
        """Keep a PDF (at most 20 MB) on a maintenance item, position or work
        order (``target_id``) or a position class, streamed from disk. ``kind``:
        manual, datasheet, invoice, drawing, certificate or other. Reliafy
        Maintenance only."""
        up = self.upload_file(path, "document")
        return self.call("maintenance", "attachments.add_document", upload_id=up["upload_id"], target_id=target_id,
                         position_class=position_class, title=title, kind=kind)

    def download_document(self, document_id: str, path: str | None = None) -> str:
        """Save a PDF kept in Reliafy Maintenance to ``path`` (default: its own
        file name, in the current folder). Returns the path written."""
        doc = self.call("maintenance", "get.document", id=document_id)
        url = doc.get("download_url")
        if not url:
            raise ReliafyError("That document is a link, not a stored PDF: open its url instead.")
        if _origin(url) != _origin(self.base_url):  # only ever from the server this client talks to
            parts = urllib.parse.urlsplit(url)
            url = f"{self.base_url}{parts.path}?{parts.query}"
        target = path or os.path.basename(doc.get("file_name") or f"{document_id}.pdf")
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT.format(version=_version())})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp, open(target, "wb") as out:
                while True:
                    chunk = resp.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
        except urllib.error.HTTPError as exc:
            raise ReliafyError(f"Reliafy returned {exc.code} for the document.", exc.code) from None
        except urllib.error.URLError as exc:
            raise ReliafyError(f"Couldn't reach Reliafy at {url.split('?')[0]}: {exc.reason}") from None
        return target

    # ---- field reports (Reliafy Maintenance) --------------------------------

    _CAPTURES = "/api/v1/maintenance/captures"
    _MEDIA_KINDS = {".jpg": "photo", ".jpeg": "photo", ".png": "photo", ".webp": "photo", ".heic": "photo",
                    ".heif": "photo", ".m4a": "audio", ".mp4": "audio", ".aac": "audio", ".mp3": "audio",
                    ".wav": "audio", ".ogg": "audio", ".oga": "audio", ".opus": "audio", ".webm": "audio",
                    ".3gp": "audio", ".pdf": "file"}

    def _capture_call(self, method: str, path: str = "", payload: Any = None, **kw) -> Any:
        try:
            return self.request(method, self._CAPTURES + path, payload, **kw)
        except ReliafyError as exc:
            if exc.status == 409:
                raise
            raise self._tools_api(exc) from None

    def captures(self, status: str | None = None, mine: bool = False, about_id: str | None = None,
                 limit: int | None = None) -> dict:
        """Field reports, newest first. ``status``: new, parsed or done."""
        query = {k: v for k, v in (("status", status), ("mine", "true" if mine else None),
                                   ("about_id", about_id), ("limit", limit)) if v}
        return self._capture_call("GET", "?" + urllib.parse.urlencode(query) if query else "")

    def capture(self, capture_id: str) -> dict:
        """One field report: its notes, what it is about and its attachments."""
        return self._capture_call("GET", f"/{capture_id}")

    def new_capture(self, notes: str = "", files: Iterable[str] = (), *, about: Iterable[str] = (),
                    taken_at: str | None = None, location: dict | None = None,
                    capture_id: str | None = None) -> dict:
        """Make a field report: notes, and photos, sound recordings or PDFs
        from disk (the kind is read from each file's extension). ``about``:
        ids of the positions, locations, items or work orders it is about.
        Pass the same ``capture_id`` (a UUID) to carry on a report that was
        interrupted: nothing is sent twice."""
        import uuid
        from datetime import datetime

        files = list(files)
        capture_id = capture_id or uuid.uuid4().hex
        body = {"notes": notes, "about": list(about), "location": location, "media_expected": len(files),
                "taken_at": taken_at or datetime.now().astimezone().isoformat(timespec="seconds")}
        self._capture_call("PUT", f"/{capture_id}", body)
        for path in files:
            self.add_capture_media(capture_id, path)
        return self.capture(capture_id)

    def add_capture_media(self, capture_id: str, path: str, kind: str | None = None, *,
                          media_id: str | None = None, caption: str | None = None,
                          duration_s: float | None = None) -> dict:
        """Send one photo, sound recording or PDF to a field report, in pieces,
        carrying on from wherever the server got to. The attachment's id is
        made from the report and the file's contents, so sending the same file
        to the same report again adds nothing."""
        import hashlib

        kind = kind or self._MEDIA_KINDS.get(os.path.splitext(path)[1].lower())
        if kind is None:
            raise ReliafyError(f"Can't tell what {os.path.basename(path)} is: pass kind='photo', 'audio' or 'file'.")
        digest, size = hashlib.sha256(), os.path.getsize(path)
        with open(path, "rb") as fh:
            for block in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(block)
        sha = digest.hexdigest()
        media_id = media_id or hashlib.sha256(f"{capture_id}:{sha}".encode()).hexdigest()[:32]
        declared = {"kind": kind, "size": size, "sha256": sha, "name": os.path.basename(path),
                    "mime": mimetypes.guess_type(path)[0] or "", "caption": caption, "duration_s": duration_s}
        where = f"/{capture_id}/media/{media_id}"
        state = self._capture_call("POST", where, declared)
        with open(path, "rb") as fh:
            restarts = 0
            while not state.get("complete"):
                step = int(state.get("chunk_bytes") or 4 * 1024 * 1024)
                at = int(state.get("received") or 0)
                fh.seek(at)
                try:
                    state = {**state, **self._capture_call(
                        "PUT", f"{where}?offset={at}", data=fh.read(step),
                        headers={"Content-Type": "application/octet-stream"})}
                except ReliafyError as exc:
                    if exc.status != 409 or restarts >= 3:
                        raise
                    restarts += 1  # the server is somewhere else: ask where, and carry on from there
                    state = {**state, **self._capture_call("POST", where, declared)}
        return state.get("media") or state

    def set_capture_status(self, capture_id: str, status: str, note: str | None = None) -> dict:
        """Mark a field report new, parsed or done."""
        return self._capture_call("POST", f"/{capture_id}/status", {"status": status, "note": note or ""})

    def keep_capture(self, capture_id: str, keep: bool = True) -> dict:
        """Pin a field report so its content isn't deleted (or unpin it)."""
        return self._capture_call("POST", f"/{capture_id}/keep", {"keep": keep})

    def delete_capture(self, capture_id: str) -> dict:
        """Delete a field report's content now."""
        return self._capture_call("DELETE", f"/{capture_id}")

    def download_capture_media(self, capture_id: str, media_id: str, path: str) -> str:
        """Save one of a field report's attachments to ``path``."""
        req = urllib.request.Request(f"{self.base_url}{self._CAPTURES}/{capture_id}/media/{media_id}",
                                     headers=self._headers({"Accept": "*/*"}))
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp, open(path, "wb") as out:
                for block in iter(lambda: resp.read(1024 * 1024), b""):
                    out.write(block)
        except urllib.error.HTTPError as exc:
            raise ReliafyError(f"Reliafy returned {exc.code} for the attachment.", exc.code) from None
        except urllib.error.URLError as exc:
            raise ReliafyError(f"Couldn't reach Reliafy: {exc.reason}") from None
        return path

    # ---- ingest (the ingest scope) -----------------------------------------

    def _ingest(self, path: str, rows=None, csv: str | None = None, file: str | None = None, key: str = "rows"):
        if file is not None:
            size = os.path.getsize(file)
            with open(file, "rb") as fh:
                return self.request("POST", path, data=fh, headers={
                    "Content-Type": "text/csv", "Content-Length": str(size)})
        if csv is not None:
            return self.request("POST", path, data=csv.encode(), headers={"Content-Type": "text/csv"})
        return self.request("POST", path, {key: list(rows or [])})

    def push_usage(self, fleet_id: str, rows: Iterable[dict] | None = None, *, csv: str | None = None,
                   file: str | None = None) -> dict:
        """Update a fleet's items' current use (and optional rate): rows of
        ``{name (or id), current_use, rate?}``, CSV text or a CSV file."""
        return self._ingest(f"/api/ingest/fleets/{urllib.parse.quote(fleet_id)}/usage", rows, csv, file, "items")

    def push_readings(self, rows: Iterable[dict] | None = None, *, csv: str | None = None,
                      file: str | None = None) -> dict:
        """Readings for Reliafy Maintenance's measurement points: rows of
        ``{tag, value, time?}``, CSV text or a CSV file."""
        return self._ingest("/api/ingest/maintenance/readings", rows, csv, file, "readings")

    def push_history(self, rows: Iterable[dict] | None = None, *, csv: str | None = None, file: str | None = None,
                     profile: str | dict | None = None, dry_run: bool = False) -> dict:
        """History for Reliafy Maintenance from another system: rows of ``{position, external_id,
        item?, serial?, fitted, removed?, failed?, failure_mode?}``, CSV text or a CSV file. Each
        needs its ``external_id`` (the item's own id there): a row sent again adds nothing, so a
        batch can be sent twice. ``profile``: a mapping saved in the app, by name, for a file with
        its own headings and codes. All of it goes in or none: a refusal's ``body["problems"]``
        lists what's wrong by row. ``dry_run`` only says what would be made."""
        path = "/api/ingest/maintenance/history"
        if file is None and csv is None:
            return self.request("POST", path, {"rows": list(rows or []), "dry_run": dry_run,
                                               **({"profile": profile} if profile else {})})
        asked = {"dry_run": "true"} if dry_run else {}
        if profile:
            asked["profile"] = profile if isinstance(profile, str) else json.dumps(profile)
        return self._ingest(path + (f"?{urllib.parse.urlencode(asked)}" if asked else ""), None, csv, file)

    def push_snapshot(self, snapshot: dict | None = None, *, file: str | None = None,
                      snapshots: Iterable[dict] | None = None) -> dict:
        """Snapshots for a signal channel (Reliafy Maintenance): one snapshot ``{tag, time, axes,
        sample_rate, ...}`` (a dict, or a JSON file), or ``snapshots=[...]`` (up to 20). The same
        channel and time again is reported as a duplicate. The format: docs/signal-snapshots.md."""
        path = "/api/ingest/maintenance/snapshots"
        if file is not None:
            size = os.path.getsize(file)
            with open(file, "rb") as fh:
                return self.request("POST", path, data=fh, headers={
                    "Content-Type": "application/json", "Content-Length": str(size)})
        if snapshots is not None:
            return self.request("POST", path, {"snapshots": list(snapshots)})
        return self.request("POST", path, dict(snapshot or {}))

    def push_measurements(self, fleet_id: str, rows: Iterable[dict] | None = None, *, csv: str | None = None,
                          file: str | None = None) -> dict:
        """Degradation readings ``{item, time, value}`` for a tracked fleet."""
        return self._ingest(f"/api/ingest/tracking/{urllib.parse.quote(fleet_id)}/measurements",
                            rows, csv, file, "measurements")

    def push_lives(self, dataset_id: str, rows: Iterable[dict] | None = None, *, csv: str | None = None,
                   file: str | None = None, refit: bool = True) -> dict:
        """Append life-data rows to a dataset (and refit its models)."""
        path = f"/api/ingest/datasets/{urllib.parse.quote(dataset_id)}/lives" + ("" if refit else "?refit=false")
        return self._ingest(path, rows, csv, file, "rows")

