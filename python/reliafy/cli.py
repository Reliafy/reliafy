"""The ``reliafy`` command (also installed as ``reliafy-client``).

    reliafy login                                   # saves your API token
    reliafy tools                                   # every tool and action you may call
    reliafy <tool> <action> --arg value ...         # any of them (--help on each)
    reliafy models list
    reliafy fit data.csv --dist weibull
    reliafy push model.json
    reliafy upload data.csv --name Bearings
    reliafy import rbd plant.xml
    reliafy photo add IMG_01.jpg IMG_02.HEIC --to POSITION_ID
    reliafy photo link PHOTO_ID --to LOCATION_ID      # show it there too
    reliafy photo move PHOTO_ID --to POSITION_ID      # only there
    reliafy capture new notes.txt IMG_*.heic noise.m4a --about POSITION_ID   # a field report
    reliafy document add manual.pdf --to ITEM_ID --kind manual
    reliafy document get DOCUMENT_ID -o manual.pdf
    reliafy ingest usage fleet.csv --fleet FLEET_ID
    reliafy ingest readings readings.csv
    reliafy ingest history history.csv --profile "Plant system" --dry-run    # items fitted, removed, failed
    reliafy ingest snapshot burst.json
    reliafy mission create --position POSITION_ID --name "10 flight-hour sortie" --length 10 \
        --hours-called "flight hours" --phase Take-off:0.2 --phase Transit:2 ...   # made once, re-runs change it
    reliafy mission list --position POSITION_ID
    reliafy mission get RBD_ID                      # its chance of completing and failures to expect
    reliafy apply ops.json                          # maintenance changes in one call (a dry run)
    reliafy apply ops.json --run                    # ... for real

The generic commands come from the server's OpenAPI spec, so a new tool
action is on the command line as soon as the server has it. Output is a
readable summary; ``--json`` prints the result as JSON.
"""

from __future__ import annotations

import argparse
import csv
import getpass
import glob
import hashlib
import json
import math
import os
import sys
import time
from typing import Any

from reliafy import config as _config
from reliafy.client import Client, ReliafyError, ServerTooOld, _version

SPEC_TTL_S = 24 * 3600
BUILTINS = ("login", "logout", "whoami", "tools", "spec", "call", "push", "fit", "upload", "import", "photo",
            "document", "capture", "ingest", "apply", "mission", "help")


# ---- output --------------------------------------------------------------------

def _scalar(v) -> bool:
    return v is None or isinstance(v, (str, int, float, bool))


def _cell(v, width: int = 60) -> str:
    text = "" if v is None else (v if isinstance(v, str) else json.dumps(v, default=str))
    text = " ".join(str(text).split())
    return text if len(text) <= width else text[: width - 1] + "…"


def table(rows: list, out=None, max_cols: int = 8) -> None:
    out = out or sys.stdout
    cols: list[str] = []
    for r in rows:
        for k, v in r.items():
            if k not in cols and _scalar(v) and len(cols) < max_cols:
                cols.append(k)
    if not cols:
        out.write(json.dumps(rows, indent=2, default=str) + "\n")
        return
    cells = [[_cell(r.get(c)) for c in cols] for r in rows]
    widths = [max(len(c), *(len(row[i]) for row in cells)) for i, c in enumerate(cols)]
    out.write("  ".join(c.ljust(w) for c, w in zip(cols, widths)).rstrip() + "\n")
    out.write("  ".join("-" * w for w in widths) + "\n")
    for row in cells:
        out.write("  ".join(v.ljust(w) for v, w in zip(row, widths)).rstrip() + "\n")


def render(result: Any, as_json: bool, out=None) -> None:
    out = out or sys.stdout
    if as_json:
        out.write(json.dumps(result, indent=2, default=str) + "\n")
        return
    if isinstance(result, list):
        if result and all(isinstance(r, dict) for r in result):
            table(result, out)
        else:
            out.write(json.dumps(result, indent=2, default=str) + "\n")
        return
    if not isinstance(result, dict):
        out.write(f"{result}\n")
        return
    tables = []
    for k, v in result.items():
        if k == "data_notice":
            continue
        if isinstance(v, list) and v and all(isinstance(r, dict) for r in v):
            tables.append((k, v))
        else:
            out.write(f"{k}: {_cell(v, 200) if not isinstance(v, str) else v}\n")
    for k, rows in tables:
        out.write(f"\n{k} ({len(rows)}):\n")
        table(rows, out)


# ---- the spec, cached ----------------------------------------------------------

def _spec_cache(client: Client) -> str:
    key = hashlib.sha256(f"{client.base_url}|{client.token or ''}".encode()).hexdigest()[:16]
    return os.path.join(_config.config_dir(), f"spec-{key}.json")


def load_spec(client: Client, refresh: bool = False) -> dict:
    path = _spec_cache(client)
    if not refresh:
        try:
            if time.time() - os.path.getmtime(path) < SPEC_TTL_S:
                with open(path, encoding="utf-8") as fh:
                    return json.load(fh)
        except (OSError, ValueError):
            pass
    spec = client.spec(refresh=True)
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(spec, fh)
    except OSError:
        pass
    return spec


def operations(spec: dict) -> dict:
    """``{(tool, action or None): operation}`` for every tool action in a spec."""
    ops = {}
    for path, item in (spec.get("paths") or {}).items():
        op = item.get("post") or {}
        tool = op.get("x-reliafy-tool")
        if tool:
            ops[(tool, op.get("x-reliafy-action"))] = op
    return ops


def commands_from_spec(spec: dict) -> list[str]:
    """Every generic command the CLI offers for a spec: ``tool action`` (or
    ``tool`` for a tool without actions)."""
    return sorted(f"{t} {a}" if a else t for t, a in operations(spec))


# ---- generic tool commands -----------------------------------------------------

