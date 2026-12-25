import { useState } from "react";
import { Link } from "react-router-dom";
import RcmStatusBadge from "./RcmStatusBadge.jsx";
import Chip from "./ui/Chip.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import { RowMore } from "./LibRows.jsx";
import { rowOpenProps } from "../rowLinks.js";

const OUTCOME_LABEL = {
  on_condition: "On-condition",
  fixed_interval: "Replace at age",
  rtf: "Run-to-failure",
  failure_finding: "Failure-finding",
  redesign: "Redesign",
  accept: "Accept risk",
};
const CONSEQUENCE_LABEL = {
  safety: "Safety",
  environmental: "Environmental",
  operational: "Operational",
  non_operational: "Non-operational",
  hidden: "Hidden",
};

const newId = () =>
  (crypto.randomUUID ? crypto.randomUUID().replaceAll("-", "") : Math.random().toString(36).slice(2));

const PlusIcon = () => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M12 5v14M5 12h14" />
  </svg>
);
const Chevron = ({ open }) => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"
    style={{ transform: open ? "rotate(90deg)" : "none", transition: "transform var(--duration-fast)" }}>
    <path d="m9 6 6 6-6 6" />
  </svg>
);

// "1 month", "2 months": units are stored as typed (usually plural), so
// singularise them for an interval of exactly 1.
function intervalUnit(interval, unit) {
  const u = unit || "";
  return Number(interval) === 1 && /[a-z]s$/i.test(u) ? u.slice(0, -1) : u;
}

// Inline-editable node label: Rename in the row's ⋯ menu, a double-click on
// the row, or a click on the placeholder starts it; Enter/blur commits, Esc
// puts it back. `editing` is held by the tree (one row at a time).
function NodeText({ text, placeholder, readOnly, onCommit, label, editing, onEditing }) {
  const [draft, setDraft] = useState(text || "");
  const [was, setWas] = useState(editing);
  if (editing !== was) {
    setWas(editing);
    if (editing) setDraft(text || "");
  }
  if (editing) {
    return (
      <TextInput
        className="tree-edit"
        size="compact"
        aria-label={label}
        autoFocus
        value={draft}
        placeholder={placeholder}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={() => { onEditing(false); if (draft.trim()) onCommit(draft.trim()); }}
        onKeyDown={(e) => {
          if (e.key === "Enter") e.target.blur();
          if (e.key === "Escape") { setDraft(text || ""); onEditing(false); }
        }}
      />
    );
  }
  return (
    <span className="tree-text">
      {text || (readOnly
        ? <span className="tree-placeholder">{placeholder}</span>
        : <button type="button" className="link tree-placeholder" onClick={() => onEditing(true)}>{placeholder}</button>)}
    </span>
  );
}

// "2 functional failures and 5 failure modes": what else goes with a row.
const countText = (n, one, many) => `${n} ${n === 1 ? one : many}`;

function DecisionChip({ mode, readOnly, onEdit }) {
  const d = mode.decision;
  if (!d) {
    return readOnly ? (
      <Chip className="chip-empty">No decision</Chip>
    ) : (
      <Chip className="chip-empty" onClick={onEdit}>+ Decision</Chip>
    );
  }
  let label = OUTCOME_LABEL[d.outcome] || d.outcome;
  if (d.interval != null) label += ` · ${d.interval} ${intervalUnit(d.interval, d.interval_unit)}`.trimEnd();
  return (
    <Chip onClick={readOnly ? undefined : onEdit} title={d.task || undefined}>
      {label}
    </Chip>
  );
}

