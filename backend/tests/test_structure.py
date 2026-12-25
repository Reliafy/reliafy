"""Structure checks: how long a source file may be, and which parts of the
backend may import which.

Both checks compare the code with ``structure_baseline.json`` beside this
file, which lists what was already over the line when the checks were added:

- ``oversize``: file -> the most lines it may have. A listed file may shrink,
  never grow. When it shrinks, lower its number; when it is at or under
  ``MAX_LINES``, remove it.
- ``imports``: ``"importer -> imported module"`` pairs that break an import
  rule today. Remove a pair when its import goes.

An entry that no longer applies fails the test, so the lists only get shorter.
Nothing here is a reason to add an entry: split the file, or move the code to
the layer both sides may import.
"""
from __future__ import annotations

import ast
import fnmatch
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASELINE = Path(__file__).with_name("structure_baseline.json")

#: The most lines a source file may have.
MAX_LINES = 1500

#: Directories skipped when walking the tree without git.
_SKIP_DIRS = {"node_modules", "__pycache__", "dist", "build", ".git", ".venv", "venv", "env", ".claude"}


def _baseline() -> dict:
    return json.loads(BASELINE.read_text(encoding="utf-8"))


def _tracked_files() -> list[str]:
    """Every tracked file, as a path from the repo root. Without git (a source
    archive), every file found by walking the source directories."""
    try:
        done = subprocess.run(["git", "ls-files", "-z", "--", "backend", "python", "frontend/src"],
                              cwd=ROOT, capture_output=True, text=True, timeout=30)
        if done.returncode == 0 and done.stdout:
            return [p for p in done.stdout.split("\0") if p and (ROOT / p).is_file()]
    except (OSError, subprocess.SubprocessError):
        pass
    found = []
    for top in ("backend", "python", "frontend/src"):
        for folder, dirs, files in os.walk(ROOT / top):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
            found += [(Path(folder) / f).relative_to(ROOT).as_posix() for f in files]
    return sorted(found)


# ---- File size ------------------------------------------------------------------------

def _is_sized(path: str) -> bool:
    """Whether the size limit covers this file: backend and client Python (not
    the tests), and the frontend's own code and styles (not its tests, the
    written content or the generated tokens)."""
    if path.endswith(".py"):
        return (path.startswith(("backend/", "python/"))) and not path.startswith("backend/tests/")
    if path.startswith("frontend/src/") and path.endswith((".js", ".jsx", ".css")):
        return not (fnmatch.fnmatch(path, "*.test.js") or path.startswith("frontend/src/content/")
                    or path == "frontend/src/tokens.css")
    return False


def _line_count(path: str) -> int:
    return len((ROOT / path).read_text(encoding="utf-8", errors="replace").splitlines())


def test_no_source_file_is_longer_than_the_limit():
    allowed = _baseline()["oversize"]
    sizes = {p: _line_count(p) for p in _tracked_files() if _is_sized(p)}
    assert sizes, "found no source files to measure"
    problems = []
    for path, lines in sorted(sizes.items()):
        if path in allowed and lines > allowed[path]:
            problems.append(f"{path} has {lines} lines, more than the {allowed[path]} it is allowed: it may shrink, "
                            "never grow. Split it.")
        elif path not in allowed and lines > MAX_LINES:
            problems.append(f"{path} has {lines} lines, over the limit of {MAX_LINES}. Split it.")
    for path in sorted(allowed):
        if path not in sizes:
            problems.append(f"{path} is listed in the baseline but is gone or no longer measured: remove its entry.")
        elif sizes[path] <= MAX_LINES:
            problems.append(f"{path} now has {sizes[path]} lines, within the limit of {MAX_LINES}: remove its entry.")
    assert not problems, ("\n".join(problems) + f"\n(the entries are under \"oversize\" in "
                          f"{BASELINE.relative_to(ROOT).as_posix()}; lower one when its file shrinks)")


# ---- Import boundaries ----------------------------------------------------------------

def _backend_modules(files: list[str]) -> set[str]:
    """The dotted name of every module and package under backend/."""
    names = set()
    for path in files:
        if path.startswith("backend/") and path.endswith(".py"):
            parts = path[:-3].split("/")
            if parts[-1] == "__init__":
                parts = parts[:-1]
            for n in range(1, len(parts) + 1):
                names.add(".".join(parts[:n]))
    return names


