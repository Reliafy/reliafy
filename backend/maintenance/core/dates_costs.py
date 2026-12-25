"""Dates known only roughly, costs, warranties, links, intervals and name keys."""

from __future__ import annotations

from datetime import date, timedelta
from dateutil.relativedelta import relativedelta

from backend.maintenance.rcm_decisions import norm_unit as _norm_unit
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _day, _list, _number, _server_today, _text
from backend.maintenance.core.limits import LATEST_DAY, LONG_TEXT, MAX_AMOUNT
from backend.maintenance.core.terms import CALENDAR_UNITS, END_REASONS


# ---- dates known only roughly, costs, warranties, links ----------------------------
# A date can carry its precision: exact (the day is known), month or year (known to
# the month or year: stored as the period's first day, shown as "Mar 2022" or
# "2022"), or estimated (a best guess, shown as "~Mar 2022", taken as within
# ESTIMATE_MONTHS either side). Life data turns an uncertain fitment into a range.

DATE_PRECISIONS = ("exact", "month", "year", "estimated")
ESTIMATE_MONTHS = 3
# A fitment whose start isn't known at all (Dec 2026): stored as the day it was recorded with
# from_precision "unknown", meaning "fitted on or before this day". Its age is then at least the
# days since that day, never taken as new: life data counts it as surviving at least that long
# (right-censored, even when it failed), and every age-based result says the date is unknown.
UNKNOWN = "unknown"
FIT_DATE_NEEDED = ("Say when it was fitted: a date (2025-06-02), a month (2025-06) or a year (2025), "
                   "or say the date is unknown (date_unknown: true). Without one it would count as new today.")


def fitted_words(fitment: dict) -> str:
    """How an age is counted from a fitment, for a result's words: "since it was fitted on 2 Jun
    2025", or, with the date unknown, "since 1 Dec 2026, when it was recorded (fitted date unknown:
    it is at least this old)"."""
    day = fitment.get("from")
    if fitment.get("from_precision") == UNKNOWN:
        return (f"since {date_text(day, 'exact')}, when it was recorded (fitted date unknown: it is at "
                "least this old)")
    return f"since it was fitted on {date_text(day, fitment.get('from_precision'))}"


def unknown_fit_note(names: list[str]) -> str | None:
    """One note for a result over several positions whose items' fitted dates are unknown."""
    if not names:
        return None
    shown = ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")
    return (f"Fitted date unknown at {shown}: each age is counted from the day it was recorded, the least "
            "it can be, so failures may be understated. Correct the fitted date to fix it.")
_WEEKDAY_NAMES = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _precision(value, what: str = "date") -> str | None:
    """A date's precision from a request, or None when not given."""
    if value in (None, ""):
        return None
    if value not in DATE_PRECISIONS:
        raise Invalid(f"The {what}'s precision is one of {', '.join(DATE_PRECISIONS)}.")
    return value


def dated(value, precision=None, what: str = "date", today: str | None = None) -> tuple[str, str]:
    """A date and its precision from a request: (ISO day, precision). The date may
    be "2022" or "2022-03" (precision year or month, unless said otherwise) or a
    full date; today when not given. A month or year is stored as its first day."""
    precision = _precision(precision, what)
    text = str(value or "").strip()
    if not text:
        return _day(None, what, today), precision or "exact"
    parts = text[:10].split("-")
    if len(text) == 4 and text.isdigit():
        shown = "year"
    elif len(text) == 7 and len(parts) == 2 and all(x.isdigit() for x in parts):
        shown = "month"
    else:
        shown = "exact"
    precision = precision or shown
    if shown != "exact" and precision in ("exact", "estimated"):
        if precision == "exact":
            raise Invalid(f"An exact {what} needs the day, like 2022-03-15; for a month or a year, "
                          "give the precision month or year.")
        if shown == "year":
            raise Invalid(f"For a {what} known only to the year, give the precision year.")
        text += "-15"  # an estimate to the month: its middle
    elif shown == "year":
        text += "-01-01"
    elif shown == "month":
        text += "-01"
    day = _day(text, what)
    if precision == "year":
        day = day[:4] + "-01-01"
    elif precision == "month":
        day = day[:7] + "-01"
    return day, precision


