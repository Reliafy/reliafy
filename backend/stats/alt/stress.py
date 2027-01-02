"""Stress columns of an accelerated-life fit: their units and labels, and the temperature of a thermal
model (recognising it, refusing a relative one, converting to kelvin)."""

from __future__ import annotations

import re
from typing import Optional

import numpy as np
import pandas as pd

from backend.fitting import FitError
from backend.stats.alt.models import LIFE_MODELS
from backend.stats.alt.wording import _num


def clean_stress_units(stress_units, n: int) -> list:
    """One unit per stress column (#265): trimmed, case kept ("K" isn't
    "k"), blank where none was given. Not a list, or the wrong length: a
    FitError naming the stresses' count; None: all blank."""
    from backend.units import clean_label_unit

    if stress_units is None:
        return [""] * n
    if isinstance(stress_units, str) or not isinstance(stress_units, (list, tuple)):
        raise FitError("stress_units must be a list with one unit per stress column (blank for none).")
    if len(stress_units) > n:
        raise FitError(f"stress_units has {len(stress_units)} entries but the model has {n} stress "
                       f"column{'' if n == 1 else 's'}.")
    units = [clean_label_unit(u) for u in stress_units]
    return units + [""] * (n - len(units))


def stress_display_label(label: str, unit: str) -> str:
    """A stress's label with its unit, "Temperature (K)" — as it is when the
    label already names the unit ("Voltage (kV)") or there is none."""
    label, unit = str(label or ""), str(unit or "").strip()
    if not unit or f"({unit})" in label or label.strip() == unit:
        return label
    return f"{label} ({unit})"


# Life-stress models whose first stress enters as exp(a / T): it must be an
# absolute temperature.
_THERMAL_FIRST_STRESS = {"arrhenius", "eyring", "power_exponential", "dual_exponential"}


_RELATIVE_TEMPERATURE = {"°c", "c", "degc", "deg c", "celsius", "°f", "f", "degf", "deg f", "fahrenheit",
                         "℃", "℉"}


def stress_unit_warnings(life_model_id: str, stresses: list) -> list:
    """A warning when a thermal model's temperature stress is given in °C or
    °F: exp(a / T) needs absolute temperature (K), so a Celsius column fits
    the wrong curve and extrapolates wrongly."""
    if life_model_id not in _THERMAL_FIRST_STRESS or not stresses:
        return []
    first = stresses[0]
    unit = str(first.get("unit") or "").strip()
    if unit.lower() not in _RELATIVE_TEMPERATURE:
        return []
    name = LIFE_MODELS[life_model_id]["name"]
    return [f"“{first.get('label') or first.get('column')}” is in {unit}, but the {name} model's exp(a / T) "
            f"needs absolute temperature: convert it to kelvin (K = °C + 273.15) and refit, or the "
            f"coefficients and any use-level extrapolation are wrong."]


# A thermal model's temperature must be absolute: these are the units the app
# takes for it, and converts (to kelvin) before fitting.
TEMPERATURE_UNITS = ("°C", "K", "°F")


_CELSIUS = {"°c", "c", "degc", "deg c", "celsius", "℃", "degrees c", "degrees celsius"}


_FAHRENHEIT = {"°f", "f", "degf", "deg f", "fahrenheit", "℉", "degrees f", "degrees fahrenheit"}


_KELVIN = {"k", "kelvin", "°k", "degk", "deg k", "degrees k"}


#: Below this a "kelvin" temperature is colder than -73 °C: almost surely °C.
_KELVIN_FLOOR = 200.0


def temperature_unit(unit) -> str:
    """"°C", "°F" or "K" for a temperature unit however it's spelt; "" for
    anything else (blank, "V", "kV")."""
    u = str(unit or "").strip().lower()
    if u in _CELSIUS:
        return "°C"
    if u in _FAHRENHEIT:
        return "°F"
    if u in _KELVIN:
        return "K"
    return ""


def to_kelvin(values, unit: str):
    """Temperatures in ``unit`` ("°C", "°F" or "K") in kelvin."""
    v = np.asarray(values, dtype=float)
    if unit == "°C":
        return v + 273.15
    if unit == "°F":
        return (v - 32.0) * 5.0 / 9.0 + 273.15
    return v


def is_thermal(life_model_id: str) -> bool:
    """Whether the model's first stress enters as exp(a / T), a temperature."""
    return life_model_id in _THERMAL_FIRST_STRESS


_TEMP_WORDS = {"temp", "temperature", "degc", "degf", "degk", "celsius", "fahrenheit", "kelvin"}


_TEMP_SUFFIX = {"c", "f", "k"}


