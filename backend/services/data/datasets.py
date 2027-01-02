"""Dataset persistence: store uploaded CSVs (in MongoDB) and read them back.

A dataset is one document holding one table (``data``) and, when the user
adds them, its measurements (``measurements``: readings on the same units at
ages since new, as a second CSV in the same document). The two are linked by
unit id inside the dataset; a dataset never points at another. See
docs/datasets.md for the shape, the limits and why.

This module is the store itself: create or reuse, get, list, rename, delete,
the reading saved with a dataset, and what depends on one."""

from __future__ import annotations

import uuid

import pandas as pd

from backend.optional import noted
from backend import storage
from backend.services import access
from backend.db import from_doc, to_doc
from backend.fitting import FitError
from backend.fitting import read_dataframe
from backend.schema import Dataset, Model
from backend.services.access import list_query as _list_query
from backend.services.data import tables as _tables
from backend.services.data.parsing import apply_generic_header, check_size
from backend.services.data.tags import _TAG_CACHE, _tag_key


def create_dataset(db, name: str, file_bytes: bytes, owner_id: str, no_header: bool = False) -> Dataset:
    """Persist a CSV (content-addressed) and return the Dataset.

    For data the app saves alongside a model (the model keeps its own
    mapping): identical data the owner already has comes back as it is,
    whatever its name, so saving several models from the same rows keeps one
    dataset. A dataset the user names (an upload, a paste, the API) goes
    through :func:`create_or_reuse`, which never drops their name or reading.
    ``no_header`` treats the file as having no header row: generic ``col N``
    names are added so the first data row isn't lost.
    """
    check_size(file_bytes)
    if no_header:
        file_bytes = apply_generic_header(file_bytes)
    existing = db.datasets.find_one({"checksum": storage.checksum(file_bytes), "owner_id": owner_id})
    if existing is not None:
        return from_doc(Dataset, existing)
    return _insert(db, name, file_bytes, owner_id, None)


def _same_name(a: str | None, b: str | None) -> bool:
    return (a or "").strip().lower() == (b or "").strip().lower()


def _without_guess(reading: dict | None) -> dict:
    return {k: v for k, v in (reading or {}).items() if k != "guessed"}


def find_reusable(db, owner_id: str, digest: str, name: str, reading: dict | None = None,
                  keep_reading: bool = False) -> dict | None:
    """The owner's saved dataset an upload of these exact rows may reuse, or
    None (a new dataset is made). Reused only when nothing the user chose
    would be dropped: the same name (case aside), and either no reading
    given, a guess while the saved one has its own (``keep_reading``), no
    saved reading yet, or the very same reading. The same rows under another
    name or read another way are a dataset of their own: an old dataset's
    name or reading never stands in for the user's."""
    docs = [d for d in db.datasets.find({"checksum": digest, "owner_id": owner_id}) if _same_name(d.get("name"), name)]
    if not docs:
        return None
    want = None
    if reading is not None:
        try:
            want = _without_guess(_checked_reading(reading, docs[0].get("columns") or []))
        except Exception:  # noqa: BLE001 - a reading that doesn't fit is refused when the dataset is made
            noted("services.data.datasets.find_reusable")
            return None
    for doc in docs:
        saved = doc.get("reading")
        if want is None or not saved or (keep_reading and saved) or _without_guess(saved) == want:
            return doc
    return None


def create_or_reuse(db, name: str, file_bytes: bytes, owner_id: str,
                    no_header: bool = False, reading: dict | None = None,
                    keep_reading: bool = False) -> tuple[Dataset, bool]:
    """Save a dataset the user named, also saying whether it was reused
    (``True``: the user already had these rows under this name and reading,
    so that dataset came back; see :func:`find_reusable`). Otherwise a new
    dataset is made with the user's name and reading, even when the same rows
    are saved under another name (:func:`same_rows_as` finds that one, so
    the app can say so). A reused dataset is never re-read another way.

    ``reading``: how the columns are read (dataset_reading.normalize checks
    it against the columns first; ReadingError when it doesn't fit). A reused
    dataset with no reading of its own takes it; ``keep_reading``: the
    reading is a guess, which never replaces a reading someone chose."""
    check_size(file_bytes)
    if no_header:
        file_bytes = apply_generic_header(file_bytes)

    digest = storage.checksum(file_bytes)
    existing = find_reusable(db, owner_id, digest, name, reading, keep_reading)
    if existing is not None:
        ds = from_doc(Dataset, existing)
        if reading is not None and not ds.reading:
            ds = set_reading(db, ds, reading, owner_id)
        return ds, True
    return _insert(db, name, file_bytes, owner_id, reading, digest), False