// Nested Function → Functional failure → Failure mode worksheet. Edits mutate
// the tree immutably and bubble up through onChange; the server only sees the
// tree when the study page saves it.
export default function RcmTree({ functions, readOnly, onChange, onEditDecision }) {
  const [collapsed, setCollapsed] = useState({});
  const [editingId, setEditingId] = useState(null);
  const confirm = useConfirm();
  const editProps = (id) => ({ editing: editingId === id, onEditing: (on) => setEditingId(on ? id : null) });
  // A row's ⋯ (Rename, its own actions, Delete…) and its double-click / Enter (Rename).
  const rowProps = (id) => (readOnly ? {} : rowOpenProps(() => setEditingId(id)));
  const toggle = (id) => setCollapsed((c) => ({ ...c, [id]: !c[id] }));

  const updateFn = (fnId, patch) =>
    onChange(functions.map((f) => (f.id === fnId ? { ...f, ...patch } : f)));
  const updateFailure = (fnId, failId, patch) =>
    onChange(functions.map((f) =>
      f.id !== fnId ? f : { ...f, failures: f.failures.map((x) => (x.id === failId ? { ...x, ...patch } : x)) }
    ));
  const updateMode = (fnId, failId, modeId, patch) =>
    onChange(functions.map((f) =>
      f.id !== fnId ? f : {
        ...f,
        failures: f.failures.map((x) =>
          x.id !== failId ? x : { ...x, modes: x.modes.map((m) => (m.id === modeId ? { ...m, ...patch } : m)) }
        ),
      }
    ));

  // A new row starts with its text being typed.
  const addFunction = () => {
    const id = newId();
    onChange([...functions, { id, text: "", failures: [] }]);
    setEditingId(id);
  };
  const addFailure = (fnId) => {
    const id = newId();
    updateFn(fnId, { failures: [...functions.find((f) => f.id === fnId).failures, { id, text: "", modes: [] }] });
    setEditingId(id);
  };
  const addMode = (fnId, failId) => {
    const id = newId();
    const fail = functions.find((f) => f.id === fnId).failures.find((x) => x.id === failId);
    updateFailure(fnId, failId, {
      modes: [...fail.modes, { id, text: "", consequence: null, decision: null }],
    });
    setEditingId(id);
  };

  // Each delete asks first, naming what goes with it.
  const ask = (kind, text, lines) => confirm({
    title: `Delete this ${kind}?`,
    body: text ? `“${text}” is taken out of the worksheet when you save.` : `It is taken out of the worksheet when you save.`,
    lines,
    confirmLabel: `Delete ${kind}`,
  });
  const removeFn = async (fn) => {
    const modes = fn.failures.reduce((n, x) => n + x.modes.length, 0);
    const lines = fn.failures.length ? [`${countText(fn.failures.length, "functional failure", "functional failures")} and ${countText(modes, "failure mode", "failure modes")} under it`] : [];
    if (!(await ask("function", fn.text, lines))) return;
    onChange(functions.filter((f) => f.id !== fn.id));
  };
  const removeFailure = async (fnId, fail) => {
    const lines = fail.modes.length ? [`${countText(fail.modes.length, "failure mode", "failure modes")} under it`] : [];
    if (!(await ask("functional failure", fail.text, lines))) return;
    updateFn(fnId, { failures: functions.find((f) => f.id === fnId).failures.filter((x) => x.id !== fail.id) });
  };
  const removeMode = async (fnId, failId, mode) => {
    if (!(await ask("failure mode", mode.text, []))) return;
    const fail = functions.find((f) => f.id === fnId).failures.find((x) => x.id === failId);
    updateFailure(fnId, failId, { modes: fail.modes.filter((m) => m.id !== mode.id) });
  };
  const rename = (id) => ({ id: "rename", label: "Rename", onSelect: () => setEditingId(id) });

  return (
    <div className="rcm-tree stack gap-0-5">
      {functions.length === 0 && (
        <p className="text-muted">
          Start with a function — what the system must do, ideally with a performance standard.
        </p>
      )}

      {functions.map((fn) => (
        <div key={fn.id} className="tree-fn">
          <div className="tree-row fn-row" data-wt="rcm-function" {...rowProps(fn.id)}>
            <button className="plain tree-chevron" onClick={() => toggle(fn.id)} aria-label="Toggle">
              <Chevron open={!collapsed[fn.id]} />
            </button>
            <span className="sr-only">Function:</span>
            <NodeText
              text={fn.text}
              label="Function"
              placeholder="e.g. Stop the vehicle within 30 m from 60 km/h"
              readOnly={readOnly}
              onCommit={(text) => updateFn(fn.id, { text })}
              {...editProps(fn.id)}
            />
            {!readOnly && (
              <RowMore name={fn.text || "new function"} onDelete={() => removeFn(fn)}
                       actions={[rename(fn.id), { id: "add-failure", label: "Add functional failure", onSelect: () => addFailure(fn.id) }]} />
            )}
          </div>

          {!collapsed[fn.id] && (
            <div className="tree-children">
              {fn.failures.map((fail) => (
                <div key={fail.id} className="tree-fail">
                  <div className="tree-row fail-row" {...rowProps(fail.id)}>
                    <button className="plain tree-chevron" onClick={() => toggle(fail.id)} aria-label="Toggle">
                      <Chevron open={!collapsed[fail.id]} />
                    </button>
                    <span className="sr-only">Functional failure:</span>
                    <NodeText
                      text={fail.text}
                      label="Functional failure"
                      placeholder="e.g. Unable to stop within 30 m"
                      readOnly={readOnly}
                      onCommit={(text) => updateFailure(fn.id, fail.id, { text })}
                      {...editProps(fail.id)}
                    />
                    {!readOnly && (
                      <RowMore name={fail.text || "new functional failure"} onDelete={() => removeFailure(fn.id, fail)}
                               actions={[rename(fail.id), { id: "add-mode", label: "Add failure mode", onSelect: () => addMode(fn.id, fail.id) }]} />
                    )}
                  </div>

                  {!collapsed[fail.id] && (
                    <div className="tree-children">
                      {fail.modes.map((mode) => {
                        const d = mode.decision;
                        return (
                          <div key={mode.id} className="tree-mode">
                            <div className="tree-row mode-row" data-wt="rcm-mode" {...rowProps(mode.id)}>
                              <span className="sr-only">Failure mode:</span>
                              <NodeText
                                text={mode.text}
                                label="Failure mode"
                                placeholder="e.g. Brake pads worn below minimum"
                                readOnly={readOnly}
                                onCommit={(text) => updateMode(fn.id, fail.id, mode.id, { text })}
                                {...editProps(mode.id)}
                              />
                              <DecisionChip
                                mode={mode}
                                readOnly={readOnly}
                                onEdit={() => onEditDecision(fn.id, fail.id, mode)}
                              />
                              {d?.status !== undefined && <RcmStatusBadge status={d?.status} />}
                              {!readOnly && (
                                <RowMore name={mode.text || "new failure mode"} onDelete={() => removeMode(fn.id, fail.id, mode)}
                                         actions={[rename(mode.id), { id: "decide", label: "Decide…", onSelect: () => onEditDecision(fn.id, fail.id, mode) }]} />
                              )}
                            </div>
                            {(mode.consequence || mode.effects || mode.notes) && (
                              <div className="mode-detail text-muted xs">
                                {/* The consequence is plain text: a mode row carries at most two
                                    chips, the decision and its evidence status (#311). */}
                                {(mode.consequence || mode.effects) && (
                                  <span>
                                    {mode.consequence && <span className="mode-cons">{CONSEQUENCE_LABEL[mode.consequence]}</span>}
                                    {mode.consequence && mode.effects && " · "}
                                    {mode.effects && <><b>Effects</b> {mode.effects}</>}
                                  </span>
                                )}
                                {mode.notes && <span className="mode-notes">{mode.notes}</span>}
                              </div>
                            )}
                            {(d?.summary || d?.reason || d?.artifact_name) && (
                              <div className="mode-evidence text-muted xs" data-wt="rcm-evidence">
                                {d.artifact_name && d.artifact_link_path && (
                                  <Link to={d.artifact_link_path} className="link">
                                    {d.artifact_name}
                                  </Link>
                                )}
                                <span className="evidence-reason">{d.summary || d.reason}</span>
                              </div>
                            )}
                          </div>
                        );
                      })}
                      {!readOnly && (
                        <button className="plain tree-add" onClick={() => addMode(fn.id, fail.id)}>
                          <PlusIcon /> Failure mode
                        </button>
                      )}
                    </div>
                  )}
                </div>
              ))}
              {!readOnly && (
                <button className="plain tree-add" onClick={() => addFailure(fn.id)}>
                  <PlusIcon /> Functional failure
                </button>
              )}
            </div>
          )}
        </div>
      ))}

      {!readOnly && (
        <button className="plain tree-add tree-add-fn" onClick={addFunction}>
          <PlusIcon /> Function
        </button>
      )}
    </div>
  );
}
