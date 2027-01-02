"""Results are labelled numbers only (Derryn, 21 Nov and 4 Dec 2026): units,
ranges, method and assumptions, never a sentence that interprets the outcome
or a verdict. Guides may explain what a quantity means; result screens and
API payloads may not.

This guard keeps the phrases earlier passes removed from coming back: none
may appear in the backend's code (services, MCP tools, routers) or in the
frontend's components and helpers, and a few result payloads are checked
directly. Comments, tests and the guides/blog content are not scanned.
"""
import json
import pathlib
import re

from backend.services import strategy as st

ROOT = pathlib.Path(__file__).resolve().parents[2]

#: Interpretations and verdicts that have been removed from results. Add to it, never remove.
BANNED = [
    r"will still fail",
    r"lowers the (long-run )?cost",
    r"already the best",
    r"\bDeteriorating\b",
    r"(β|beta) > 1 means",
    r"could be chance",
    r"unlikely to be chance",
    r"lasts longest",
    r"lasts longer:",
    r"is more reliable than",
    r"No clear difference",
    r"treat this recommendation",
    r"less firm than",
    r"Keep it running",
    r"Replace preventively",
    r"extrapolation means nothing",
    r"pays off:",
    r"costs more downtime than it saves",
    r"costs more than it saves",
    r"costs more than the failures it prevents",
]
_RE = re.compile("|".join(f"(?:{p})" for p in BANNED))


def _code_lines(path: pathlib.Path):
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        s = line.strip()
        if s.startswith(("#", "//", "*", "/*")):
            continue
        yield n, line


def _sources():
    for p in (ROOT / "backend").rglob("*.py"):
        if "tests" not in p.parts:
            yield p
    src = ROOT / "frontend" / "src"
    for p in list(src.rglob("*.js")) + list(src.rglob("*.jsx")):
        if "node_modules" in p.parts or "content" in p.parts or ".test." in p.name:
            continue
        yield p


def test_no_banned_verdict_phrases_in_code():
    hits = [f"{p.relative_to(ROOT)}:{n}: {line.strip()[:120]}"
            for p in _sources() for n, line in _code_lines(p) if _RE.search(line)]
    assert not hits, "Results are labelled numbers only; remove these sentences:\n" + "\n".join(hits)


_PUMP = [{"name": "alpha", "value": 1000}, {"name": "beta", "value": 2.5}]


def test_result_payloads_carry_no_verdict():
    payloads = [
        st.optimal_replacement("weibull", _PUMP, 1000, 8000, unit="hours"),
        st.optimal_replacement("exponential", [{"name": "failure_rate", "value": 0.001}], 1000, 8000),
        st.compare_two(
            {"label": "A", "kind": "parametric", "distribution_id": "weibull",
             "params": [{"name": "alpha", "value": 80}, {"name": "beta", "value": 2.0}]},
            {"label": "B", "kind": "parametric", "distribution_id": "weibull",
             "params": [{"name": "alpha", "value": 160}, {"name": "beta", "value": 2.0}]},
            unit="hours"),
    ]
    for out in payloads:
        text = json.dumps(out, default=str, ensure_ascii=False)
        found = _RE.search(text)
        assert found is None, found.group(0)
    beneficial = payloads[0]
    assert beneficial["recommendation"].startswith("Optimal replacement age: about ")
    assert "Cost-rate saving vs run to failure: " in beneficial["recommendation"]