def date_range(day: str, precision: str | None) -> tuple[date, date]:
    """The earliest and latest day a date with this precision can be."""
    d = date.fromisoformat(day)
    if precision == "year":
        return d.replace(month=1, day=1), d.replace(month=12, day=31)
    if precision == "month":
        first = d.replace(day=1)
        return first, first + relativedelta(months=1) - timedelta(days=1)
    if precision == "estimated":
        return d - relativedelta(months=ESTIMATE_MONTHS), d + relativedelta(months=ESTIMATE_MONTHS)
    if precision == UNKNOWN:
        return date.min, d
    return d, d


def date_text(day: str | None, precision: str | None) -> str | None:
    """A date as it's known: "2022", "Mar 2022", "~Mar 2022", or the day."""
    if not day:
        return None
    month = _MONTHS[int(day[5:7]) - 1]
    if precision == "year":
        return day[:4]
    if precision == "month":
        return f"{month} {day[:4]}"
    if precision == "estimated":
        return f"~{month} {day[:4]}"
    if precision == UNKNOWN:
        return f"Unknown (by {int(day[8:10])} {month} {day[:4]})"
    return f"{int(day[8:10])} {month} {day[:4]}"


def _dated_value(value, what: str, today: str | None = None) -> dict | None:
    """An item's date (purchase, in service, manufacture): {date, precision, source}
    from a date text or an object with them; None (or {}) clears it."""
    if value in (None, "", {}):
        return None
    if isinstance(value, str):
        value = {"date": value}
    if not isinstance(value, dict):
        raise Invalid(f"The {what} is a date, or {{date, precision, source}}.")
    if not value.get("date"):
        raise Invalid(f"The {what} needs a date (2022, 2022-03 or 2022-03-15).")
    day, precision = dated(value.get("date"), value.get("precision"), what, today)
    if day > (today or _server_today()):
        raise Invalid(f"The {what} can't be in the future.")
    return {"date": day, "precision": precision, "source": _text(value.get("source"), f"{what}'s source")}


def critical_text(minimum, usable) -> str:
    """A critical spare's stock as labelled facts, said the same on every page (search, the
    part, a position's parts list): "Critical spare · keep 2 · usable 0 · short 2"."""
    keep, have = float(minimum or 0), float(usable or 0)
    words = f"Critical spare · keep {keep:g} · usable {have:g}"
    return words + (f" · short {keep - have:g}" if have < keep else "")


def _check_order(start: str, start_precision, end: str, end_precision) -> None:
    """Refuse an end that can't be after the start, whatever the precisions allow."""
    if date_range(end, end_precision)[1] < date_range(start, start_precision)[0]:
        raise Invalid("It can't come out before it went in.")


def _dated_view(value: dict | None) -> dict | None:
    return value and {**value, "display": date_text(value["date"], value.get("precision"))}


def _currency(value) -> str:
    text = str(value or "").strip().upper()
    if text and not (len(text) == 3 and text.isalpha() and text.isascii()):
        raise Invalid("The currency is a three-letter code, like AUD, USD or EUR.")
    return text


def _cost_value(value, what: str = "replacement cost", today: str | None = None) -> dict | None:
    """A replacement cost: {amount, currency, source, as_of}; None (or {}) clears it."""
    if value in (None, "", {}):
        return None
    if not isinstance(value, dict):
        raise Invalid(f"The {what} is {{amount, currency, source, as_of}}.")
    if value.get("amount") in (None, ""):
        raise Invalid(f"The {what} needs an amount.")
    as_of = _day(value.get("as_of"), f"{what}'s as-of date", today)
    if as_of > (today or _server_today()):
        raise Invalid(f"The {what}'s as-of date can't be in the future.")
    return {"amount": _number(value["amount"], what, 0, MAX_AMOUNT), "currency": _currency(value.get("currency")),
            "source": _text(value.get("source"), f"{what}'s source"), "as_of": as_of}