def _imports(path: str, modules: set[str]) -> set[str]:
    """Every ``backend`` module this file imports, anywhere in it (inside
    functions too, and imports by name given as a plain string).
    ``from backend.x import y`` counts as ``backend.x.y`` when that is a module,
    otherwise as ``backend.x``."""
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"), filename=path)
    package = path[:-3].split("/")
    package = package[:-1]  # the package a relative import starts from
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package[:len(package) - (node.level - 1)]
                source = ".".join(base + ([node.module] if node.module else []))
            else:
                source = node.module or ""
            for a in node.names:
                full = f"{source}.{a.name}"
                found.add(full if full in modules else source)
        elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant) and isinstance(
                node.args[0].value, str):
            # __import__("backend.x") and importlib.import_module("backend.x")
            called = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
            if called in ("__import__", "import_module"):
                found.add(node.args[0].value)
    return {name for name in found if name == "backend" or name.startswith("backend.")}


def _within(name: str, *packages: str) -> bool:
    return any(name == p or name.startswith(p + ".") for p in packages)


#: Modules directly under backend/ that are entry points or the MCP layer; every
#: other backend/*.py is a statistics or shared helper module.
_TOP_LEVEL_NOT_STATISTICS = {"main.py", "compute_app.py", "mcp_server.py", "mcp_actions.py", "mcp_guide.py",
                             "auth.py"}
#: Modules directly under backend/ that are shared plumbing, not statistics: the database and its
#: indexes, extensions, request limits and local sign-in. They may use services; statistics may not.
_TOP_LEVEL_PLUMBING = {"db.py", "extensions.py", "http_limits.py", "local_accounts.py"}
#: Packages under backend/ that were one statistics module: their modules are held to the same rule.
_STATISTICS_PACKAGES = ("backend/fitting/", "backend/stats/")
#: The only maintenance modules that may reach the MCP server and its tables.
_MAINTENANCE_MCP = {"backend/maintenance/mcp_tools.py", "backend/maintenance/mcp_guide.py",
                    # mcp_tools.py's tables and helpers, in their own modules:
                    "backend/maintenance/mcp_tables.py", "backend/maintenance/mcp_helpers.py"}
#: mcp_tools as a package: every module in it is one of those.
_MAINTENANCE_MCP_PACKAGES = ("backend/maintenance/mcp_tools/",)


def _breaks(importer: str, imported: str) -> str | None:
    """The rule this import breaks, or None."""
    if _within(imported, "backend.tests"):
        return "only the tests import backend.tests"
    if _within(imported, "backend.routers") and not (
            importer.startswith(("backend/routers/", "backend/scripts/"))
            or importer in ("backend/main.py", "backend/compute_app.py")):
        return "only the routers, main.py, compute_app.py and the scripts import backend.routers"
    top_level = importer.count("/") == 1 or importer.startswith(_STATISTICS_PACKAGES)
    if top_level and importer.split("/")[1] not in _TOP_LEVEL_NOT_STATISTICS and _within(
            imported, "backend.maintenance", "backend.mcp_server", "backend.mcp"):
        return ("the modules directly under backend/ never import backend.maintenance, backend.mcp_server or "
                "backend.mcp")
    if top_level and importer.split("/")[1] not in _TOP_LEVEL_NOT_STATISTICS | _TOP_LEVEL_PLUMBING and _within(
            imported, "backend.services"):
        return ("the statistics modules (directly under backend/, backend/fitting/, backend/stats/) never import "
                "backend.services")
    if importer.startswith("backend/services/") and _within(imported, "backend.maintenance"):
        return "backend/services never imports backend.maintenance (maintenance may use services, not the reverse)"
    if importer.startswith("backend/services/") and _within(
            imported, "backend.mcp_server", "backend.mcp", "backend.mcp_actions", "backend.mcp_guide"):
        return "backend/services never imports the MCP layer (mcp_server, the mcp package, mcp_actions, mcp_guide)"
    if importer.startswith("backend/maintenance/") and importer not in _MAINTENANCE_MCP and not (
            importer.startswith(_MAINTENANCE_MCP_PACKAGES)) and _within(
            imported, "backend.mcp_server", "backend.mcp", "backend.mcp_actions"):
        return ("in backend/maintenance only mcp_tools.py (with its mcp_tables.py and mcp_helpers.py) and "
                "mcp_guide.py import mcp_server, the mcp package or mcp_actions")
    return None


def _violations() -> dict[str, str]:
    files = _tracked_files()
    modules = _backend_modules(files)
    found = {}
    for path in files:
        if not (path.startswith("backend/") and path.endswith(".py")) or path.startswith("backend/tests/"):
            continue
        for imported in _imports(path, modules):
            rule = _breaks(path, imported)
            if rule:
                found[f"{path} -> {imported}"] = rule
    return found


