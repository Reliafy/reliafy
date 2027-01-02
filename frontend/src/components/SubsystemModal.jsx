import { useEffect, useRef, useState } from "react";
import Modal from "./Modal.jsx";
import { getBilling, listRbds } from "../api.js";
import { formatDate } from "../dates.js";
import { parseTimestamp } from "../instrument.js";
import Loading from "./ui/Loading.jsx";
import ListSearch from "./ListSearch.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import { subsystemRows } from "../rbdList.js";
import { moveHighlight } from "../libraryPicker.js";
import Callout from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import Reason from "./ui/Reason.jsx";
import { noSubsystemNote } from "../plan.js";

const SORTS = [
  { value: "updated", label: "Last changed" },
  { value: "name", label: "Name" },
];

// Pick a saved RBD to embed as a sub-system block: type to filter, sort by name or by when it
// last changed, and pick with the keyboard (the arrow keys move the highlight from the search
// box, Enter takes it; each row also takes Tab, then Enter or Space). ``exclude``: the diagram
// being edited, which can't be its own sub-system. ``repairable``: the diagram being edited is
// repairable, so a non-repairable one is listed greyed, with the reason, and can't be picked.
export default function SubsystemModal({ onClose, onPick, exclude = null, repairable = false }) {
  const [rbds, setRbds] = useState(null);
  const [error, setError] = useState(null);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("updated");
  const [hi, setHi] = useState(0);
  const body = useRef(null);

  useEffect(() => {
    listRbds()
      .then((d) => setRbds(d.rbds))
      .catch((e) => setError(e.message));
  }, []);

  // The Free plan's one diagram is the one being edited: said here, not at the next save.
  const [billing, setBilling] = useState(null);
  useEffect(() => {
    let live = true;
    getBilling().then((b) => live && setBilling(b)).catch(() => {});
    return () => { live = false; };
  }, []);
  const planNote = rbds ? noSubsystemNote(billing, rbds.filter((r) => !r.is_sample && r.id !== exclude).length) : null;

  const rows = rbds ? subsystemRows(rbds, { query, sort, exclude, repairable }) : [];
  const at = Math.min(hi, Math.max(rows.length - 1, 0));
  const pick = (r) => { if (!r.reason) onPick({ id: r.id, name: r.name }); };

  // Keep the highlighted row in view as the arrows move it.
  useEffect(() => {
    body.current?.querySelector(`[data-row="${at}"]`)?.scrollIntoView?.({ block: "nearest" });
  }, [at]);

  const onKeys = (e) => {
    if (e.key === "Enter" && rows[at]) {
      e.preventDefault();
      pick(rows[at]);
      return;
    }
    const next = moveHighlight(at, e.key, rows.length);
    if (next != null) {
      e.preventDefault();
      setHi(next);
    }
  };

  return (
    <Modal title="Select a saved RBD" onClose={onClose}>
      {error && <Callout tone="danger">{error}</Callout>}
      {planNote && <p className="text-muted sm">{planNote}</p>}
      {rbds === null ? (
        <Loading />
      ) : rbds.length === 0 ? (
        <p className="text-muted">
          No saved RBDs yet. Build one and save it first.
        </p>
      ) : (
        <div className="stack gap-3" onKeyDown={onKeys}>
          <div className="rbd-sub-picker-bar cluster">
            <ListSearch value={query} onChange={(v) => { setQuery(v); setHi(0); }} placeholder="Search diagrams…" autoFocus />
            <SegmentedControl size="sm" label="Sort by" value={sort} onChange={(v) => { setSort(v); setHi(0); }} options={SORTS} />
          </div>
          {rows.length === 0 ? (
            <EmptyState inline>No saved diagram matches “{query}”.</EmptyState>
          ) : (
            <div className="rbd-sub-picker-rows" ref={body}>
              <table className="table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Kind</th>
                    <th>Blocks</th>
                    <th>Last changed</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr
                      key={r.id}
                      data-row={i}
                      className={(r.reason ? "is-disabled" : "is-clickable") + (i === at ? " is-highlighted" : "")}
                      tabIndex={0}
                      aria-selected={i === at}
                      aria-disabled={r.reason ? true : undefined}
                      onMouseEnter={() => setHi(i)}
                      onClick={() => pick(r)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          e.stopPropagation();
                          pick(r);
                        }
                      }}
                    >
                      <td className={"lib-name" + (r.reason ? " text-muted" : "")}>
                        {r.name}
                        {r.reason && <Reason under>{r.reason}</Reason>}
                      </td>
                      <td className="text-muted sm">{r.kind}</td>
                      <td className={r.reason ? "text-muted" : undefined}>{r.n_blocks ?? r.n_nodes}</td>
                      <td className="text-muted sm">
                        {formatDate(parseTimestamp(r.updated_at || r.created_at))}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="text-muted m-0">↑ ↓ to move, Enter to pick.</p>
        </div>
      )}
    </Modal>
  );
}