WARRANTY_FIELDS = ("ends_on", "terms", "coverage", "registration_required", "registered", "register_by")


def _flag_value(value, what: str) -> bool:
    if value in (None, ""):
        return False
    if isinstance(value, bool):
        return value
    if str(value).strip().lower() in ("true", "yes", "1"):
        return True
    if str(value).strip().lower() in ("false", "no", "0"):
        return False
    raise Invalid(f"{what} is true or false.")


def _warranty_value(value) -> dict | None:
    """A warranty: when it ends, its terms and what it covers, and whether it must be
    registered (and by when) and has been. None (or {}) clears it."""
    if value in (None, "", {}):
        return None
    if not isinstance(value, dict):
        raise Invalid("The warranty is {ends_on, terms, coverage, registration_required, registered, register_by}.")
    if not value.get("ends_on"):
        raise Invalid("The warranty needs the date it ends on.")
    out = {"ends_on": _day(value["ends_on"], "warranty's end date"),
           "terms": _text(value.get("terms"), "warranty's terms", max_len=LONG_TEXT),
           "coverage": _text(value.get("coverage"), "warranty's coverage", max_len=1000),
           "registration_required": _flag_value(value.get("registration_required"), "registration_required"),
           "registered": _flag_value(value.get("registered"), "registered"),
           "register_by": _day(value["register_by"], "registration date") if value.get("register_by") else None}
    if out["register_by"] and not out["registration_required"]:
        out["registration_required"] = True
    return out


def warranty_view(w: dict | None, on: str | None = None) -> dict | None:
    """A warranty with where it stands on ``on`` (the workspace's today): in warranty
    or not, and any registration still to do."""
    if not w:
        return None
    on = on or _server_today()
    due = w["register_by"] if w.get("registration_required") and not w.get("registered") else None
    in_warranty = w["ends_on"] >= on
    words = [f"In warranty until {date_text(w['ends_on'], 'exact')}" if in_warranty
             else f"Warranty ended {date_text(w['ends_on'], 'exact')}"]
    overdue = bool(due and due < on and in_warranty)
    if w.get("registration_required") and not w.get("registered"):
        words.append(f"registration was due by {date_text(due, 'exact')} and isn't recorded: the warranty "
                     "may not apply" if overdue else f"registration due by {date_text(due, 'exact')}" if due
                     else "registration still to do")
    return {**w, "in_warranty": in_warranty, "registration_due": due,
            "registration_overdue": overdue, "summary": "; ".join(words) + "."}


DOCUMENT_KINDS = ("manual", "datasheet", "invoice", "drawing", "certificate", "other")
MAX_DOCUMENTS = 20_000  # per organisation
MAX_DOCUMENTS_EACH = 100  # on one item, position, class or work order
MAX_BASIS_DOCUMENTS = 5  # on one function (PDFs of the working behind its standard)
MAX_STORED_DOCUMENTS = 500  # PDFs kept in one organisation's workspace (documents.py has their size cap)
MAX_URL = 2000


def _url(value) -> str:
    """A document link: an http(s) web address, nothing else (no javascript:, data:,
    file: or the like), with no spaces, control characters or user name in it."""
    from urllib.parse import urlsplit

    text = str(value or "").strip()
    if not text:
        raise Invalid("The document's link (URL) is required.")
    if len(text) > MAX_URL:
        raise Invalid(f"The link is at most {MAX_URL} characters.")
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise Invalid("The link can't contain spaces or control characters.")
    try:
        parts = urlsplit(text)
        host = parts.hostname
    except ValueError:
        raise Invalid("That link isn't a web address.")
    if parts.scheme.lower() not in ("http", "https") or not host:
        raise Invalid("A document link is a web address starting http:// or https://, "
                      "like https://example.com/manual.pdf.")
    if "@" in parts.netloc:
        raise Invalid("The link can't carry a user name or password.")
    return text