def same_rows_as(db, dataset: Dataset) -> dict | None:
    """Another dataset of the owner's with exactly these rows (the newest), as
    ``{id, name}``, or None: a new dataset says "you already have these rows
    as …" rather than leaving two look-alikes unexplained."""
    if not dataset.checksum:
        return None
    doc = next(iter(db.datasets.find(
        {"checksum": dataset.checksum, "owner_id": dataset.owner_id, "_id": {"$ne": dataset.id}},
        {"name": 1}).sort("created_at", -1).limit(1)), None)
    return {"id": doc["_id"], "name": doc.get("name") or ""} if doc else None


def _insert(db, name: str, file_bytes: bytes, owner_id: str, reading: dict | None,
            digest: str | None = None) -> Dataset:
    df = read_dataframe(file_bytes)
    columns = [{"name": str(c), "dtype": str(df[c].dtype)} for c in df.columns]
    if reading is not None:
        reading = _checked_reading(reading, columns)

    dataset = Dataset(
        id=uuid.uuid4().hex,
        name=name,
        owner_id=owner_id,
        checksum=digest or storage.checksum(file_bytes),
        n_rows=int(df.shape[0]),
        columns=columns,
        data=file_bytes,
        reading=reading,
    )
    db.datasets.insert_one(to_doc(dataset))
    return dataset


def _checked_reading(reading: dict, columns, measurement_columns=None) -> dict:
    """A reading as kept: checked against the columns (and the measurements'
    sub-reading against theirs); a guess keeps its mark."""
    from backend.services import dataset_reading

    out = dataset_reading.normalize(reading, columns, measurement_columns=measurement_columns)
    if reading.get("guessed"):
        out["guessed"] = True
    return out


def set_reading(db, dataset: Dataset, reading: dict, owner_id: str) -> Dataset:
    """Keep a new reading for the dataset (the upload's, or Change on a fit):
    later fits use it; models already made keep the one they were fitted with.
    Raises dataset_reading.ReadingError when it doesn't fit the columns."""
    part = dataset.measurements
    kept = _checked_reading(reading, dataset.columns, part.columns if part is not None else None)
    db.datasets.update_one({"_id": dataset.id, "owner_id": owner_id}, {"$set": {"reading": kept}})
    return dataset.model_copy(update={"reading": kept})


def preview_frame(db, owner_id, dataset_id: str | None, file_bytes: bytes | None) -> tuple[pd.DataFrame, str | None]:
    """The data for a preview fit and the saved dataset's id: a saved dataset
    by id (in ``owner_id``'s scope), or an upload parsed in memory, whose id is
    None. A preview stores nothing; saving the model stores the upload."""
    if dataset_id:
        dataset = get_dataset(db, dataset_id, owner_id=owner_id)
        if dataset is None:
            raise FitError("Dataset not found.")
        return _tables.load_dataframe(dataset), dataset.id
    if file_bytes is not None:
        return read_dataframe(file_bytes), None
    raise FitError("Provide a CSV file or a dataset_id.")


def upload_denial(db, ctx, dataset_id: str | None, file) -> tuple[int, dict] | None:
    """``store_denial`` for a save request that may carry an upload: None when
    it names a dataset instead. Reads the upload and rewinds it for the save."""
    if dataset_id or file is None:
        return None
    from backend.http_limits import read_upload

    contents = read_upload(file)
    file.file.seek(0)
    return store_denial(db, ctx, contents)


def store_denial(db, ctx, file_bytes: bytes) -> tuple[int, dict] | None:
    """Why this upload can't be stored as a new dataset in the active
    workspace, as ``(status, payload)``, or None when it can.

    The same checks as the dataset upload: a frozen team or view-only member
    can't write, and a personal workspace at its plan's dataset cap can only
    re-use data it already holds (same checksum)."""
    from backend.services import billing as billing_service

    denied = access.workspace_write_denial(ctx)
    if denied is not None:
        return denied
    if (
        not ctx.is_personal
        or billing_service.is_admin_user(ctx.user)
        or not billing_service.would_exceed_cap(db, ctx.uid, "datasets")
    ):
        return None
    if db.datasets.find_one({"checksum": storage.checksum(file_bytes), "owner_id": ctx.write_owner}) is not None:
        return None
    return 402, {"detail": billing_service.cap_message(db, ctx.uid, "datasets"), "code": "cap", "upgrade": True}