def _resolve(schema: dict, spec: dict) -> dict:
    ref = schema.get("$ref")
    if ref and ref.startswith("#/components/schemas/"):
        return spec["components"]["schemas"].get(ref.rsplit("/", 1)[1], {})
    return schema


def _types(schema: dict, spec: dict) -> set:
    schema = _resolve(schema, spec)
    out = set()
    if "type" in schema:
        t = schema["type"]
        out.update(t if isinstance(t, list) else [t])
    if "enum" in schema:
        out.update(type(v).__name__ for v in schema["enum"] if v is not None)
    if "const" in schema:
        out.add(type(schema["const"]).__name__)
    for key in ("anyOf", "oneOf", "allOf"):
        for sub in schema.get(key) or []:
            out |= _types(sub, spec)
    out.discard("null")
    out.discard("NoneType")
    return {"string" if t == "str" else t for t in out}


def parse_value(raw: str, schema: dict, spec: dict) -> Any:
    """A command-line value as the argument's type: text for a string
    argument, else JSON (numbers, true/false, lists, objects), with ``@path``
    reading a file and ``1,2,3`` a list of numbers."""
    types = _types(schema, spec)
    if raw.startswith("@") and len(raw) > 1 and os.path.exists(raw[1:]):
        with open(raw[1:], encoding="utf-8") as fh:
            text = fh.read()
        return text if types == {"string"} else json.loads(text)
    if types == {"string"}:
        return raw
    try:
        value = json.loads(raw)
    except ValueError:
        if "array" in types and "," in raw:
            parts = [p.strip() for p in raw.split(",")]
            try:
                return [json.loads(p) for p in parts]
            except ValueError:
                return parts
        if raw.lower() in ("yes", "on"):
            return True
        if raw.lower() in ("no", "off"):
            return False
        return raw
    if "array" in types and not isinstance(value, list) and value is not None:
        return [value]
    return value


def _type_label(schema: dict, spec: dict) -> str:
    s = _resolve(schema, spec)
    for key in ("anyOf", "oneOf"):
        subs = [x for x in s.get(key) or [] if x.get("type") != "null"]
        if len(subs) == 1:
            s = _resolve(subs[0], spec)
    if s.get("enum"):
        return "{" + ",".join(str(v) for v in s["enum"] if v is not None) + "}"
    types = sorted(_types(schema, spec))
    return "|".join(types) or "json"