def add_interval(day: str, interval: float, unit: str) -> str | None:
    """``day`` plus ``interval`` calendar units, or None for a unit of use
    (hours, cycles, km), which needs a meter to schedule. None too when the
    date would fall outside the calendar. Whole days, weeks, months and years
    are RePyability's ``Recurrence.every`` (months keep the day, a shorter
    month its last day), so "due" is the library's everywhere; a fraction of a
    week, month or year is counted in days."""
    unit = _norm_unit(unit) or "days"
    try:
        if unit in CALENDAR_UNITS and float(interval).is_integer() and interval >= 1:
            from backend.maintenance.schedule import Recurrence

            found = Recurrence.every(int(interval), unit, day[:10]).after(day[:10])
            return found.isoformat() if found and found.isoformat() <= LATEST_DAY else None
        start = date.fromisoformat(day)
        if unit == "days":
            return (start + timedelta(days=round(interval))).isoformat()
        if unit == "weeks":
            return (start + timedelta(days=round(interval * 7))).isoformat()
        if unit in ("months", "years"):
            months = interval * (12 if unit == "years" else 1)
            if float(months).is_integer():
                return (start + relativedelta(months=int(months))).isoformat()
            return (start + timedelta(days=round(months * 30.4375))).isoformat()
    except (OverflowError, ValueError, TypeError):
        return None
    return None


def _norm_text(a) -> str:
    """A name with case and spacing aside ("" for none)."""
    return " ".join(str(a or "").lower().split())


def _same_text(a, b) -> bool:
    """Whether two names say the same thing, case and spacing aside."""
    return _norm_text(a) == _norm_text(b)


def _end_reason(reason, mode_ref) -> str:
    """Why a fitment ended. Not given: a failure if a failure mode is named,
    otherwise planned. A planned removal can't name a failure mode (that is
    how failures used to end up counted as planned)."""
    if reason in (None, ""):
        return "failure" if mode_ref else "planned"
    if reason not in END_REASONS:
        raise Invalid("The reason is failure, planned or other.")
    if reason == "planned" and mode_ref:
        raise Invalid("A planned removal has no failure mode. Say the reason is failure, or leave the "
                      "failure mode out.")
    return reason


def _unit(value, default: str) -> str:
    unit = _norm_unit(value) or default
    if len(unit) > 20:
        raise Invalid("The unit is at most 20 characters.")
    return unit


def _checklist(value) -> list[str]:
    items = [_text(c, "checklist item")[:200] for c in _list(value, "checklist items")]
    items = [c for c in items if c]
    if len(items) > 50:
        raise Invalid("At most 50 checklist items.")
    return items


def _key(text) -> str:
    """A name compared case and spacing aside."""
    return " ".join(str(text or "").lower().split())


# A manufacturer's name compared without case, accents, punctuation or spacing
# ("K.S.B." is "KSB"), and then also without a trailing company form ("KSB AG").
_COMPANY_FORMS = {"ag", "gmbh", "mbh", "inc", "incorporated", "ltd", "limited", "pty", "plc", "llc", "co", "corp",
                  "corporation", "company", "sa", "spa", "srl", "sarl", "sas", "bv", "nv", "ab", "as", "asa", "oy",
                  "oyj", "kk", "kg", "kgaa", "se", "group", "holdings", "pte", "bhd", "sdn", "lp", "llp"}


def maker_keys(text) -> tuple[str, str]:
    """(the name's key, the key without trailing company forms) for matching a
    manufacturer named in free text against the register."""
    import unicodedata

    plain = "".join(ch for ch in unicodedata.normalize("NFKD", str(text or "")) if not unicodedata.combining(ch))
    words = "".join(ch if ch.isalnum() else " " for ch in plain.lower().replace("&", " and ")).split()
    full = "".join(words)
    while len(words) > 1 and (words[-1] in _COMPANY_FORMS or words[-1] == "and"):
        words = words[:-1]
    return full, "".join(words)
