import { useEffect, useMemo, useState } from "react";
import { useLocation } from "react-router-dom";
import { getMaintenanceTree, moveMeasurementPoint } from "../api.js";
import { pointMoveChoices } from "../measuringPoint.js";
import { Field } from "./MaintenanceParts.jsx";
import FormModal from "./ui/FormModal.jsx";
import { EXPLORER_PATH } from "../navigation.js";
import "../views/AssetExplorer.css";
import { Checkbox } from "./ui/Controls.jsx";
import Loading from "./ui/Loading.jsx";
import ListSearch from "./ListSearch.jsx";
import UiField from "./ui/Field.jsx";
import Callout from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";

// "Move…" for a measuring point (the Measurements tab's ⋯ menu and the
// point's own page): pick another position from the tree, searchable, and
// the point goes there with its readings. `onDone(result)` gets the moved
// point (with the server's note, if any).
export default function PointMoveModal({ point, onClose, onDone }) {
  const [positions, setPositions] = useState(null);
  const [error, setError] = useState(null);
  const [query, setQuery] = useState("");
  const [to, setTo] = useState("");
  // In the Explorer opened on one asset (?root=): that asset's positions, unless "Any asset" is ticked.
  const { pathname, search } = useLocation();
  const within = pathname === EXPLORER_PATH ? new URLSearchParams(search).get("root") : null;
  const [anyAsset, setAnyAsset] = useState(false);
  const scope = within && !anyAsset ? within : null;
  useEffect(() => {
    let live = true;
    setPositions(null);
    getMaintenanceTree({ within: scope })
      .then((t) => live && setPositions(t.positions || []))
      .catch((e) => live && setError(e.message || "Couldn't load the tree."));
    return () => { live = false; };
  }, [scope]);
  const here = point.position?.id || null;
  const { rows, more } = useMemo(() => pointMoveChoices(positions || [], query, here), [positions, query, here]);
  const picked = rows.find((r) => r.id === to) || (positions || []).find((p) => p.id === to);
  return (
    <FormModal title={`Move ${point.name}`} submitLabel="Move" pendingLabel="Moving…" onClose={onClose}
               canSubmit={!!to && to !== here}
               onSubmit={async () => onDone(await moveMeasurementPoint(point.id, to))}>
      <p className="text-muted">
        To another position, with its readings. Tasks that count it keep counting it; an open alarm work order goes with it.
      </p>
      <UiField label="Find a position">
        <ListSearch value={query} onChange={setQuery} placeholder="Name, tag or a position above it" autoFocus />
      </UiField>
      {within && (
        <Checkbox className="maint-place-any" checked={anyAsset} onChange={(e) => { setAnyAsset(e.target.checked); setTo(""); }}
                  label={<>Any asset <span className="text-muted">(not only the one open)</span></>} />
      )}
      {error && <Callout tone="danger">{error}</Callout>}
      {positions === null && !error ? <Loading inline as="p" label="Loading the tree…" /> : (
        <ul className="rcm-move-tree" role="listbox" aria-label="Positions">
          {rows.map((r) => (
            <li key={r.id} role="option" aria-selected={r.id === to} aria-disabled={r.here || undefined}
                tabIndex={0} title={r.here ? "It's on this position now" : undefined}
                className={"rcm-mt-row" + (r.here ? " no" : "") + (r.id === to ? " picked" : "")}
                style={{ paddingLeft: 4 + Math.min(query.trim() ? 0 : r.depth, 12) * 16 }}
                onClick={() => !r.here && setTo(r.id)}
                onKeyDown={(e) => { if ((e.key === "Enter" || e.key === " ") && !r.here) { e.preventDefault(); setTo(r.id); } }}>
              <span className="rcm-mt-name">
                {query.trim() && r.path.length ? <span className="text-muted sm">{r.path.join(" › ")} › </span> : null}
                {r.name}{r.tag ? <span className="text-muted sm"> · {r.tag}</span> : null}
              </span>
              {r.here && <span className="rcm-mt-here">here now</span>}
            </li>
          ))}
        </ul>
      )}
      {positions && !rows.length && <EmptyState inline>{query.trim() ? "Nothing matches that." : "There are no positions yet."}</EmptyState>}
      {more && <p className="text-muted">Showing the first {rows.length}: type to narrow the list.</p>}
      <p className="rcm-move-say" role="status" aria-live="polite">
        {picked ? `${point.name} moves to ${picked.name}.` : "Pick the position it goes on."}
      </p>
    </FormModal>
  );
}
