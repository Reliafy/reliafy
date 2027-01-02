"""Parts taken from stock on a work order, and put back when their line is removed (Dec 2026).

``work_order.part_used`` never said which store its parts came from: the stock went down in a
``stock.adjusted`` of its own, and removing the line left it down. Two new events (older logs replay
unchanged):

* ``work_order.part_issued {id, work_order_id, part_id, location_id, quantity, on}``, right after the
  ``work_order.part_used`` whose id it carries: the store those parts came from.
* ``work_order.part_returned {id, work_order_id, part_id, location_id, delta, reason, on}``, in place of
  ``work_order.entry_removed`` for a line whose parts came from stock: the line comes off and its parts go
  back, in one event. The projector does nothing for a line already removed, so two people removing the
  same line put its parts back once.

They leave the store on the day they were used, which may be before today: a job closed late, or a close
somebody agreed to days after it was sent. If the shelf has been counted since, the parts had already gone
when it was, and what the count found missing was them. ``stock.used_before_count {part_id, location_id,
delta, reason, on, work_order_id}`` says so: the move goes in on its day, the first count after it found that
much less missing, and what's there now is what the count left. The store is then what it would have been had
the use been recorded on its day. A count on the same day doesn't say which came first: the parts come off.

A line from before ``part_issued`` doesn't name its store. The stock's own moves name the work order that
took each part, so the store is still known when they leave no doubt (every such line of the work order for
that part and quantity was taken from stock, all from one store). Otherwise nothing is guessed: the line
comes off, stock stays as it is, and the read says so.
"""

from __future__ import annotations

from backend.maintenance.core.dates_costs import date_text
from backend.maintenance.projectors.records import _stock_adjusted, stock_id
from backend.maintenance.store import GraphStore

#: The reason a stock move carries when a work order's part line took it.
ISSUE_REASON = "used on a work order"
#: How many moves a stock keeps (projectors/records.py): older ones have gone.
MOVES_KEPT = 200


def _part_issued(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"issued_from": p["location_id"], "issued_on": p["on"]})


def _part_returned(s: GraphStore, org: str, p: dict) -> None:
    line = s.node(org, p["id"])
    if line is None or line.get("removed"):
        return
    s.patch_node(org, p["id"], {"removed": True, "removed_on": p["on"], "removed_reason": "",
                                "returned_to": p["location_id"]})
    _stock_adjusted(s, org, {k: p.get(k) for k in ("part_id", "location_id", "delta", "reason", "on", "work_order_id")})


def _used_before_count(s: GraphStore, org: str, p: dict) -> None:
    sid = stock_id(p["part_id"], p["location_id"])
    node = s.node(org, sid)
    if node is None:
        return
    moves = list(node.get("moves") or [])
    counts = [i for i, mv in enumerate(moves) if "count" in mv and mv["on"] > p["on"]]
    at = min(counts, key=lambda i: moves[i]["on"], default=0)  # none kept that far back: before them all
    if counts:
        moves[at] = {**moves[at], "delta": round(moves[at]["delta"] - p["delta"], 6)}
    moves.insert(at, {"on": p["on"], "delta": p["delta"], "reason": p["reason"], "work_order_id": p["work_order_id"]})
    s.patch_node(org, sid, {"moves": moves[-MOVES_KEPT:]})


PROJECTORS = {"work_order.part_issued": _part_issued, "work_order.part_returned": _part_returned,
              "stock.used_before_count": _used_before_count}


class PartReturnOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: a part line's store, and its way back."""

    def _counted_since(self, part_id: str, location_id: str, day: str) -> bool:
        """Whether the shelf was counted on a day after this one."""
        counted = (self.s.node(self.org, stock_id(part_id, location_id)) or {}).get("counted") or {}
        return (counted.get("on") or "") > day

    def _take_from_stock(self, part_id: str, location_id: str, qty: float, reason: str, day: str,
                         work_order_id: str | None) -> None:
        """Parts used on ``day``, out of a store. Counted since, they were gone by then (the top of this file), and
        there's nothing to check them against: the count has said what was left."""
        if not self._counted_since(part_id, location_id, day):
            self.adjust_stock(part_id, location_id, -qty, reason, on=day, work_order_id=work_order_id)
            return
        self._emit("stock.used_before_count", {"part_id": part_id, "location_id": location_id, "delta": -qty,
                                               "reason": reason, "on": day, "work_order_id": work_order_id})

    def _record_issue(self, entry_id: str, work_order_id: str, part_id: str, location_id: str, qty: float,
                      day: str) -> None:
        self._emit("work_order.part_issued", {"id": entry_id, "work_order_id": work_order_id, "part_id": part_id,
                                              "location_id": location_id, "quantity": qty, "on": day})

    def _issue_of(self, line: dict, work_order_id: str) -> tuple[str | None, str | None, bool]:
        """Where a part line's parts came from: (the store's id, the day, whether that's certain).
        (None, None, True): not from stock. (None, None, False): an older line that doesn't say."""
        if not line.get("part_id"):
            return None, None, True
        if line.get("issued_from"):
            return line["issued_from"], line.get("issued_on"), True
        stocks = [st for st in self.s.inn(self.org, line["part_id"], "OF") if st["label"] == "Stock"]
        others = [e for e in self.s.inn(self.org, work_order_id, "OF")
                  if e["label"] == "PartUse" and e.get("part_id") == line["part_id"]]
        # The moves this work order's lines made, less the ones a line already answers for.
        answered: dict[tuple, int] = {}
        for e in others:
            if e.get("issued_from"):
                key = (e["issued_from"], e["quantity"])
                answered[key] = answered.get(key, 0) + 1
        moves = []
        for st in stocks:
            store = self.s.out(self.org, st["id"], "AT")[0]["id"]
            for mv in st.get("moves") or []:
                if mv.get("work_order_id") != work_order_id or mv.get("reason") != ISSUE_REASON:
                    continue
                key = (store, -mv["delta"])
                if answered.get(key):
                    answered[key] -= 1
                else:
                    moves.append((store, -mv["delta"], mv["on"]))
        same = [mv for mv in moves if abs(mv[1] - line["quantity"]) < 1e-9]
        if not same:
            # No sign of it in stock: it was never taken from there, unless the moves of then have gone.
            return None, None, not any(len(st.get("moves") or []) >= MOVES_KEPT for st in stocks)
        older = [e for e in others if not e.get("issued_from") and abs(e["quantity"] - line["quantity"]) < 1e-9]
        if len(same) == len(older) and len({mv[0] for mv in same}) == 1:
            return same[0][0], max(mv[2] for mv in same), True
        return None, None, False

    def _stock_back(self, line: dict, work_order_id: str) -> dict | None:
        """What removing a part line does to stock: ``{location, quantity, returns, text}``, or None when
        its parts didn't come from stock (or it isn't a part line). ``returns`` false: stock is left as it
        is, and ``text`` says why."""
        if line.get("label") != "PartUse":
            return None
        store_id, day, certain = self._issue_of(line, work_order_id)
        if store_id is None:
            return None if certain else {
                "location": None, "quantity": line["quantity"], "returns": False,
                "text": "This line was recorded without the store its parts came from, so stock isn't changed. If the "
                        "parts went back on a shelf, receive them there on the part's page."}
        store = self.s.node(self.org, store_id, "Location") or {"id": store_id, "name": "its store", "retired": True}
        part = self.s.node(self.org, line["part_id"], "Part") or {"retired": True, "name": line.get("part", "")}
        out = {"location": {"id": store["id"], "name": store["name"]}, "quantity": line["quantity"], "returns": True}
        gone = store if store.get("retired") else part if part.get("retired") else None
        if gone is not None:
            return {**out, "returns": False, "text": f"{gone['name']} has been retired, so stock isn't changed. To put "
                                                     "the parts back, restore it before you remove this line."}
        one = line["quantity"] == 1
        text = f"{line['quantity']:g} {'goes' if one else 'go'} back into {store['name']}."
        counted = ((self.s.node(self.org, stock_id(line["part_id"], store["id"])) or {}).get("counted") or {}).get("on")
        if counted and day and counted >= day:
            # The count may already have them (they never left the shelf), or not: only the shelf says.
            text += f" It has been counted since ({date_text(counted, 'exact')}): check what's on the shelf."
        return {**out, "text": text}

    def _take_back(self, line: dict, wo: dict) -> dict | None:
        """Remove a part line, putting its parts back in the store they came from (one event). Returns
        what happened to stock; None when it was none of stock's business."""
        back = self._stock_back(line, wo["id"])
        if back and back["returns"]:
            self._emit("work_order.part_returned", {
                "id": line["id"], "work_order_id": wo["id"], "part_id": line["part_id"],
                "location_id": back["location"]["id"], "delta": line["quantity"], "on": self.today(),
                "reason": f"back from work order #{wo['number']} (line removed)"})
        else:
            self._emit("work_order.entry_removed", {"id": line["id"], "on": self.today()})
        return back
