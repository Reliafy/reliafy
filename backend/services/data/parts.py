"""The two parts of a dataset: adding, replacing and removing the measurements,
replacing the life data, and splitting one table into the two."""

from __future__ import annotations

from backend import storage
from backend.fitting import FitError
from backend.fitting import read_dataframe
from backend.schema import Dataset, DatasetPart
from backend.clock import utc_now as _now
from backend.services.data import datasets as _datasets
from backend.services.data import tables as _tables
from backend.services.data.columns import split_frames, split_plan
from backend.services.data.datasets import dependents_for_dataset, dependents_message
from backend.services.data.parsing import apply_generic_header, build_part, check_dataset_size, check_size


def set_measurements(db, dataset: Dataset, csv_bytes: bytes, owner_id: str,
                     no_header: bool = False) -> Dataset:
    """Add the measurements (readings at ages: unit id, age, value, …) to an
    owned dataset, or replace them. The unit ids are matched to the life
    data's when a model is fitted (where the columns are mapped); here the
    table only has to read, and both tables have to fit one document."""
    part = build_part(csv_bytes, no_header)
    check_dataset_size(bytes(dataset.data), part.data)
    res = db.datasets.update_one({"_id": dataset.id, "owner_id": owner_id},
                                 {"$set": {"measurements": part.model_dump(), "updated_at": _now()}})
    if res.matched_count == 0:
        raise FitError("Dataset not found.")
    return _datasets.get_dataset(db, dataset.id)


def remove_measurements(db, dataset: Dataset, owner_id: str) -> Dataset:
    """Take the measurements part off an owned dataset (the life data stays).
    Callers refuse while a model reads the part (``measurements_dependents``)."""
    res = db.datasets.update_one({"_id": dataset.id, "owner_id": owner_id},
                                 {"$unset": {"measurements": ""}, "$set": {"updated_at": _now()}})
    if res.matched_count == 0:
        raise FitError("Dataset not found.")
    return _datasets.get_dataset(db, dataset.id)


def set_life_data(db, dataset: Dataset, csv_bytes: bytes, owner_id: str, no_header: bool = False) -> Dataset:
    """Give a dataset of readings alone its life data: the new table becomes
    the dataset's table and the readings it held become its measurements, so
    a degradation model fitted to the readings keeps reading them
    (``load_measurements``). A dataset that already has both parts keeps
    them: its life data is what its models were fitted to."""
    if dataset.measurements is not None:
        raise FitError("This dataset already has life data and measurements. To start from other life data, "
                       "make a new dataset.")
    others = [d for d in dependents_for_dataset(db, dataset.id, owner_id) if d["collection"] != "degradation_models"]
    if others:
        raise FitError(f"{dependents_message(others)} Those models read this table as it is, so its life data "
                       "can't be replaced; make a new dataset instead.")
    check_size(csv_bytes)
    if no_header:
        csv_bytes = apply_generic_header(csv_bytes)
    readings = DatasetPart(checksum=dataset.checksum, n_rows=dataset.n_rows, columns=list(dataset.columns),
                           data=bytes(dataset.data))
    check_dataset_size(csv_bytes, readings.data)
    df = read_dataframe(csv_bytes)
    res = db.datasets.update_one({"_id": dataset.id, "owner_id": owner_id}, {"$set": {
        "data": csv_bytes,
        "checksum": storage.checksum(csv_bytes),
        "n_rows": int(df.shape[0]),
        "columns": [{"name": str(c), "dtype": str(df[c].dtype)} for c in df.columns],
        "measurements": readings.model_dump(),
        "updated_at": _now(),
    }})
    if res.matched_count == 0:
        raise FitError("Dataset not found.")
    return _datasets.get_dataset(db, dataset.id)


def split_dataset(db, dataset: Dataset, owner_id: str, plan: dict | None = None) -> tuple[Dataset, dict]:
    """Split an owned dataset's one table of life data and readings into its
    two parts, in place: the life data becomes the dataset's table and the
    readings its measurements. ``plan`` overrides the guessed one (its
    columns). Models that read the one table as readings (degradation,
    condition and life) refit the same from the parts; any fitted to it as
    life data make the split refuse."""
    df = _tables.load_dataframe(dataset)
    guessed = split_plan(df)
    if plan:
        plan = {**(guessed or {}), **{k: v for k, v in plan.items() if v is not None}}
        if "measurement_columns" not in plan or "life_columns" not in plan:
            raise FitError("Say which columns are the readings (measurement_columns) and which describe the unit "
                           "(life_columns).")
    else:
        plan = guessed
    if not plan:
        raise FitError("This table doesn't look like life data and readings in one: it needs a unit id column, a "
                       "censoring flag filled in once per unit, and a reading column that changes along a unit's rows.")
    if dataset.measurements is not None:
        raise FitError("This dataset already has its measurements as a part of its own.")
    life_fits = [d for d in dependents_for_dataset(db, dataset.id, owner_id)
                 if d["collection"] in ("models", "alt_models", "recurrent_models")
                 and d.get("model_kind") != "joint"]
    if life_fits:
        raise FitError(f"{dependents_message(life_fits)} Those models read this table as life data, so it can't be "
                       "split under them; make a new dataset from the file instead.")
    life, readings = split_frames(df, plan)
    life_bytes = life.to_csv(index=False).encode()
    part = build_part(readings.to_csv(index=False).encode())
    check_dataset_size(life_bytes, part.data)
    res = db.datasets.update_one({"_id": dataset.id, "owner_id": owner_id}, {"$set": {
        "data": life_bytes,
        "checksum": storage.checksum(life_bytes),
        "n_rows": int(life.shape[0]),
        "columns": [{"name": str(c), "dtype": str(life[c].dtype)} for c in life.columns],
        "measurements": part.model_dump(),
        "updated_at": _now(),
    }})
    if res.matched_count == 0:
        raise FitError("Dataset not found.")
    return _datasets.get_dataset(db, dataset.id), plan