def temperature_like(name) -> bool:
    """Whether a stress column's name says it is a temperature ("oven_C", "temp", "Temperature (°F)")."""
    raw = str(name or "")
    if "°" in raw or "℃" in raw or "℉" in raw:
        return True
    words = [w for w in re.split(r"[^0-9a-z]+", raw.lower()) if w]
    return any(w in _TEMP_WORDS or w.startswith("temp") for w in words) or (
        len(words) >= 2 and words[-1] in _TEMP_SUFFIX)


def _says_kelvin(name) -> bool:
    """A column named as kelvin ("temp_K", "tempK", "T kelvin")."""
    words = [w for w in re.split(r"[^0-9a-z]+", str(name or "").lower()) if w]
    return any(w in ("kelvin", "degk", "tempk", "temperaturek") for w in words) or (
        len(words) >= 2 and words[-1] == "k")


def _plainly_kelvin(col, df: pd.DataFrame) -> bool:
    """A column named as kelvin whose values are all 200 or above: kelvin by its name and its numbers."""
    if not _says_kelvin(col) or col not in df.columns:
        return False
    values = pd.to_numeric(df[col], errors="coerce").to_numpy(float)
    values = values[np.isfinite(values)]
    return bool(values.size) and float(values.min()) >= _KELVIN_FLOOR


def _kelvin_spec(spec: dict, df: pd.DataFrame) -> dict:
    """The spec with ``kelvin_from`` for every stress typed in °C or °F, whatever the relationship, so a
    single fit and its row in Best fit see the same numbers. A stress whose name says it is a temperature
    but whose unit is blank is refused with a request for the unit, rather than guessed; the one exception
    is a column named as kelvin whose values are all 200 or above, which is read as kelvin (as before)."""
    spec = {k: v for k, v in (spec or {}).items() if k != "kelvin_from"}
    cols = list(spec.get("stress_cols") or [])
    units = (list(spec.get("stress_units") or []) + [""] * len(cols))[:len(cols)]
    kelvin = []
    for col, given in zip(cols, units):
        unit = temperature_unit(given)
        if not str(given or "").strip() and temperature_like(col) and not _plainly_kelvin(col, df):
            raise FitError(
                f"Say which unit “{col}” is in: °C, K or °F (or another unit if it isn't a temperature). Its "
                "name reads like a temperature, and the answer depends on it: a temperature is fitted in "
                "kelvin, so 45 °C and 45 K give very different lives. The app converts °C and °F for you.")
        kelvin.append(unit if unit in ("°C", "°F") else "")
    if any(kelvin):
        spec["kelvin_from"] = kelvin
    return spec


def _thermal_refusal(spec: dict, df: pd.DataFrame) -> Optional[str]:
    """Why a thermal relationship can't take the first stress as it stands (no temperature unit and values
    below 200, almost surely °C), or None."""
    life_model_id = spec.get("life_model_id", "arrhenius")
    cols = list(spec.get("stress_cols") or [])
    if not is_thermal(life_model_id) or not cols or cols[0] not in df.columns:
        return None
    units = list(spec.get("stress_units") or []) + [""] * len(cols)
    if temperature_unit(units[0]):
        return None
    values = pd.to_numeric(df[cols[0]], errors="coerce").to_numpy(float)
    values = values[np.isfinite(values)]
    if values.size and float(values.min()) < _KELVIN_FLOOR:
        name = LIFE_MODELS[life_model_id]["name"]
        given = f" (“{units[0]}” isn't a temperature unit)" if str(units[0]).strip() else ""
        return (f"Say which unit “{cols[0]}” is in: °C, K or °F{given}. The {name} model needs absolute "
                f"temperature, and {_num(float(values.min()))}–{_num(float(values.max()))} read as kelvin is "
                f"colder than −73 °C, so it is probably °C. The app converts °C and °F to kelvin for you.")
    return None


def with_kelvin(spec: dict, df: pd.DataFrame) -> dict:
    """A new fit's spec, ready to fit: every stress typed in °C or °F gets ``kelvin_from`` so it is fitted
    in kelvin, for every relationship (an inverse power law on a temperature too, so it matches its Best fit
    row). A stress named like a temperature with no unit is refused with a request for the unit. A thermal
    model's temperature with no temperature unit is refused when any value is below 200, as kelvin that cold
    is almost surely a Celsius column (105 °C read as 105 K extrapolates to lives a thousand times too long);
    at 200 or above it is taken as kelvin, as before."""
    out = _kelvin_spec(spec, df)
    refusal = _thermal_refusal(out, df)
    if refusal:
        raise FitError(refusal)
    return out