def tool_parser(prog: str, op: dict, spec: dict) -> tuple[argparse.ArgumentParser, dict]:
    body = (((op.get("requestBody") or {}).get("content") or {}).get("application/json") or {}).get("schema") or {}
    props = body.get("properties") or {}
    required = set(body.get("required") or [])
    p = argparse.ArgumentParser(prog=prog, description=op.get("description") or op.get("summary"),
                                formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    _global_options(p, defaults=False)
    p.add_argument("--args", metavar="JSON", help="All the arguments as one JSON object (or @file.json).")
    p.add_argument("--no-wait", action="store_true", help="Don't wait for a long-running job; print its job_id.")
    for name, schema in props.items():
        desc = _resolve(schema, spec).get("description") or schema.get("description") or ""
        flags = sorted({f"--{name}", f"--{name.replace('_', '-')}"})
        label = _type_label(schema, spec)
        p.add_argument(*flags, dest=f"arg__{name}", metavar=label if label.startswith("{") else label.upper(),
                       action="append", nargs="?", const="true",
                       help=(("(required) " if name in required else "") + " ".join(desc.split())).replace("%", "%%"))
    return p, props


def run_tool(client: Client, spec: dict, tool: str, action: str | None, argv: list, as_json: bool) -> int:
    op = operations(spec)[(tool, action)]
    prog = f"reliafy {tool}" + (f" {action}" if action else "")
    parser, props = tool_parser(prog, op, spec)
    ns = parser.parse_args(argv)
    _apply_globals(client, ns)
    as_json = as_json or getattr(ns, "json", False)
    args: dict = {}
    if ns.args:
        text = ns.args
        if text.startswith("@"):
            with open(text[1:], encoding="utf-8") as fh:
                text = fh.read()
        args.update(json.loads(text))
    for name, schema in props.items():
        given = getattr(ns, f"arg__{name}")
        if not given:
            continue
        values = [parse_value(v, schema, spec) for v in given]
        if len(values) == 1:
            args[name] = values[0]
        else:  # repeated: one list
            args[name] = [x for v in values for x in (v if isinstance(v, list) else [v])]
    result = client.call(tool, action, wait=not ns.no_wait, **args)
    render(result, as_json)
    return 0


# ---- built-in commands ---------------------------------------------------------

def _global_options(p: argparse.ArgumentParser, defaults: bool = True) -> None:
    d = None if defaults else argparse.SUPPRESS
    p.add_argument("--base-url", default=d, help="The Reliafy server (default: saved, RELIAFY_BASE_URL, "
                                                 "or https://reliafy.com).")
    p.add_argument("--token", default=d, help="An API token (default: saved by login, or RELIAFY_TOKEN).")
    p.add_argument("--json", action="store_true", default=False if defaults else argparse.SUPPRESS,
                   help="Print the result as JSON.")


def _apply_globals(client: Client, ns) -> None:
    if getattr(ns, "base_url", None):
        client.base_url = ns.base_url.rstrip("/")
    if getattr(ns, "token", None):
        client.token = ns.token
        client.token_source = "the --token option"


def cmd_login(client: Client, ns) -> int:
    token = ns.token or os.environ.get("RELIAFY_TOKEN") or getpass.getpass(
        "API token (Reliafy > Settings > API access): ").strip()
    if not token:
        print("No token given.", file=sys.stderr)
        return 2
    client.token = token
    client.token_source = "the --token option" if ns.token else (
        "the RELIAFY_TOKEN environment variable" if os.environ.get("RELIAFY_TOKEN") else "the token typed at login")
    account = client.call("get", "account")
    data = _config.load()
    data.update({"token": token, "base_url": client.base_url})
    path = _config.save(data)
    who = account.get("email") or account.get("name") or "your account"
    print(f"Signed in to {client.base_url} as {who}. Token saved in {path}.")
    return 0


def cmd_logout(client: Client, ns) -> int:
    print("Signed out (saved token removed)." if _config.clear() else "No saved token.")
    return 0


def cmd_tools(client: Client, ns) -> int:
    listing = client.tools()
    load_spec(client, refresh=True)  # keep the command list in step with the server
    if ns.json:
        render(listing, True)
        return 0
    for t in listing["tools"]:
        print(f"{t['name']}  ({t['scope']})  {t.get('title') or ''}")
        for a in t["actions"]:
            if a["action"]:
                args = ", ".join([*a["required"], *(o + "?" for o in a["optional"])])
                print(f"  {a['action']}({args})")
    if listing.get("rest_only"):
        print("\nAPI/CLI only (no MCP twin):")
        for r in listing["rest_only"]:
            print(f"  {r['method']} {r['path']}: {r['summary']}")
    print("\nRun: reliafy <tool> <action> --help")
    return 0


def cmd_spec(client: Client, ns) -> int:
    render(load_spec(client, refresh=True), True)
    return 0


def cmd_whoami(client: Client, ns) -> int:
    render(client.call("get", "account"), ns.json)
    return 0


def cmd_call(client: Client, ns) -> int:
    args = json.loads(ns.args) if ns.args else {}
    render(client.call(ns.tool, ns.action, wait=not ns.no_wait, **args), ns.json)
    return 0


def cmd_push(client: Client, ns) -> int:
    with open(ns.file, encoding="utf-8") as fh:
        body = json.load(fh)
    if ns.name:
        body["name"] = ns.name
    if ns.unit:
        body["unit"] = ns.unit
    if not body.get("name"):
        body["name"] = os.path.splitext(os.path.basename(ns.file))[0]
    result = client.request("POST", "/api/import/models", body)
    if result.get("url", "").startswith("/"):
        result["url"] = client.base_url + result["url"]
    render(result, ns.json)
    return 0


def _read_lives(path: str, time_column: str | None, censor_column: str | None, count_column: str | None):
    """A CSV's failure times (and censoring flags / counts) as lists."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise ReliafyError(f"{path} has no rows.")
    cols = list(rows[0])

    def number(text):
        try:
            v = float(text)
        except (TypeError, ValueError):
            return None
        return v if math.isfinite(v) else None

    def numeric(c):
        # A number column with a few bad cells ("n/a", a note) is still the time column; its bad rows are
        # named below rather than the column being passed over.
        filled = [r[c] for r in rows if (r[c] or "").strip()]
        return bool(filled) and sum(number(v) is not None for v in filled) > len(filled) / 2

    time_column = time_column or next((c for c in cols if numeric(c)), None)
    if time_column not in cols:
        raise ReliafyError(f"No time column {time_column!r} in {path} (columns: {', '.join(cols)}).")
    if censor_column is None:
        censor_column = next((c for c in cols if c.lower() in ("c", "censored", "censor", "censoring")
                              and c != time_column), None)
    if censor_column is None:
        # A column like "failed" is a flag the other way round as often as not:
        # never guess its meaning.
        flag = next((c for c in cols if c != time_column and c.lower().strip() in (
            "failed", "failure", "fail", "event", "status", "flag", "suspended", "running")), None)
        if flag:
            raise ReliafyError(
                f"Column {flag!r} looks like a censoring flag. Say how to read it: --censor-column {flag} "
                f"(Reliafy reads 0 = failed, 1 = still running), adding --c-invert if 1 means failed.")
    data, censored, counts = [], [], []
    bad: dict[str, list[str]] = {}

    def problem(col, n, text):
        text = (text or "").strip()
        bad.setdefault(col, []).append(f"row {n:,} ({'blank' if not text else repr(text)})")

    for n, r in enumerate(rows, start=1):  # rows from 1 under the header, as the server names them
        if not any((v or "").strip() for v in r.values() if isinstance(v, str)):
            continue  # a wholly blank row is no unit (the server drops it too)
        t = number(r[time_column])
        if t is None:
            problem(time_column, n, r[time_column])
        if censor_column:
            raw = (r[censor_column] or "").strip()
            c = number(raw) if raw else 0.0
            if c is None or c != int(c):
                problem(censor_column, n, raw)
            elif t is not None:
                censored.append(int(c))
        if count_column:
            raw = (r[count_column] or "").strip()
            k = number(raw) if raw else 1.0
            if k is None or k != int(k) or k <= 0:
                problem(count_column, n, raw)
            elif t is not None:
                counts.append(int(k))
        if t is not None:
            data.append(t)
    if bad:
        parts = []
        for col, cells in bad.items():
            shown = ", ".join(cells[:20]) + (f" and {len(cells) - 20:,} more" if len(cells) > 20 else "")
            what = "no number" if col == time_column else "no usable value"
            parts.append(f"{'One row has' if len(cells) == 1 else f'{len(cells):,} rows have'} {what} in "
                         f"{col!r}: {shown}.")
        raise ReliafyError(" ".join(parts) + f" Fill them in or leave those rows out of {path}, then run fit "
                           "again.")
    return data, (censored or None), (counts or None), time_column, censor_column


def cmd_fit(client: Client, ns) -> int:
    data, censored, counts, tcol, ccol = _read_lives(ns.file, ns.time_column, ns.censor_column, ns.count_column)
    if not ns.json:
        print(f"Fitting {len(data)} rows: times from {tcol!r}"
              + (f", censoring from {ccol!r} (0 = failed, 1 = still running" + (", inverted" if ns.c_invert else "")
                 + ")" if ccol else ", all failures") + ".", file=sys.stderr)
    result = client.fit(data, distribution=ns.dist, censored=censored, counts=counts,
                        c_invert=True if ns.c_invert else None, unit=ns.unit, save_as=ns.save,
                        criterion=ns.criterion)
    render(result, ns.json)
    return 0


def cmd_upload(client: Client, ns) -> int:
    if ns.notation is not None:
        if ns.file or ns.measurements_for or ns.sheet:
            raise ReliafyError("upload --notation takes the lives as text: leave out the file, --sheet and "
                               "--measurements-for.")
        if not ns.name or not ns.unit:
            raise ReliafyError('upload --notation needs --name and --unit, e.g. reliafy upload --notation '
                               '"120, 310, [400, 450], 1000+" --name "Pump seals" --unit hours.')
        render(client.upload_notation(ns.notation, name=ns.name, unit=ns.unit,
                                      library_id=getattr(ns, "library_id", None)), ns.json)
        return 0
    if not ns.file:
        raise ReliafyError("upload needs a file (CSV or .xlsx), or --notation \"120, 310, 1000+\" for typed lives.")
    if ns.measurements_for:
        render(client.add_measurements(ns.measurements_for, ns.file, sheet=ns.sheet), ns.json)
    else:
        reading = {k: v for k, v in (("x_col", ns.x_col), ("xl_col", ns.xl_col), ("xr_col", ns.xr_col),
                                     ("c_col", ns.c_col), ("n_col", ns.n_col), ("tl_col", ns.tl_col),
                                     ("tr_col", ns.tr_col), ("i_col", ns.i_col), ("m_col", ns.m_col),
                                     ("e_col", ns.e_col), ("s_col", ns.s_col), ("unit", ns.unit),
                                     ("c_invert", True if ns.c_invert else None),
                                     ("one_stream", True if getattr(ns, "one_stream", False) else None),
                                     ("record_end", getattr(ns, "record_end", None)),
                                     ("z_cols", [c.strip() for c in ns.z_cols.split(",") if c.strip()]
                                      if ns.z_cols is not None else None),
                                     ("layout", getattr(ns, "layout", None)),
                                     ("library_id", getattr(ns, "library_id", None))) if v is not None}
        if reading.get("layout") and not ns.unit:
            raise ReliafyError("upload --layout warranty needs --unit: the length of one period (months, weeks…).")
        render(client.upload_dataset(ns.file, name=ns.name, sheet=ns.sheet, **reading), ns.json)
    return 0


def cmd_import(client: Client, ns) -> int:
    if ns.what == "rbd":
        # Sent only when asked for, so a server without the option still takes the plain import.
        extra = {"as_fault_tree": True} if getattr(ns, "as_fault_tree", False) else {}
        result = client.import_rbd(ns.file, name=ns.name, format=ns.format, **extra)
    elif ns.what == "rcm":
        if not ns.position:
            raise ReliafyError("import rcm needs --position POSITION_ID.")
        result = client.import_rcm(ns.file, ns.position, sheet=ns.sheet, dry_run=ns.dry_run)
    else:
        result = client.import_excel(ns.file, target=ns.target, sheet=ns.sheet, name=ns.name,
                                     position_id=ns.position)
    render(result, ns.json)
    return 0


def _expand(patterns: list[str]) -> list[str]:
    files: list[str] = []
    for pat in patterns:
        hits = sorted(glob.glob(os.path.expanduser(pat))) if any(ch in pat for ch in "*?[") else [pat]
        files.extend(hits or [pat])
    return files


def cmd_photo(client: Client, ns) -> int:
    if ns.verb != "add":
        return _photo_links(client, ns)
    if not ns.to:
        raise ReliafyError("photo add needs --to TARGET_ID.")
    files = _expand(ns.files)
    failed = 0
    results = []
    for path in files:
        try:
            out = client.add_photo(path, ns.to, ns.caption)
            photo = out.get("photo") or {}
            results.append({"file": path, "ok": True, "photo_id": photo.get("id"), "detail": ""})
        except (ReliafyError, OSError) as exc:
            if isinstance(exc, ServerTooOld):
                raise
            failed += 1
            results.append({"file": path, "ok": False, "photo_id": None,
                            "detail": str(getattr(exc, "detail", None) or exc)})
    if ns.json:
        render(results, True)
    else:
        table(results)
        print(f"\n{len(files) - failed} of {len(files)} added.")
    return 1 if failed else 0


def _photo_links(client: Client, ns) -> int:
    """photo link / move / unlink: maintenance attachments.link_photo,
    move_photo and unlink_photo for each photo id."""
    if ns.verb == "unlink":
        if not ns.from_id:
            raise ReliafyError("photo unlink needs --from TARGET_ID.")
    elif not ns.to:
        raise ReliafyError(f"photo {ns.verb} needs --to TARGET_ID.")
    results = []
    for photo_id in ns.files:
        if ns.verb == "unlink":
            out = client.call("maintenance", "attachments.unlink_photo", photo_id=photo_id, target_id=ns.from_id)
        else:
            out = client.call("maintenance", f"attachments.{ns.verb}_photo", photo_id=photo_id, target_id=ns.to,
                              from_id=ns.from_id if ns.verb == "move" else None)
        results.append({"photo_id": photo_id, "on": ", ".join(t.get("name") or t["id"] for t in out.get("on", []))})
    render(results, ns.json)
    return 0


def cmd_document(client: Client, ns) -> int:
    """document add FILE.pdf … (kept on an item, a position or a class) and
    document get ID (saved as a file)."""
    if ns.verb == "get":
        if len(ns.files) != 1:
            raise ReliafyError("document get takes one document id.")
        path = client.download_document(ns.files[0], ns.output)
        render({"document_id": ns.files[0], "saved_to": path}, ns.json)
        return 0
    if bool(ns.to) == bool(ns.position_class):
        raise ReliafyError("document add needs --to ITEM_OR_POSITION_ID or --class POSITION_CLASS (one of them).")
    if ns.output:
        raise ReliafyError("-o is for document get.")
    files = _expand(ns.files)
    failed = 0
    results = []
    for path in files:
        try:
            doc = client.add_document(path, ns.to, position_class=ns.position_class,
                                      title=ns.title if len(files) == 1 else None, kind=ns.kind)
            results.append({"file": path, "ok": True, "document_id": doc.get("id"), "detail": ""})
        except (ReliafyError, OSError) as exc:
            if isinstance(exc, ServerTooOld):
                raise
            failed += 1
            results.append({"file": path, "ok": False, "document_id": None,
                            "detail": str(getattr(exc, "detail", None) or exc)})
    if ns.json:
        render(results, True)
    else:
        table(results)
        print(f"\n{len(files) - failed} of {len(files)} added.")
    return 1 if failed else 0


def cmd_capture(client: Client, ns) -> int:
    """capture new / list / get / status / keep / unkeep / delete / download:
    field reports (notes, photos, sound recordings and PDFs from the field)."""
    verb, args = ns.verb, ns.args
    if verb == "new":
        notes = ns.notes or ""
        files = []
        for path in _expand(args):
            if path.lower().endswith((".txt", ".md")):  # a text file is the notes
                with open(path, encoding="utf-8") as fh:
                    notes = (notes + "\n\n" + fh.read()).strip()
            else:
                files.append(path)
        out = client.new_capture(notes, files, about=ns.about or [], capture_id=ns.id)
        if ns.json:
            render(out, True)
        else:
            counts = out.get("counts") or {}
            print(f"{out['title']} ({out['id']}): {counts.get('photo', 0)} photos, {counts.get('audio', 0)} sound "
                  f"recordings, {counts.get('file', 0)} files. Its content is kept until {out.get('expires_on')}.")
        return 0
    if verb == "list":
        if args:
            raise ReliafyError("capture list takes no ids (use --status, --mine, --about).")
        out = client.captures(ns.status, ns.mine, (ns.about or [None])[0], ns.limit)
        if ns.json:
            render(out, True)
        else:
            table([{"number": r["number"], "id": r["id"], "status": r["status"], "taken_at": r["taken_at"],
                    "by": r["by_name"], "about": ", ".join(a["name"] or a["id"] for a in r["about"]),
                    "photos": r["counts"]["photo"], "sound": r["counts"]["audio"],
                    "notes": r["notes_preview"][:60]} for r in out["reports"]], max_cols=9)
        return 0
    if verb == "download":
        if len(args) != 2 or not ns.output:
            raise ReliafyError("capture download takes REPORT_ID ATTACHMENT_ID -o FILE.")
        render({"saved_to": client.download_capture_media(args[0], args[1], ns.output)}, ns.json)
        return 0
    if len(args) != 1:
        raise ReliafyError(f"capture {verb} takes one report id.")
    if verb == "get":
        out = client.capture(args[0])
    elif verb == "status":
        if not ns.status:
            raise ReliafyError("capture status needs --status new, parsed or done.")
        out = client.set_capture_status(args[0], ns.status, ns.note)
    elif verb in ("keep", "unkeep"):
        out = client.keep_capture(args[0], verb == "keep")
    else:
        out = client.delete_capture(args[0])
    render(out, ns.json)
    return 0


def _push_history(client: Client, ns) -> dict:
    """A CSV file, or a JSON one: a list of rows, or {"rows": [...], "profile"?: ...}."""
    if not ns.file.lower().endswith(".json"):
        return client.push_history(file=ns.file, profile=ns.profile, dry_run=ns.dry_run)
    with open(ns.file, encoding="utf-8") as fh:
        body = json.load(fh)
    rows = body.get("rows") if isinstance(body, dict) else body
    if not isinstance(rows, list):
        raise ReliafyError(f"{ns.file} should hold a list of rows, or " + '{"rows": [...]}.')
    saved = body.get("profile") if isinstance(body, dict) else None
    return client.push_history(rows, profile=ns.profile or saved, dry_run=ns.dry_run)


def cmd_ingest(client: Client, ns) -> int:
    if ns.what == "usage":
        if not ns.fleet:
            raise ReliafyError("ingest usage needs --fleet FLEET_ID.")
        result = client.push_usage(ns.fleet, file=ns.file)
    elif ns.what == "readings":
        result = client.push_readings(file=ns.file)
    elif ns.what == "history":
        result = _push_history(client, ns)
    elif ns.what == "snapshot":
        result = client.push_snapshot(file=ns.file)
    elif ns.what == "measurements":
        if not ns.fleet:
            raise ReliafyError("ingest measurements needs --fleet FLEET_ID.")
        result = client.push_measurements(ns.fleet, file=ns.file)
    else:
        if not ns.dataset:
            raise ReliafyError("ingest lives needs --dataset DATASET_ID.")
        result = client.push_lives(ns.dataset, file=ns.file, refit=not ns.no_refit)
    render(result, ns.json)
    return 0


def cmd_apply(client: Client, ns) -> int:
    """apply FILE.json: a list of maintenance operations (or {operations: [...]})
    as one maintenance apply call. A dry run unless --run; the per-operation
    results as a table, and the undo list written beside the file."""
    with open(ns.file, encoding="utf-8") as fh:
        body = json.load(fh)
    operations = body.get("operations") if isinstance(body, dict) else body
    if not isinstance(operations, list):
        raise ReliafyError(f"{ns.file} should hold a list of operations, or " + '{"operations": [...]}.')
    result = client.apply(operations, dry_run=not ns.run, on_error=ns.on_error, idempotency_key=ns.key)
    if ns.json:
        render(result, True)
    else:
        summary = {k: v for k, v in result.items() if k not in ("results", "undo", "irreversible")}
        render(summary, False)
        rows = [{k: r.get(k) for k in ("index", "ref", "do", "status", "id", "error")} for r in result.get("results", [])]
        if rows:
            print(f"\nresults ({len(rows)}):")
            table(rows)
    undo = result.get("undo")
    if undo and ns.run:
        path = os.path.splitext(ns.file)[0] + ".undo.json"
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"operations": undo}, fh, indent=2)
        if not ns.json:
            print(f"\nTo undo it: reliafy apply {path} --run")
    return 0 if result.get("ok") else 1


def _phase(text: str) -> dict:
    """ "Take-off:0.2" as {name, duration}."""
    name, sep, value = text.rpartition(":")
    try:
        duration = float(value)
    except ValueError:
        duration = None
    if not sep or not name.strip() or duration is None:
        raise ReliafyError(f'--phase {text!r}: give it as NAME:DURATION, e.g. --phase "Take-off:0.2".')
    return {"name": name.strip(), "duration": duration}


def cmd_mission(client: Client, ns) -> int:
    """mission create | list | get: a mission on a maintenance position."""
    if ns.verb == "list":
        if not ns.position:
            raise ReliafyError("mission list needs --position POSITION_ID.")
        got = client.missions(ns.position)
        rows = [{"rbd_id": (row.get("rbd") or {}).get("id"), "mission_id": x.get("id"), "name": x.get("name"),
                 "phases": x.get("phases"), "length": x.get("duration"), "unit": x.get("unit"),
                 "chance": (x.get("result") or {}).get("reliability")}
                for row in got.get("links") or [] for x in row.get("missions") or []]
        render(got if ns.json else rows, ns.json)
        return 0
    if ns.verb == "get":
        if not ns.rbd_id:
            raise ReliafyError("mission get needs the mission's RBD id (mission list shows it).")
        got = client.mission_answers(ns.rbd_id, ns.mission or "mission")
        if ns.json:
            render(got, True)
            return 0
        summary = (got.get("answers") or {}).get("summary") or {}
        result = got.get("result") or {}
        render({"name": got.get("name"), "chance": summary.get("chance", result.get("mission_reliability")),
                "clock": summary.get("clock"), "length": summary.get("length"),
                "message": (got.get("answers") or {}).get("message") or result.get("message"),
                "phases": [{"name": p.get("name"), "duration": p.get("duration"),
                            "reliability_at_end": p.get("reliability_at_end")} for p in result.get("phases") or []]},
               False)
        return 0
    if not ns.position:
        raise ReliafyError("mission create needs --position POSITION_ID.")
    calendar = None
    if ns.duty:
        try:
            h, d = (float(x) for x in ns.duty.split(","))
        except ValueError:
            raise ReliafyError("--duty is HOURS_A_DAY,DAYS_A_WEEK, e.g. --duty 8,5.") from None
        calendar = {"hours_per_day": h, "days_per_week": int(d)}
    phases = [_phase(p) for p in ns.phase] if ns.phase else None
    got = client.save_mission(ns.position, name=ns.name, ref=ns.ref, phases=phases, length=ns.length,
                              length_unit=ns.length_unit, clock=ns.clock, label=ns.hours_called,
                              rbd_id=ns.rbd_id_opt or ns.rbd_id, link_id=ns.runs_on, tree=True if ns.tree else None, start=ns.start,
                              calendar=calendar, starting_state=ns.starting_state)
    if ns.json:
        render(got, True)
        return 0
    m = got.get("mission") or {}
    m["unit"] = (m.get("setup") or {}).get("label") or m.get("unit")
    print(f"{'Made' if got.get('created') else 'Changed'} “{m.get('name')}” on its own RBD {got['rbd']['id']}: "
          f"{m.get('phases')} phases, {float(m.get('duration') or 0):g} {m.get('unit') or ''} in all.".replace(" .", "."))
    for note in got.get("notes") or []:
        print(f"  {note}")
    if got.get("url"):
        print(got["url"])
    return 0


def builtin_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="reliafy", description="Reliafy from the command line: every tool action, files, photos, documents "
                                    "and ingest.",
        epilog="Any tool action: reliafy <tool> <action> --arg value … (reliafy tools lists them; add --help).",
        formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    p.add_argument("--version", action="version", version=f"reliafy-client {_version()}")
    _global_options(p)
    sub = p.add_subparsers(dest="command", metavar="command")

    def add(name, fn, help_):
        sp = sub.add_parser(name, help=help_, description=help_, allow_abbrev=False)
        _global_options(sp, defaults=False)
        sp.set_defaults(fn=fn)
        return sp

    sp = add("login", cmd_login, "Save an API token (and server) for later commands.")
    add("logout", cmd_logout, "Forget the saved token.")
    add("whoami", cmd_whoami, "Your account and plan.")
    sp = add("tools", cmd_tools, "List every tool and action you may call.")
    add("spec", cmd_spec, "Print the server's OpenAPI spec.")
    sp = add("call", cmd_call, "Call a tool action with JSON arguments.")
    sp.add_argument("tool")
    sp.add_argument("action", nargs="?")
    sp.add_argument("--args", help="The arguments as a JSON object.")
    sp.add_argument("--no-wait", action="store_true")
    sp = add("push", cmd_push, "Push a model from a JSON file: {distribution, params | data, name?, unit?}.")
    sp.add_argument("file")
    sp.add_argument("--name")
    sp.add_argument("--unit")
    sp = add("fit", cmd_fit, "Fit a life distribution to a CSV of times (0 = failed, 1 = still running).")
    sp.add_argument("file")
    sp.add_argument("--dist", help="weibull, lognormal, exponential, … (default: the best fit).")
    sp.add_argument("--time-column")
    sp.add_argument("--censor-column")
    sp.add_argument("--count-column")
    sp.add_argument("--c-invert", action="store_true", help="The censor column uses 1 = failed.")
    sp.add_argument("--criterion", choices=["aic", "aic_c", "bic", "neg_ll"],
                    help="With the best fit: the score the distributions are ranked by (default aic).")
    sp.add_argument("--unit")
    sp.add_argument("--save", metavar="NAME", help="Save the model under this name.")
    sp = add("upload", cmd_upload, "Upload a CSV or .xlsx file as a dataset, or as a dataset's measurements; "
                                   "or type a few lives in with --notation.")
    sp.add_argument("file", nargs="?")
    sp.add_argument("--notation", metavar="TEXT",
                    help='Lives typed as text instead of a file: "120, 310, [400, 450], 1000+" (1000+ still '
                         "running, [a, b] failed in a window, <50 failed before 50, 3*200 three alike); one "
                         '"P1: 120, 310, 1000+" history per line for repairable data. Needs --name and --unit.')
    sp.add_argument("--name")
    sp.add_argument("--sheet")
    sp.add_argument("--measurements-for", metavar="DATASET_ID",
                    help="Add the file as this dataset's measurements (readings: unit id, age, value) instead.")
    # The dataset's reading: which column is which. Any left out are guessed (the answer says how).
    for role, words in (("x", "x: the value when each unit failed or was removed"),
                        ("xl", "the start of x's range"), ("xr", "the end of x's range"),
                        ("c", "c: failed (0) or still running (1)"), ("n", "n: how many units a row stands for"),
                        ("tl", "tl: observed only from this value"), ("tr", "tr: observed only up to this value"),
                        ("i", "i: which item each row belongs to"), ("m", "m: a measured value"),
                        ("e", "e: the failure mode"), ("s", "s: the state during the row (multi-state)")):
        sp.add_argument(f"--{role}-col", dest=f"{role}_col", metavar="COLUMN", help=f"The column for {words}.")
    sp.add_argument("--z-cols", metavar="A,B", help="The covariates (Z), comma-separated; \"\" for none.")
    sp.add_argument("--c-invert", action="store_true", help="The c column's 0/1 codes use 1 = failed.")
    sp.add_argument("--one-stream", dest="one_stream", action="store_true",
                    help="No item column: every row is one stream of events (one system); tags it repairable.")
    sp.add_argument("--record-end", dest="record_end", type=float, metavar="X",
                    help="Repairable data: where observation stopped, in x's unit (216000); later fits use it.")
    sp.add_argument("--unit", help="x's unit (hours, cycles, km…).")
    sp.add_argument("--layout", choices=["warranty", "warranty_age"],
                    help="The file is a warranty table (Nevada chart): one row per shipment, its label, units "
                         "shipped, then its returns in each period. warranty: the columns are calendar periods "
                         "(the staircase); warranty_age: periods in service. Needs --unit (one period).")
    sp.add_argument("--library-id", dest="library_id", metavar="LIBRARY_ID",
                    help="Also add the dataset to this library of yours, as a snapshot.")
    sp = add("import", cmd_import, "Import a diagram file (rbd), an .xlsx workbook (excel), or an RCM worksheet "
                                   "or task plan, CSV or .xlsx, onto a maintenance position (rcm).")
    sp.add_argument("what", choices=["rbd", "excel", "rcm"])
    sp.add_argument("file")
    sp.add_argument("--name")
    sp.add_argument("--format", help="rbd: blocksim, openpsa, galileo, excel or repyability (default: detected).")
    sp.add_argument("--as-fault-tree", dest="as_fault_tree", action="store_true",
                    help="rbd, Open-PSA or Galileo only: save each top event as a fault tree instead of an RBD "
                         "(keeps NOT gates and dynamic gates).")
    sp.add_argument("--target", help="excel: dataset, rcm or rbd.")
    sp.add_argument("--sheet")
    sp.add_argument("--position", help="rcm, or excel --target rcm: add the worksheet (.xlsx or .csv) to this "
                                       "maintenance position's RCM (required). Only adds.")
    sp.add_argument("--dry-run", dest="dry_run", action="store_true", help="rcm: preview it; nothing written.")
    sp = add("photo", cmd_photo, "Add photos to a maintenance position, item, location or work order; link a "
                                 "photo to another one too, move it, or unlink it.")
    sp.add_argument("verb", choices=["add", "link", "move", "unlink"])
    sp.add_argument("files", nargs="+", help="add: image files (globs work; JPEG, PNG, WebP, HEIC). "
                                             "link, move, unlink: photo ids.")
    sp.add_argument("--to", help="The position, item, location or work order id.")
    sp.add_argument("--from", dest="from_id", help="unlink: where to take it off. move: only off this one "
                                                   "(default: off everywhere else).")
    sp.add_argument("--caption")
    sp = add("document", cmd_document, "Keep PDFs on a maintenance item, position or position class, or save "
                                       "one to a file.")
    sp.add_argument("verb", choices=["add", "get"])
    sp.add_argument("files", nargs="+", help="add: PDF files (globs work; at most 20 MB each). get: a document id.")
    sp.add_argument("--to", help="add: the item or position id.")
    sp.add_argument("--class", dest="position_class", help="add: a position class (instead of --to).")
    sp.add_argument("--title", help="add: the title (one file; default: the file name).")
    sp.add_argument("--kind", choices=["manual", "datasheet", "invoice", "drawing", "certificate", "other"])
    sp.add_argument("-o", "--output", help="get: where to save it (default: its own file name).")
    sp = add("capture", cmd_capture, "Field reports (Reliafy Maintenance): send notes, photos, sound recordings "
                                     "and PDFs as one report; list, read, mark and delete them.")
    sp.add_argument("verb", choices=["new", "list", "get", "status", "keep", "unkeep", "delete", "download"])
    sp.add_argument("args", nargs="*", help="new: files (globs work; a .txt or .md file is the notes; photos, "
                                            "sound recordings, PDFs). get, status, keep, unkeep, delete: a report "
                                            "id. download: a report id and an attachment id.")
    sp.add_argument("--about", action="append", help="new: a position, location, item or work order id it is "
                                                     "about (repeat for more). list: only reports about this id.")
    sp.add_argument("--notes", help="new: the notes, as text.")
    sp.add_argument("--id", help="new: the report's id (a UUID), to carry on a report that was interrupted.")
    sp.add_argument("--status", choices=["new", "parsed", "done"], help="status: the new status. list: a filter.")
    sp.add_argument("--note", help="status: a note on what was done with it.")
    sp.add_argument("--mine", action="store_true", help="list: only reports you made.")
    sp.add_argument("--limit", type=int)
    sp.add_argument("-o", "--output", help="download: where to save it.")
    sp = add("ingest", cmd_ingest, "Push usage, readings, maintenance history, measurements or life data from a CSV file, "
                                   "or a signal snapshot from a JSON file.")
    sp.add_argument("what", choices=["usage", "readings", "history", "snapshot", "measurements", "lives"])
    sp.add_argument("file")
    sp.add_argument("--fleet")
    sp.add_argument("--dataset")
    sp.add_argument("--no-refit", action="store_true")
    sp.add_argument("--profile", help="history: the name of a mapping saved in the app, which says how to read the file.")
    sp.add_argument("--dry-run", action="store_true", dest="dry_run", help="history: check every row and say what would "
                                                                           "be made, without writing it.")
    sp = add("mission", cmd_mission, "Missions on a maintenance position: make or change one (a re-run with the "
                                     "same --ref or name changes it), list them, or read its answers.")
    sp.add_argument("verb", choices=["create", "list", "get"])
    sp.add_argument("rbd_id", nargs="?", help="get: the mission's RBD id (mission list shows it).")
    sp.add_argument("--position", help="create, list: the position id.")
    sp.add_argument("--name", help='create: its name, e.g. "10 flight-hour sortie".')
    sp.add_argument("--ref", help="create: your own key for it; the same ref again changes that mission.")
    sp.add_argument("--rbd-id", dest="rbd_id_opt", metavar="RBD_ID", help="create: change this mission (its RBD id).")
    sp.add_argument("--clock", choices=["operating", "calendar"], help="create: operating time (default) or calendar.")
    sp.add_argument("--hours-called", dest="hours_called", metavar="LABEL",
                    help='create: what its operating hours are called, e.g. "flight hours".')
    sp.add_argument("--length", type=float, help="create: its length, in --length-unit.")
    sp.add_argument("--length-unit", dest="length_unit",
                    choices=["hours", "cycles", "km", "days", "weeks", "months", "years"],
                    help="create: the length's and phases' unit (default hours; months on calendar time).")
    sp.add_argument("--phase", action="append", metavar="NAME:DURATION",
                    help='create: a phase, in order (repeat): --phase "Take-off:0.2" --phase "Transit:2".')
    sp.add_argument("--runs-on", dest="runs_on", metavar="LINK_ID",
                    help="create: a model row of the position, or a saved RBD at or below it, to fly it on.")
    sp.add_argument("--tree", action="store_true", help="create: build it from the positions inside.")
    sp.add_argument("--start", help="create, calendar time: now or YYYY-MM-DD.")
    sp.add_argument("--duty", metavar="H,D", help="create, calendar time: its own duty, hours a day and days a week.")
    sp.add_argument("--from", dest="starting_state", choices=["new", "today"],
                    help="create: blocks start new, or at their items' ages today.")
    sp.add_argument("--mission", help="get: a named mission of the RBD (default its own).")
    sp = add("apply", cmd_apply, "Run a JSON file of Reliafy Maintenance operations as one maintenance apply "
                                 "call: a dry run unless --run.")
    sp.add_argument("file", help="A JSON list of {do, args, ref?, confirm?}, or {operations: [...]}.")
    sp.add_argument("--run", action="store_true", help="Write the changes (default: a dry run).")
    sp.add_argument("--on-error", choices=["stop", "continue"], dest="on_error")
    sp.add_argument("--key", help="An idempotency key: the same key and file within 24 hours isn't run twice.")
    return p


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    client = Client()
    try:
        # Global options may come first: take them off to find the command.
        pre = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
        _global_options(pre)
        known, rest = pre.parse_known_args(argv)
        _apply_globals(client, known)
        command = rest[0] if rest else None
        if command == "models" and len(rest) > 1 and rest[1] == "list":
            ns = argparse.Namespace(json=known.json or "--json" in rest[2:])
            render(client.list("models"), ns.json)
            return 0
        if command and not command.startswith("-") and command not in BUILTINS:
            spec = load_spec(client)
            ops = operations(spec)
            tools = {t for t, _ in ops}
            if command not in tools:
                spec = load_spec(client, refresh=True)
                ops = operations(spec)
                tools = {t for t, _ in ops}
            if command not in tools:
                print(f"reliafy: no command or tool '{command}'. Run reliafy tools to list them.", file=sys.stderr)
                return 2
            action = rest[1] if len(rest) > 1 and not rest[1].startswith("-") else None
            if (command, action) not in ops:
                actions = sorted(a for t, a in ops if t == command and a)
                if not actions and (command, None) in ops:
                    return run_tool(client, spec, command, None, rest[1:], known.json)
                print(f"usage: reliafy {command} {{{','.join(actions)}}} [--arg value …]\n"
                      f"reliafy {command}: choose an action (add --help after one for its arguments).",
                      file=sys.stderr)
                return 2
            return run_tool(client, spec, command, action, rest[2:] if action else rest[1:], known.json)
        parser = builtin_parser()
        ns = parser.parse_args(argv)
        if not getattr(ns, "fn", None):
            parser.print_help()
            return 0
        _apply_globals(client, ns)
        return ns.fn(client, ns)
    except ReliafyError as exc:
        print(f"reliafy: {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"reliafy: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:  # pragma: no cover
        return 130


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
