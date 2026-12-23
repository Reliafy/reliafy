import OperatingContextCard from "./OperatingContextCard.jsx";
import Panel from "./Panel.jsx";
import { panelMode } from "./panel.js";
import { NO_FUNCTIONS } from "./TreePane.jsx";
import "./RcmPositionPanel.css";
import { formatCount } from "../format.js";

const plural = (n, one, many = `${one}s`) => `${formatCount(n)} ${n === 1 ? one : many}`;

// A position picked on the RCM tab: its operating context (edited in place)
// and its functions, each a link to the function's row in the table.
//   functions  explorerRcm.js functionSummary
//   position   the position fetch ({ data, error }) the context card reads
//   expanded   filling the table's room; onExpand / onCollapse switch it (none on a phone)
export default function RcmPositionPanel({
  row, kind, functions, position, phone, headingRef, onClose, onSelect, onAdd, onContextSaved, canAdd = true,
  expanded = false, onExpand = null, onCollapse = null,
}) {
  const canExpand = !phone && onExpand && onCollapse;
  const name = row.ref.name || "(no name)";
  return (
    <Panel mode={panelMode({ phone, expanded })} className="rp-pos" ariaLabel="Details" escIgnore=""
           kind={kind || "Position"} title={name} headingRef={headingRef}
           onExpand={canExpand ? onExpand : null} onCollapse={canExpand ? onCollapse : null} onClose={onClose}>
      <Panel.Section>
        <OperatingContextCard positionId={row.key} state={position} onSaved={onContextSaved} />
      </Panel.Section>
        <Panel.Section title="Functions" label="Functions" count={functions.length || null}>
          {functions.length ? (
            <ul className="rp-fns">
              {functions.map((f) => (
                <li key={f.key}>
                  <button type="button" className="plain rp-fn" onClick={() => onSelect(f.key)}>
                    <span className="rp-fn-text">{f.text}</span>
                    <span className="rp-fn-meta text-muted sm">
                      {plural(f.standards, "performance standard")}
                      {" · "}{plural(f.failures, "functional failure")}
                      {" · "}{f.modes ? `${plural(f.modes, "failure mode")}, ${f.decided} decided` : "no failure modes yet"}
                    </span>
                    {f.standardTexts.length > 0 && <span className="rp-fn-std text-muted sm">{f.standardTexts.join("; ")}</span>}
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="rw-inside text-muted sm">{canAdd ? "No functions yet. Start with what it's there to do." : NO_FUNCTIONS}</p>
          )}
          {/* A double-click asks once (its second click is the dialog's, which ignores it). */}
          {canAdd && <button type="button" className="sm" onClick={(e) => { if (e.detail < 2) onAdd(); }}>Add function</button>}
        </Panel.Section>
    </Panel>
  );
}