def test_imports_stay_inside_their_layers():
    allowed = set(_baseline()["imports"])
    found = _violations()
    new = [f"{pair}: {rule}" for pair, rule in sorted(found.items()) if pair not in allowed]
    stale = sorted(allowed - set(found))
    problems = new + [f"{pair} is listed in the baseline but no longer happens: remove its entry." for pair in stale]
    assert not problems, ("\n".join(problems) + f"\n(the known exceptions are under \"imports\" in "
                          f"{BASELINE.relative_to(ROOT).as_posix()}; move the code rather than add one)")


def test_the_import_rules_catch_what_they_should():
    """The rules themselves, on made-up imports."""
    assert _breaks("backend/services/x.py", "backend.routers.models")
    assert _breaks("backend/mcp_server.py", "backend.routers")
    assert _breaks("backend/routers/x.py", "backend.routers.models") is None
    assert _breaks("backend/main.py", "backend.routers.models") is None
    assert _breaks("backend/scripts/x.py", "backend.routers.models") is None
    assert _breaks("backend/fitting.py", "backend.maintenance.service")
    assert _breaks("backend/fitting.py", "backend.mcp_server")
    assert _breaks("backend/mcp_server.py", "backend.maintenance.mcp_tools") is None
    assert _breaks("backend/services/x.py", "backend.mcp_actions")
    assert _breaks("backend/services/x.py", "backend.services.mcp_server_helpers") is None
    assert _breaks("backend/maintenance/service.py", "backend.mcp_server")
    assert _breaks("backend/maintenance/mcp_tools.py", "backend.mcp_server") is None
    assert _breaks("backend/maintenance/service.py", "backend.maintenance.mcp_guide") is None
    # The core tools' package, backend/mcp/, is held to what backend/mcp_server.py is.
    assert _breaks("backend/mcp/http.py", "backend.routers.ingest")
    assert _breaks("backend/mcp/http.py", "backend.mcp_server") is None
    assert _breaks("backend/mcp_server.py", "backend.mcp.http") is None
    assert _breaks("backend/fitting.py", "backend.mcp.server")
    # The fitting package, backend/fitting/, is held to what backend/fitting.py was.
    assert _breaks("backend/fitting/store.py", "backend.maintenance.service")
    assert _breaks("backend/fitting/dispatch.py", "backend.mcp.server")
    assert _breaks("backend/fitting/files.py", "backend.routers.models")
    assert _breaks("backend/fitting/files.py", "backend.fitting.common") is None
    assert _breaks("backend/services/x.py", "backend.mcp.plans")
    assert _breaks("backend/services/x.py", "backend.mcp")
    assert _breaks("backend/maintenance/service.py", "backend.mcp.context")
    assert _breaks("backend/maintenance/mcp_tools.py", "backend.mcp.registry") is None
    assert _breaks("backend/routers/api_tools.py", "backend.mcp.schemas") is None
    assert _breaks("backend/services/x.py", "backend.tests.test_mcp")
    # backend/stats/ holds statistics modules; backend/maintenance/mcp_tools/ is mcp_tools.py as a package.
    assert _breaks("backend/stats/alt/fit.py", "backend.maintenance.service")
    assert _breaks("backend/stats/alt/fit.py", "backend.mcp.server")
    assert _breaks("backend/stats/alt/fit.py", "backend.stats.alt.common") is None
    assert _breaks("backend/maintenance/mcp_tools/actions/tasks.py", "backend.mcp.registry") is None
    assert _breaks("backend/maintenance/mcp_toolsx.py", "backend.mcp.registry")
    # Statistics never import services; services never import maintenance (the other way is fine).
    assert _breaks("backend/alt.py", "backend.services.strategy")
    assert _breaks("backend/fitting/regression.py", "backend.services.compare_groups")
    assert _breaks("backend/stats/recurrent/data.py", "backend.services.datasets")
    assert _breaks("backend/alt.py", "backend.method_labels") is None
    assert _breaks("backend/db.py", "backend.services.usage") is None
    assert _breaks("backend/main.py", "backend.services.usage") is None
    assert _breaks("backend/services/rcm.py", "backend.maintenance.rcm_decisions")
    assert _breaks("backend/maintenance/service.py", "backend.services.models") is None


def test_the_maintenance_mixins_share_no_method_names():
    """``Maintenance`` is put together from one mixin per area. Two with a method of the same name join without
    a clash in the code or a merge, and one then silently answers for the other."""
    from backend.maintenance.service import Maintenance

    homes: dict[str, list[str]] = {}
    for mixin in Maintenance.__mro__[1:-1]:
        for name in vars(mixin):
            if not name.startswith("__"):
                homes.setdefault(name, []).append(mixin.__name__)
    assert {name: found for name, found in homes.items() if len(found) > 1} == {}
