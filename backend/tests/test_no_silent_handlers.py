"""Nothing goes wrong without a trace: every ``except Exception`` logs, raises,
or says why it must stay quiet.

Use ``left_out`` (part of a result is missing), ``noted`` (carried on with a
fallback), ``client_message`` (the person is told) or a logger. Logging's own
code can't log about itself: it carries ``# quiet: why``.
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEVELS = {"exception", "error", "warning", "info", "critical", "debug"}
#: Each logs the exception it's given or handling.
LOGGED_BY = {"left_out", "part_left_out", "noted", "log_internal", "client_message", "client_reason", "excel_error"}


def _leaves_a_trace(handler: ast.ExceptHandler) -> bool:
    for n in ast.walk(handler):
        if isinstance(n, ast.Raise):
            return True
        if isinstance(n, ast.Call):
            name = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
            if name in LOGGED_BY or (name in LEVELS and isinstance(n.func, ast.Attribute)
                                     and "log" in ast.unparse(n.func.value).lower()):
                return True
    return False


def _broad(handler: ast.ExceptHandler) -> bool:
    if handler.type is None:
        return True
    types = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    return any(ast.unparse(t) in ("Exception", "BaseException") for t in types)


def test_every_broad_handler_leaves_a_trace():
    silent = []
    for path in sorted(ROOT.rglob("*.py")):
        if {"tests", "scripts"} & set(path.parts):
            continue
        source = path.read_text(encoding="utf-8")
        lines = source.split("\n")
        for n in ast.walk(ast.parse(source)):
            if isinstance(n, ast.ExceptHandler) and _broad(n) and "quiet:" not in lines[n.lineno - 1] \
                    and not _leaves_a_trace(n):
                silent.append(f"{path.relative_to(ROOT)}:{n.lineno}")
    assert silent == [], "these catch everything and leave no trace (see backend/optional.py)"