def get_dataset(db, dataset_id: str, owner_id: str | list[str] | None = None) -> Dataset | None:
    """Fetch a dataset by id, optionally scoped to its owner.

    ``owner_id`` is optional so internal callers (the re-fit path) can fetch by
    id; external/API callers always pass it so a non-owner gets ``None`` (404).
    Shared sample datasets are visible to every owner. Ids are strings;
    anything else (e.g. from a JSON body) matches nothing.
    """
    if not isinstance(dataset_id, str):
        return None
    query = {"_id": dataset_id}
    if owner_id is not None:
        query["owner_id"] = {"$in": access.owner_in(owner_id)}
    return from_doc(Dataset, db.datasets.find_one(query))


# The tables' bytes, left out of a list read: a list shows names and counts, and the
# tags come from the cache by checksum (fill_uncached_data reads the few it lacks).
WITHOUT_DATA = {"data": 0, "measurements.data": 0}


def list_datasets(db, owner_id: str | list[str], hidden=frozenset(), shared=frozenset(),
                  with_data: bool = True) -> list[Dataset]:
    """The owner's datasets plus the shared samples, newest first.

    ``hidden`` is the set of sample ids this user has dismissed; they're left
    out so a "deleted" sample stays gone for them. ``with_data=False`` leaves
    the tables' bytes in the database (``data`` reads as empty): for a list,
    which reads hundreds of datasets and shows none of their rows.
    """
    projection = None if with_data else WITHOUT_DATA
    return [
        from_doc(Dataset, d)
        for d in db.datasets.find(
            _list_query(owner_id, shared), projection
        ).sort("created_at", -1)
        if d["_id"] not in hidden
    ]


def fill_uncached_data(db, datasets: list, last_mappings: dict | None = None) -> None:
    """Read the tables of the ``datasets`` (listed without data) whose tags
    aren't cached yet, in one query, so :func:`dataset_tags` can work them out.
    The others keep empty bytes: their tags come from the cache."""
    lasts = last_mappings or {}
    wanted = {d.id: d for d in datasets if _tag_key(d, lasts.get(d.id)) not in _TAG_CACHE}
    if not wanted:
        return
    for doc in db.datasets.find({"_id": {"$in": list(wanted)}}, {"data": 1, "measurements.data": 1}):
        d = wanted.get(doc["_id"])
        if d is None:
            continue
        d.data = doc.get("data") or b""
        part = doc.get("measurements") or {}
        if d.measurements is not None:
            d.measurements.data = part.get("data") or b""


def models_for_dataset(db, dataset_id: str, owner_id: str, hidden=frozenset()) -> list[Model]:
    """Models fitted from this dataset that this owner can see (newest first).

    Includes the owner's own models and any shared sample models, minus samples
    the user has hidden.
    """
    return [
        from_doc(Model, m)
        for m in db.models.find(
            {"dataset_id": dataset_id, "owner_id": {"$in": access.owner_in(owner_id)}}
        ).sort("created_at", -1)
        if m["_id"] not in hidden
    ]


def last_mappings(db, owner_id, datasets, hidden=frozenset()) -> dict[str, dict]:
    """``{dataset_id: last_mapping}`` for the ``datasets`` with no saved
    reading, or one that doesn't say the time unit: how the newest model fitted
    from each read its columns (``dataset_reading.last_model_mapping``), in one
    query, so the Data list counts failures and names the unit the way the
    dataset's page and the fit wizard do."""
    from types import SimpleNamespace

    from backend.services import dataset_reading  # local: it imports this module

    def settled(d) -> bool:
        reading = getattr(d, "reading", None)
        return isinstance(reading, dict) and bool(reading) and bool(str(reading.get("unit") or "").strip())

    wanted = {d.id: d for d in datasets if not settled(d)}
    if not wanted:
        return {}
    by_dataset: dict[str, list] = {}
    for m in db.models.find(
        {"dataset_id": {"$in": list(wanted)}, "owner_id": {"$in": access.owner_in(owner_id)}},
        {"dataset_id": 1, "owner_id": 1, "spec.mapping": 1, "spec.options": 1, "spec.unit": 1, "spec.reading_once": 1,
         "name": 1, "created_at": 1},
    ).sort("created_at", -1):
        if m["_id"] in hidden:
            continue
        by_dataset.setdefault(m["dataset_id"], []).append(
            SimpleNamespace(spec=m.get("spec") or {}, results={}, name=m.get("name"), owner_id=m.get("owner_id")))
    out = {}
    for ds_id, models in by_dataset.items():
        last = dataset_reading.last_model_mapping(models, wanted[ds_id].columns, wanted[ds_id].owner_id)
        if last:
            out[ds_id] = last
    return out


