"""Maintenance: documents, photos and coordinates."""

from __future__ import annotations

from backend import config
from backend.maintenance.store import new_id
from backend.maintenance.core.dates_costs import DOCUMENT_KINDS, MAX_BASIS_DOCUMENTS, MAX_DOCUMENTS, _url
from backend.maintenance.core.errors import Invalid, LimitReached, NotFound, work_management_on
from backend.maintenance.core.helpers import _text
from backend.maintenance.core.limits import SHORT_TEXT
from backend.maintenance.projectors.records import class_id
from backend.maintenance.core import dates_costs as _dates_costs
from backend.maintenance.core import limits as _limits


class DocumentOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: documents, photos and coordinates."""

    # ---- documents: links to manuals, datasheets, invoices -----------------------------

    def _document_target(self, target_id=None, position_class=None) -> tuple[dict, str]:
        """What a document is for, as the event names it, and its node's id."""
        if bool(target_id) == bool(position_class):
            raise Invalid("Say what the document is for: an item, position, work order or function (target_id), or a "
                          "class of position (position_class).")
        if position_class:
            name = self._class_name(position_class)
            return {"class_name": name}, class_id(self.org, name)
        node = self.s.node(self.org, str(target_id))
        if node is None or node["label"] not in ("Item", "Position", "Function", "WorkOrder"):
            raise NotFound(target_id)
        if node["label"] == "WorkOrder":  # a certificate, a report; on a closed one too, as they often come days later
            self._need_work_management()
        if node["label"] == "Function":  # the working behind its performance standard, as a PDF
            self._live_function(node["id"])
            if len(self.documents_of(node["id"])) >= MAX_BASIS_DOCUMENTS:
                raise LimitReached(f"At most {MAX_BASIS_DOCUMENTS} documents on one function. Remove one first.")
        return {"target_id": node["id"]}, node["id"]

    def _document_place(self, node_id: str) -> str:
        """What a document would go on, for a refusal."""
        node = self.s.node(self.org, node_id) or {}
        return "work order" if node.get("label") == "WorkOrder" else "item, position or class"

    def add_document(self, url, title="", kind="other", target_id=None, position_class=None) -> dict:
        """A link to a document (a manual, datasheet, invoice, drawing, certificate) on an
        item, a position, a work order, or a class of position. Only http(s) links."""
        from urllib.parse import urlsplit

        ref, node_id = self._document_target(target_id, position_class)
        url = _url(url)
        if kind not in DOCUMENT_KINDS:
            raise Invalid(f"The kind is one of {', '.join(DOCUMENT_KINDS)}.")
        parts = urlsplit(url)
        title = _text(title, "title") or (parts.path.rstrip("/").rsplit("/", 1)[-1] or parts.hostname)[:SHORT_TEXT]
        if len(self.documents_of(node_id)) >= _dates_costs.MAX_DOCUMENTS_EACH:
            raise LimitReached(f"At most {_dates_costs.MAX_DOCUMENTS_EACH} documents on one {self._document_place(node_id)}.")
        if self.limited and sum(1 for d in self.s.nodes(self.org, "Document") if not d.get("removed")) >= MAX_DOCUMENTS:
            raise LimitReached(f"This maintenance workspace can hold at most {MAX_DOCUMENTS:,} documents.")
        did = new_id()
        self._emit("document.added", {"id": did, **ref, "title": title, "url": url, "kind": kind,
                                      "on": self.today()})
        return self.document(did)

    def check_stored_document(self, size: int, kind="other", target_id=None, position_class=None) -> tuple[dict, str]:
        """Before a PDF's bytes are stored: what it's for (as for a link), its
        kind, and room for it in the workspace (MAX_STORED_DOCUMENTS of them,
        STORED_DOCUMENT_BYTES in all). Returns what add_stored_document needs."""
        ref, node_id = self._document_target(target_id, position_class)
        if kind not in DOCUMENT_KINDS:
            raise Invalid(f"The kind is one of {', '.join(DOCUMENT_KINDS)}.")
        if len(self.documents_of(node_id)) >= _dates_costs.MAX_DOCUMENTS_EACH:
            raise LimitReached(f"At most {_dates_costs.MAX_DOCUMENTS_EACH} documents on one {self._document_place(node_id)}.")
        if self.limited:
            kept = [d for d in self.s.nodes(self.org, "Document") if not d.get("removed")]
            if len(kept) >= MAX_DOCUMENTS:
                raise LimitReached(f"This maintenance workspace can hold at most {MAX_DOCUMENTS:,} documents.")
            stored = [d for d in kept if d.get("stored")]
            if len(stored) >= _dates_costs.MAX_STORED_DOCUMENTS:
                raise LimitReached(f"This maintenance workspace can keep at most {_dates_costs.MAX_STORED_DOCUMENTS:,} PDFs. "
                                   "Remove some you no longer need, or add a link (a web address) instead.")
            used = sum(d.get("size") or 0 for d in stored)
            if used + size > config.MAINTENANCE_DOCUMENT_BYTES:
                room = max(0, config.MAINTENANCE_DOCUMENT_BYTES - used) / 1048576
                raise LimitReached(
                    f"This maintenance workspace keeps at most {config.MAINTENANCE_DOCUMENT_BYTES / 1048576:.0f} MB "
                    f"of PDFs and has {room:.1f} MB left. Remove PDFs you no longer need, or add a link (a web "
                    "address) instead.")
        return ref, node_id

    def add_stored_document(self, document_id: str, file_name: str, size: int, sha256: str, title="",
                            kind="other", target_id=None, position_class=None) -> dict:
        """Record a PDF whose bytes are already stored (see documents.py) on an
        item, a position, a work order or a class of position."""
        ref, _ = self.check_stored_document(size, kind, target_id, position_class)
        name = file_name[:-4] if file_name.lower().endswith(".pdf") else file_name
        title = _text(title, "title") or name[:SHORT_TEXT]
        self._emit("document.uploaded", {"id": document_id, **ref, "title": title, "kind": kind,
                                         "file_name": file_name, "size": int(size), "sha256": sha256,
                                         "on": self.today()})
        return self.document(document_id)

    def remove_document(self, document_id: str) -> dict:
        if self._get(document_id, "Document").get("removed"):
            raise Invalid("That document was already removed.")
        self._emit("document.removed", {"id": document_id, "on": self.today(), **self._on_a_job(document_id)})
        return {"removed": document_id}

    def _on_a_job(self, document_id: str) -> dict:
        """The work order a document is on, for that job's history: its own event names only the document."""
        of = self.s.out(self.org, document_id, "OF")
        return {"target_id": of[0]["id"]} if of and of[0]["label"] == "WorkOrder" else {}

    def update_document(self, document_id: str, title=None, kind=None) -> dict:
        """Change a document's title or kind (what it is: manual, datasheet, ...)."""
        d = self._get(document_id, "Document")
        if d.get("removed"):
            raise Invalid("That document was removed.")
        changes = {}
        if title is not None:
            changes["title"] = _text(title, "title", required=True)
        if kind is not None:
            if kind not in DOCUMENT_KINDS:
                raise Invalid(f"The kind is one of {', '.join(DOCUMENT_KINDS)}.")
            changes["kind"] = kind
        changes = {k: v for k, v in changes.items() if v != d.get(k)}
        if changes:
            self._emit("document.updated", {"id": document_id, "changes": changes, "on": self.today(),
                                            **self._on_a_job(document_id)})
        return self.document(document_id)

    def restore_document(self, document_id: str) -> dict:
        """Put a removed document link back. A removed PDF's bytes are gone: add it again."""
        d = self._get(document_id, "Document")
        self._not_retired(d, "removed")
        if d.get("stored"):
            raise Invalid("That PDF was deleted when the document was removed: add it again (change upload_create, "
                          "then add_document with its upload_id).")
        of = self.s.out(self.org, document_id, "OF")
        if of and (of[0].get("removed") or of[0].get("retired")):
            raise Invalid("What the document was on is no longer in use: restore that first.")
        self._emit("document.restored", {"id": document_id, "on": self.today(), **self._on_a_job(document_id)})
        return self.document(document_id)

    _DOCUMENT_FIELDS = ("id", "title", "url", "kind", "added_on")
    _STORED_FIELDS = ("file_name", "size")

    def _document_view(self, d: dict, fields: tuple) -> dict:
        out = {k: d.get(k) for k in fields} | {"stored": bool(d.get("stored"))}
        if d.get("stored"):
            out |= {k: d.get(k) for k in self._STORED_FIELDS} | {"content_type": "application/pdf"}
        return out

    def document(self, document_id: str) -> dict:
        d = self._get(document_id, "Document")
        of = [n for n in self.s.out(self.org, document_id, "OF")
              if n["label"] != "WorkOrder" or work_management_on(self)]  # off: hidden, as a photo's is
        return self._document_view(d, (*self._DOCUMENT_FIELDS, "removed")) | {
            "of": of and {"id": of[0]["id"], "kind": of[0]["label"],
                          "name": of[0].get("name") or of[0].get("text") or of[0].get("title")},
        }

    def stored_document(self, document_id: str) -> dict:
        """A PDF kept in this workspace that hasn't been removed (NotFound otherwise)."""
        d = self.s.node(self.org, str(document_id or ""), "Document")
        if d is None or d.get("removed") or not d.get("stored"):
            raise NotFound(document_id)
        return d

    def documents_of(self, node_id: str) -> list[dict]:
        found = [d for d in self.s.inn(self.org, node_id, "OF") if d["label"] == "Document" and not d.get("removed")]
        found.sort(key=lambda d: (DOCUMENT_KINDS.index(d["kind"]), d["title"].lower(), d["id"]))
        return [self._document_view(d, self._DOCUMENT_FIELDS) for d in found]

    # ---- photos and coordinates ------------------------------------------------------

    def photo_target(self, node_id: str) -> dict:
        """A node photos can show: a position, location, item, work order or failure report."""
        node = self.s.node(self.org, node_id)
        if node is None or node["label"] not in self.PHOTO_KINDS:
            raise NotFound(node_id)
        if node["label"] == "WorkOrder":
            self._need_work_management()
        return node

    def add_photo(self, photo_id: str, target_id: str, cleaned: dict, caption="", via="app") -> dict:
        """Record a photo whose bytes are already stored (see photos.py)."""
        self.photo_target(target_id)
        self.check_photo_quota()
        self._emit("photo.added", {
            "id": photo_id, "target_id": target_id, "caption": _text(caption, "caption"),
            "taken_on": cleaned.get("taken_on"), "width": cleaned.get("width"),
            "height": cleaned.get("height"), "via": via, "on": self.today(),
        })
        return self.photo(photo_id)

    def check_photo_quota(self) -> None:
        """Refuse another photo when the workspace already holds MAX_PHOTOS."""
        if self.limited:
            kept = sum(1 for p in self.s.nodes(self.org, "Photo") if not p.get("removed"))
            if kept >= _limits.MAX_PHOTOS:
                raise LimitReached(f"This maintenance workspace can hold at most {_limits.MAX_PHOTOS:,} photos. "
                                   "Remove some first.")

    PHOTO_KINDS = ("Position", "Location", "Item", "WorkOrder", "FailureReport", "Capture")

    def photo_targets(self, photo_id: str) -> list[dict]:
        """Every place a photo shows: positions, then locations, items, work orders
        and failure reports, each by name (a report's: its title; a request's: its number)."""
        found = [{"id": n["id"], "kind": n["label"],
                  "name": f"Request {n['number']}" if n["label"] == "Capture" else n.get("name") or n.get("title")}
                 for n in self.s.out(self.org, photo_id, "OF") if n["label"] in self.PHOTO_KINDS
                 and (n["label"] != "WorkOrder" or work_management_on(self))]  # off: hidden
        found.sort(key=lambda t: (self.PHOTO_KINDS.index(t["kind"]), (t["name"] or "").lower(), t["id"]))
        return found

    def photo(self, photo_id: str) -> dict:
        p = self._get(photo_id, "Photo")
        on = self.photo_targets(photo_id)
        return {k: p.get(k) for k in ("id", "caption", "taken_on", "uploaded_on", "width", "height", "removed")} | {
            "of": on[0] if on else [], "on": on,
        }

    def photos_of(self, node_id: str) -> list[dict]:
        """A node's photos; also_on: the other places each one shows."""
        found = [p for p in self.s.inn(self.org, node_id, "OF") if p["label"] == "Photo" and not p.get("removed")]
        found.sort(key=lambda p: (p.get("taken_on") or p["uploaded_on"], p["id"]))
        return [{k: p.get(k) for k in ("id", "caption", "taken_on", "uploaded_on", "width", "height")}
                | {"also_on": [t for t in self.photo_targets(p["id"]) if t["id"] != node_id]}
                for p in found]

    def _live_photo(self, photo_id: str) -> dict:
        p = self._get(photo_id, "Photo")
        if p.get("removed"):
            raise Invalid("That photo was removed.")
        return p

    def link_photo(self, photo_id: str, target_id: str) -> dict:
        """Show a photo on one more position, location, item or work order. It
        stays where it already is; linking it again changes nothing."""
        self._live_photo(photo_id)
        self.photo_target(target_id)
        if self.s.edge(self.org, "OF", photo_id, target_id) is None:
            self._emit("photo.linked", {"id": photo_id, "target_id": target_id, "on": self.today()})
        return self.photo(photo_id)

    def unlink_photo(self, photo_id: str, target_id: str) -> dict:
        """Take a photo off one of the places it shows. Its last place can't
        be: remove the photo, or move it, instead."""
        self._live_photo(photo_id)
        on = self.photo_targets(photo_id)
        if target_id not in {t["id"] for t in on}:
            raise Invalid("That photo isn't on that.")
        if len(on) == 1:
            raise Invalid("That's the only place the photo shows. Move it somewhere else, or remove the photo.")
        self._emit("photo.unlinked", {"id": photo_id, "target_id": target_id, "on": self.today()})
        return self.photo(photo_id)

    def move_photo(self, photo_id: str, target_id: str, from_id: str | None = None) -> dict:
        """Move a photo to target_id: off from_id, or, without one, off every
        other place it shows. (A link to the new place, then unlinks.)"""
        self._live_photo(photo_id)
        self.photo_target(target_id)
        on = {t["id"] for t in self.photo_targets(photo_id)}
        if from_id is not None and from_id not in on:
            raise Invalid("That photo isn't on what it's being moved from.")
        if self.s.edge(self.org, "OF", photo_id, target_id) is None:
            self._emit("photo.linked", {"id": photo_id, "target_id": target_id, "on": self.today()})
        for old in sorted(on if from_id is None else {from_id}):
            if old != target_id:
                self._emit("photo.unlinked", {"id": photo_id, "target_id": old, "on": self.today()})
        return self.photo(photo_id)

    def remove_photo(self, photo_id: str) -> None:
        if self._get(photo_id, "Photo").get("removed"):
            raise Invalid("That photo was already removed.")
        self._emit("photo.removed", {"id": photo_id})

    def update_photo(self, photo_id: str, caption=None) -> dict:
        """Change a photo's caption ('' clears it)."""
        p = self._live_photo(photo_id)
        if caption is not None:
            text = _text(caption, "caption")
            if text != (p.get("caption") or ""):
                self._emit("photo.updated", {"id": photo_id, "changes": {"caption": text}, "on": self.today()})
        return self.photo(photo_id)

    def set_coordinates(self, node_id: str, lat, lon, source="manual") -> dict:
        """Where a position, item or location is, as latitude and longitude. For a
        work order, the coordinates go on its position."""
        node = self.photo_target(node_id)
        if node["label"] == "WorkOrder":
            node = self.s.out(self.org, node_id, "ON")[0]
        try:
            lat, lon = float(lat), float(lon)
        except (TypeError, ValueError):
            raise Invalid("Latitude and longitude must be numbers.")
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise Invalid("Latitude is -90 to 90 and longitude -180 to 180.")
        if source not in ("manual", "photo"):
            raise Invalid("The source is manual or photo.")
        self._emit("coordinates.set", {"node_id": node["id"], "lat": round(lat, 6), "lon": round(lon, 6),
                                       "source": source, "on": self.today()})
        node = self.s.node(self.org, node["id"])
        return {"id": node["id"], "kind": node["label"], "name": node.get("name") or node.get("title"),
                "coordinates": node["coordinates"]}

    def clear_coordinates(self, node_id: str) -> dict:
        """Take a position's, item's or location's coordinates off (a work order's: its
        position's). Nothing to clear: nothing changes."""
        node = self.photo_target(node_id)
        if node["label"] == "WorkOrder":
            node = self.s.out(self.org, node_id, "ON")[0]
        if node.get("coordinates"):
            self._emit("coordinates.cleared", {"node_id": node["id"], "on": self.today()})
        node = self.s.node(self.org, node["id"])
        return {"id": node["id"], "kind": node["label"], "name": node.get("name") or node.get("title"),
                "coordinates": node.get("coordinates")}
