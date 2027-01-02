"""Position classes whose positions carry a saved life of their own, with no model fitted to the class's pooled
history: 512 door engines with one data-sheet life attached to each. The class has no forecast of its own, but
its positions do, from the asset; this says which life they carry and where that forecast is."""

from __future__ import annotations

from backend.maintenance.service import Maintenance


def _chain(m: Maintenance, position_id: str, memo: dict) -> list[str]:
    """The positions from the top down to this one."""
    if position_id in memo:
        return memo[position_id]
    memo[position_id] = [position_id]  # a tree that loops on itself never sends this round
    above = next((p for p in m.s.out(m.org, position_id, "PART_OF") if p["label"] == "Position" and not p.get("retired")),
                 None)
    if above is not None:
        memo[position_id] = [*_chain(m, above["id"], memo), position_id]
    return memo[position_id]


def with_own_lives(m: Maintenance, classes: list[dict]) -> list[dict]:
    """The classes, each with no fitted model given ``own_lives`` where its positions carry saved lives:
    {positions (how many do), lives [{model_id, name, positions}] (the most used first), from {id, name}
    (the lowest position they're all inside, or None when they sit under no one position), root {id, name}}."""
    plain = {c.get("class_key") or c["position_class"]: c for c in classes if not c.get("model")}
    if not plain:
        return classes
    linked: dict[str, dict] = {}
    for link in m.s.nodes(m.org, "ModelLink"):  # oldest first: the latest life stands
        if not link.get("removed") and link.get("model_type") == "model" and link.get("role") != "class":
            linked[link.get("position_id")] = link
    if not linked:
        return classes
    designs = m._design_classes()
    carried: dict[str, list[tuple[str, dict]]] = {}
    for p in m.s.nodes(m.org, "Position"):
        if p["id"] in linked and p["id"] not in designs and not p.get("retired"):
            name = m._class_key(p)
            if name in plain:
                carried.setdefault(name, []).append((p["id"], linked[p["id"]]))
    memo: dict[str, list[str]] = {}
    for name, held in carried.items():
        lives: dict[str, dict] = {}
        for _pid, link in held:
            life = lives.setdefault(str(link.get("model_id")), {"model_id": link.get("model_id"),
                                                                "name": link.get("name") or "", "positions": 0})
            life["positions"] += 1
        chains = [_chain(m, pid, memo) for pid, _link in held]
        shared = [level[0] for level in zip(*chains) if len(set(level)) == 1]

        def brief(pid):
            return {"id": pid, "name": (m.s.node(m.org, pid) or {}).get("name") or ""}

        plain[name]["own_lives"] = {
            "positions": len(held), "lives": sorted(lives.values(), key=lambda x: -x["positions"]),
            "from": brief(shared[-1]) if shared else None, "root": brief(shared[0]) if shared else None}
    return classes