# Every saved model kind that keeps a reference to the dataset it was fitted
# to, and refits from it (life and regression models, ALT, recurrent and
# degradation models).
DEPENDENT_COLLECTIONS = (
    ("models", "model"),
    ("alt_models", "ALT model"),
    ("recurrent_models", "recurrent model"),
    ("degradation_models", "degradation model"),
)


def dependents_for_dataset(db, dataset_id: str, owner_id, hidden=frozenset()) -> list[dict]:
    """``[{kind, collection, id, name}]``: every saved model of any kind fitted
    to this dataset that this owner can see — what deleting the dataset would
    leave unable to refit (#265). Hidden samples are left out."""
    out = []
    for collection, kind in DEPENDENT_COLLECTIONS:
        # A condition and life (joint) model saved before datasets held their
        # measurements was fitted to a second dataset too, its readings
        # (``spec.readings_dataset_id``); one saved since reads one dataset.
        uses = ({"$or": [{"dataset_id": dataset_id}, {"spec.readings_dataset_id": dataset_id}]}
                if collection == "models" else {"dataset_id": dataset_id})
        for d in db[collection].find(
            {**uses, "owner_id": {"$in": access.owner_in(owner_id)}}
        ).sort("created_at", -1):
            if d["_id"] in hidden:
                continue
            model_kind = d.get("kind") if collection == "models" else None
            out.append({"kind": "condition and life model" if model_kind == "joint" else kind,
                        "collection": collection, "id": d["_id"], "name": d.get("name") or "",
                        "owner_id": d.get("owner_id"), "model_kind": model_kind})
    return out


def measurements_dependents(db, dataset_id: str, owner_id, hidden=frozenset()) -> list[dict]:
    """The dependents that read the dataset's measurements: condition and
    life models fitted to it, and degradation models (which take the
    measurements part when there is one). Replacing or removing the part
    would leave them unable to refit."""
    return [d for d in dependents_for_dataset(db, dataset_id, owner_id, hidden)
            if d["collection"] == "degradation_models" or d.get("model_kind") == "joint"]


def dependent_counts(db, owner_id, hidden=frozenset()) -> dict[str, int]:
    """``{dataset_id: n}``: how many saved models of any kind (the
    ``DEPENDENT_COLLECTIONS``) this owner can see are fitted to each dataset —
    the list's "Used by N models"."""
    counts: dict[str, int] = {}
    for collection, _kind in DEPENDENT_COLLECTIONS:
        for d in db[collection].find(
            {"owner_id": {"$in": access.owner_in(owner_id)}}, {"dataset_id": 1, "spec.readings_dataset_id": 1}
        ):
            if d["_id"] in hidden:
                continue
            for ds_id in {d.get("dataset_id"), (d.get("spec") or {}).get("readings_dataset_id")}:
                if ds_id:
                    counts[ds_id] = counts.get(ds_id, 0) + 1
    return counts


def dependents_message(dependents: list[dict]) -> str:
    """"Dataset is used by 2 model(s): “Seal ALT” (ALT model), …" — the
    refusal both delete paths give."""
    shown = ", ".join(f"“{d['name']}”" + ("" if d["kind"] == "model" else f" ({d['kind']})")
                      for d in dependents[:3])
    more = "" if len(dependents) <= 3 else f" and {len(dependents) - 3} more"
    return f"Dataset is used by {len(dependents)} model(s): {shown}{more}."


def update_details(db, dataset_id: str, owner_id: str, name: str | None = None,
                   notes: str | None = None) -> Dataset | None:
    """Rename an owned dataset and/or set its notes (``notes=""`` clears them).
    Never touches the data. Returns None if it doesn't exist or isn't owned
    (shared samples are read-only)."""
    fields: dict = {}
    if name is not None:
        fields["name"] = name
    if notes is not None:
        fields["notes"] = notes or None
    if fields:
        res = db.datasets.update_one({"_id": dataset_id, "owner_id": owner_id}, {"$set": fields})
        if res.matched_count == 0:
            return None
    return from_doc(Dataset, db.datasets.find_one({"_id": dataset_id, "owner_id": owner_id}))


def delete_dataset(db, dataset_id: str, owner_id: str) -> bool:
    """Remove an owned dataset. Returns False if it does not exist / not owned.

    Callers should refuse deletion while models still reference the dataset.
    """
    result = db.datasets.delete_one({"_id": dataset_id, "owner_id": owner_id})
    return result.deleted_count > 0
