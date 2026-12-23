import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { ReactFlowProvider } from "reactflow";
import "reactflow/dist/style.css";
import {
  analyseFaultTree, deleteFaultTree, downloadFaultTreeOpenPsa, faultTreeToRbd, getFaultTree, saveFaultTree,
} from "../api.js";
import PageHeader from "../components/ui/PageHeader.jsx";
import Chip from "../components/ui/Chip.jsx";
import SegmentedControl from "../components/ui/SegmentedControl.jsx";
import DeleteMenuItem from "../components/DeleteMenuItem.jsx";
import { useViewOnly } from "../components/ViewOnlyNote.jsx";
import Select from "../components/Select.jsx";
import ModelPicker from "../components/ModelPicker.jsx";
import Plot from "../components/Plot.jsx";
import Panel from "../components/Panel.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import { plainLoadError } from "../components/loadFailed.js";
import ResultSummary from "../components/ui/ResultSummary.jsx";
import { PageTitle } from "../components/usePageTitle.js";
import { CutSetTable, ImportanceTable, TreeCanvas } from "../components/RbdFaultTree.jsx";
import { methodText, topEventAnswer, UnitConversions } from "../components/FaultTreeResult.jsx";
import { useAskText, useConfirm } from "../components/ConfirmProvider.jsx";
import { changedText, deleteOrRemoveConfirm, leaveConfirm, renamePrompt } from "../confirm.js";
import { useLeaveGuard } from "../useLeaveGuard.js";
import RowMenu from "../components/RowMenu.jsx";
import { buildMenu } from "../menuStandard.js";
import { bandPair, fitLine } from "../plotTheme.js";
import ProPrompt from "../components/ui/ProPrompt.jsx";
import { LEVEL_TEXT } from "../levels.js";
import { itemName } from "../components/LibRows.jsx";
import { FAULT_TREES_PATH, FAULT_TREES_TITLE, RBDS_PATH, SYSTEM_MODELS_LABEL } from "../navigation.js";
import {
  DYNAMIC_GATES, GATE_LABELS, GATE_WORDS, STATIC_GATES, addChild, addRepeat, emptyTree, gatesOver, mergeEvents, reusableEvents, sharedNames, eventSummary, gateSummary, indentRow, perMillionRates,
  moveRow, nodeOf, outdentRow, outlineRows, plainUnit, removeRow, rename, setDormancy, setEventData, setGate,
  rbdBlocker, treeIssues, voteWarnings, withEvaluateAt,
} from "../faultTree.js";
import { ErrorNotice, LastPlaceNote, NewCapNotice, usePlaces } from "../components/StorageCap.jsx";
import { capReason, isCapRefusal } from "../plan.js";
import Button from "../components/ui/Button.jsx";
import FormModal from "../components/ui/FormModal.jsx";
import "../components/RbdFaultTree.css";
import "./FaultTree.css";
import Loading from "../components/ui/Loading.jsx";
import { Checkbox, TextInput } from "../components/ui/Controls.jsx";
import Field from "../components/ui/Field.jsx";
import QuantityInput from "../components/ui/QuantityInput.jsx";
import { roundSig } from "../format.js";
import Callout, { InlineError } from "../components/ui/Callout.jsx";
import Reason from "../components/ui/Reason.jsx";

import Card from "../components/ui/Card.jsx";
const DotsIcon = () => (
  <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor" aria-hidden="true">
    <circle cx="5" cy="12" r="1.8" /><circle cx="12" cy="12" r="1.8" /><circle cx="19" cy="12" r="1.8" />
  </svg>
);

const UNTITLED = "Untitled fault tree";

// A row's menu, to the standard (menuStandard.js): Open and Rename… on top, the adds and moves in
// the middle, Delete… last after a line. Drawn by the shared RowMenu at the pointer (a right-click)
// or under its ⋯ button; the focus goes back to the button after.
export function outlineMenu(row, canReuse = false) {
  const { node } = row;
  const gate = node.type === "gate";
  const top = !row.parent;
  return buildMenu({
    general: { open: { id: "ft-open" }, rename: { id: "ft-rename" } },
    adds: gate ? [{ id: "ft-add-gate", label: "Add gate" }, { id: "ft-add-event", label: "Add basic event" },
      { id: "ft-reuse", label: "Add an event already in the tree…",
        ...(canReuse ? {} : { disabled: true, reason: "No event elsewhere in the tree yet" }) }] : [],
    actions: [
      // The static gates and NOT; a dynamic gate is picked in the panel's Gate type.
      ...(gate ? STATIC_GATES.filter((g) => g !== node.gate).map((g) => ({ id: `ft-gate-${g}`, label: `Change to ${GATE_LABELS[g]}` })) : []),
      ...(top ? [] : [
        { id: "ft-up", label: "Move up", ...(row.index === 0 ? { disabled: true, reason: "It's first under its gate already." } : {}) },
        { id: "ft-down", label: "Move down", ...(row.last ? { disabled: true, reason: "It's last under its gate already." } : {}) },
        { id: "ft-indent", label: "Move into the gate above" },
        { id: "ft-outdent", label: "Move out of this gate" },
      ]),
    ],
    destroy: { id: "ft-delete", kind: "delete", ...(top ? { disabled: true, reason: "The top event is the tree: delete the fault tree from its list instead." } : {}) },
  });
}

function OutlineMenu({ at, row, canReuse, onClose, onChoose }) {
  return <RowMenu items={outlineMenu(row, canReuse)} at={at} label={`Actions for ${row.node.label}`} anchorId={`ft-row-${row.key}`} onClose={onClose} onChoose={onChoose} />;
}

function GateMark({ node }) {
  const text = node.gate === "vote" ? `${node.k}/${(node.inputs || []).length}` : GATE_LABELS[node.gate];
  return <span className={`ft-mark ft-mark-${node.gate}`} aria-hidden="true">{text}</span>;
}

// One outline row: indent, mark, name, a one-line summary, and its menu.
function OutlineRow({ row, selected, issue, menuAt, onSelect, onMenu, onCloseMenu, actions }) {
  const { node } = row;
  const gate = node.type === "gate";
  const dots = useRef(null);
  const choose = (id) => {
    if (id === "ft-open") return onSelect();
    if (id === "ft-rename") return actions.rename(row);
    if (id === "ft-add-gate") return actions.add(row, "gate");
    if (id === "ft-add-event") return actions.add(row, "event");
    if (id === "ft-reuse") return actions.reuse(row);
    if (id.startsWith("ft-gate-")) return actions.gate(row, id.slice(8));
    if (id === "ft-up" || id === "ft-down") return actions.move(row, id === "ft-up" ? -1 : 1);
    if (id === "ft-indent") return actions.indent(row);
    if (id === "ft-outdent") return actions.outdent(row);
    if (id === "ft-delete") return actions.remove(row);
    return undefined;
  };
  return (
    <li
      id={`ft-row-${row.key}`}
      className={"ft-row" + (selected ? " selected" : "") + (gate ? " gate" : " event")}
      style={{ "--depth": row.depth }}
      onContextMenu={actions.readOnlyRows ? undefined : (e) => { e.preventDefault(); onSelect(); onMenu({ x: e.clientX, y: e.clientY }); }}
    >
      <button type="button" className="plain ft-row-main" onClick={onSelect} aria-current={selected ? "true" : undefined}>
        {gate ? <GateMark node={node} /> : <span className="ft-mark ft-mark-event" aria-hidden="true" />}
        <span className="ft-row-text">
          <span className="ft-row-label">{node.label}{row.depth === 0 && <span className="text-muted xs"> · top event</span>}</span>
          <span className="ft-row-sub text-muted xs">
            {gate ? gateSummary(node) : eventSummary(node, actions.unit, actions.perMillion)}
            {row.repeated && !gate && " · repeated"}
          </span>
        </span>
        {node.placeholder && <Chip title="Guessed data: replace before relying on the results">Placeholder</Chip>}
        {issue && <span className="ft-issue" title={issue}>!</span>}
      </button>
      {!actions.readOnlyRows && (
        <div className="ovm ft-row-menu">
          <button ref={dots} type="button" className="ghost sm ft-row-dots" aria-haspopup="menu" aria-expanded={!!menuAt}
                  aria-label={`Actions for ${node.label}`} title="Actions"
                  onClick={(e) => {
                    e.stopPropagation();
                    if (menuAt) return onCloseMenu();
                    const b = e.currentTarget.getBoundingClientRect();
                    return onMenu({ x: b.right, y: b.bottom + 4 });
                  }}>
            <DotsIcon />
          </button>
        </div>
      )}
      {menuAt && <OutlineMenu at={menuAt} row={row} canReuse={gate && actions.canReuse(row)} onChoose={choose}
                              onClose={() => { onCloseMenu(); dots.current?.focus({ preventScroll: true }); }} />}
    </li>
  );
}

// A vote gate's k: typed freely, kept when it's a whole number from 1 (more
// than the inputs it has is flagged as a problem until they're added).
function VoteK({ node, n, readOnly, onK }) {
  const [text, setText] = useState(node.k != null ? String(node.k) : "");
  useEffect(() => setText(node.k != null ? String(node.k) : ""), [node.k]);
  const v = Number(text);
  const bad = text !== "" && !(Number.isInteger(v) && v >= 1);
  return (
    <Field label="Occurs when at least" size="compact">
      <span className="ft-k">
        <TextInput type="number" min="1" max={Math.max(n, 1)} step="1" inputMode="numeric" disabled={readOnly}
                   aria-invalid={bad || undefined} value={text}
                   onChange={(e) => {
                     setText(e.target.value);
                     const k = Number(e.target.value);
                     if (e.target.value !== "" && Number.isInteger(k) && k >= 1) onK(k);
                   }} />
        <span>of its {n} input{n === 1 ? "" : "s"} occur</span>
      </span>
    </Field>
  );
}

// A spare gate's dormancy: how fast a spare ages while it waits, 0 (cold) to 1 (hot).
function Dormancy({ node, readOnly, onDormancy }) {
  const [text, setText] = useState(String(node.dormancy ?? 0));
  useEffect(() => setText(String(node.dormancy ?? 0)), [node.dormancy]);
  const v = Number(text);
  const bad = text === "" || !(Number.isFinite(v) && v >= 0 && v <= 1);
  return (
    <Field label="Dormancy (0 cold to 1 hot)" size="compact"
           error={bad ? "Enter a number from 0 to 1." : null}
           help="A spare waiting in reserve ages at this fraction of its working rate: 0 can't fail in reserve, 1 ages as if working. The first input is the primary; the rest are spares, in the order they're switched in.">
      <TextInput type="number" inputMode="decimal" min="0" max="1" step="any" value={text} disabled={readOnly}
                 aria-invalid={bad || undefined}
                 onChange={(e) => {
                   setText(e.target.value);
                   const d = Number(e.target.value);
                   if (e.target.value !== "" && Number.isFinite(d) && d >= 0 && d <= 1) onDormancy(d);
                 }} />
    </Field>
  );
}

// Two or more basic events with one name: they count as separate events, which is wrong for one thing
// drawn twice (a shared supply), and right for two that happen to be called the same.
function SharedName({ twin, readOnly, onMerge }) {
  const n = twin.ids.length;
  return (
    <Callout tone="warning" role={null}
             actions={!readOnly && twin.canMerge && <Button variant="secondary" size="sm" onClick={onMerge}>Make them one event</Button>}>
      “{twin.label}” is the name of {n} separate events, each counted on its own.
      {twin.canMerge ? " If they're the same thing, make them one." : " Two are under one gate, so give each its own name if they differ."}
    </Callout>
  );
}

// The selected gate's or basic event's own fields (isTop: the top event, which
// gets a hint on what to call it), in the shared Panel beside the outline: the kind line and the
// name, its summary as the answer, the fields in sections, the adds in the footer.
function NodePanel({ tree, node, unit, onChange, onAdd, readOnly, isTop = false, className }) {
  const reusable = useMemo(() => (node.type === "gate" ? reusableEvents(tree, node.id) : []), [tree, node]);
  const [source, setSource] = useState(node.type === "event" ? (node.probability != null ? "fixed" : node.model ? "model" : "none") : null);
  useEffect(() => {
    if (node.type === "event") setSource(node.probability != null ? "fixed" : node.model ? "model" : "none");
    // A new selection starts from its own data; edits to it keep the choice.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [node.id]);
  const [qText, setQText] = useState(node.probability != null ? String(node.probability) : "");
  useEffect(() => setQText(node.probability != null ? String(node.probability) : ""), [node.id, node.probability]);
  const q = Number(qText);
  const qBad = qText !== "" && !(Number.isFinite(q) && q >= 0 && q <= 1);

  if (node.type === "gate") {
    const n = (node.inputs || []).length;
    return (
      <Panel mode="side" className={className} ariaLabel="Selected" legacyClass=""
             kind={isTop ? "Top event" : "Gate"} where={`${GATE_LABELS[node.gate]} gate`}
             kindIcon={<GateMark node={node} />} title={node.label || "(no name yet)"} answer={gateSummary(node)}
             footer={!readOnly ? (
               <Panel.Footer>
                 <button type="button" className="secondary sm" onClick={() => onAdd(node.id, "gate")}>Add gate</button>
                 <button type="button" className="secondary sm" onClick={() => onAdd(node.id, "event")}>Add basic event</button>
               </Panel.Footer>
             ) : null}>
        <Panel.Section className="ft-panel">
        <Field label={isTop ? "Top event" : "Name"} size="compact"
               help={isTop ? "What must not happen, e.g. “Loss of thrust in flight”." : null}>
          <TextInput value={node.label} disabled={readOnly} maxLength={120}
                     onChange={(e) => onChange(rename(tree, node.id, e.target.value))} />
        </Field>
        </Panel.Section>
        <Panel.Section title="Gate type" fold={false} bodyClassName="ft-panel">
        <Field label="Gate type" size="compact">
          <Select value={node.gate} disabled={readOnly} searchable={false}
            options={[
              ...STATIC_GATES.map((g) => ({ value: g, label: GATE_LABELS[g] })),
              { heading: "Dynamic: the order of failures matters" },
              ...DYNAMIC_GATES.map((g) => ({ value: g, label: GATE_LABELS[g] })),
            ]}
            onChange={(g) => onChange(setGate(tree, node.id, g))} />
        </Field>
        <p className="text-muted">{GATE_WORDS[node.gate].replace("at least k", `at least ${node.k ?? "k"}`)}.</p>
        {node.gate === "spare" && (
          <Dormancy key={node.id} node={node} readOnly={readOnly}
                    onDormancy={(d) => onChange(setDormancy(tree, node.id, d))} />
        )}
        {node.gate === "vote" && (
          <VoteK key={node.id} node={node} n={n} readOnly={readOnly}
                 onK={(k) => onChange(setGate(tree, node.id, "vote", k))} />
        )}
        {node.gate === "vote" && voteWarnings({ nodes: [node] }).map((w) => (
          <InlineError key={w.id} warning>{w.msg.charAt(0).toUpperCase() + w.msg.slice(1)}.</InlineError>
        ))}
        </Panel.Section>
        {!readOnly && reusable.length > 0 && (
          <Panel.Section title="A shared event" fold={false} bodyClassName="ft-panel">
            <Field label="Add an event already in the tree" size="compact"
                   help="The same event, such as a power supply two pumps share: counted once, however many gates it's under.">
              <Select id="ft-reuse" value="" placeholder="Pick a basic event…"
                      options={reusable.map((e) => ({ value: e.id, label: e.label || "(no name yet)", hint: gatesOver(tree, e.id).map((x) => x.label).join(", ") }))}
                      onChange={(id) => onChange(addRepeat(tree, node.id, id))} />
            </Field>
          </Panel.Section>
        )}
      </Panel>
    );
  }

  const over = gatesOver(tree, node.id);
  const twin = sharedNames(tree).find((s) => s.ids.includes(node.id));
  const setData = (data) => onChange(setEventData(tree, node.id, { placeholder: node.placeholder, ...data }));
  return (
    <Panel mode="side" className={className} ariaLabel="Selected" legacyClass=""
           kind="Basic event" kindIcon={<span className="ft-mark ft-mark-event" aria-hidden="true" />}
           title={node.label || "(no name yet)"} answer={eventSummary(node, unit, perMillionRates(tree))}
           status={node.placeholder ? <Chip title="Guessed data: replace before relying on the results">Placeholder</Chip> : null}>
      <Panel.Section className="ft-panel">
      <Field label="Name" size="compact">
        <TextInput value={node.label} disabled={readOnly} maxLength={120}
                   onChange={(e) => onChange(rename(tree, node.id, e.target.value))} />
      </Field>
      {over.length > 1 && <p className="text-muted">Under {over.length} gates ({over.map((x) => x.label).join(", ")}): one event, counted once.</p>}
      {twin && <SharedName twin={twin} readOnly={readOnly} onMerge={() => onChange(mergeEvents(tree, twin.ids))} />}
      </Panel.Section>
      <Panel.Section title="Failure data" fold={false} bodyClassName="ft-panel">
      <div>
        <SegmentedControl label="Failure data" size="sm" value={source}
          options={[
            { value: "model", label: "Life model", title: "A saved model, a failure rate or Weibull parameters", disabled: readOnly },
            { value: "fixed", label: "Fixed probability", title: "A probability that doesn't change with time (an unavailability q)", disabled: readOnly },
            { value: "none", label: "Not yet", disabled: readOnly },
          ]}
          onChange={(v) => {
            setSource(v);
            if (v === "none") setData({});
            if (v === "fixed" && qText !== "" && !qBad) setData({ probability: q });
          }} />
      </div>
      {source === "model" && (
        <fieldset disabled={readOnly} className="ft-plain">
          <ModelPicker key={node.id} value={node.model || null} rbdBlock meanEntry="Mean life (MTBF)" unit={unit}
                       onChange={(m) => { if (m) setData({ model: m }); }} />
        </fieldset>
      )}
      {source === "fixed" && (
        <Field label="Probability it has occurred (q, 0 to 1)" size="compact"
               error={qBad ? "Enter a probability between 0 and 1." : null}
               help="The same at every time: a demand failure or an unavailability.">
          <TextInput type="number" inputMode="decimal" min="0" max="1" step="any" value={qText} disabled={readOnly}
                 aria-invalid={qBad || undefined}
                 onChange={(e) => {
                   setQText(e.target.value);
                   const v = Number(e.target.value);
                   if (e.target.value !== "" && Number.isFinite(v) && v >= 0 && v <= 1) setData({ probability: v });
                 }} />
        </Field>
      )}
      {source === "none" && <p className="text-muted">Set its data before analysing: a model, a rate or a probability. A guess is fine if you mark it.</p>}
      {source !== "none" && (
        <Checkbox className="ft-check" checked={!!node.placeholder} disabled={readOnly}
                  onChange={(e) => onChange(setEventData(tree, node.id, { model: node.model, probability: node.probability, placeholder: e.target.checked }))}
                  label="This is a guess (placeholder): flag it on every result until it's replaced" />
      )}
      </Panel.Section>
    </Panel>
  );
}

function TopCurve({ result }) {
  const c = result.curve;
  if (!c) return null;
  const u = result.unit ? ` ${result.unit}` : "";
  return (
    <div className="ft-section">
      <div className="rbd-section-head">Top event probability over time</div>
      <Plot
        download="Top event probability"
        data={[
          ...(c.low && c.high ? bandPair(c.t, c.low, c.high, { name: `${LEVEL_TEXT} two-sided` }) : []),
          fitLine({ x: c.t, y: c.probability, name: "F(t)", hovertemplate: `t = %{x:,.4~g}${u}<br>F(t) = %{y:.3~g}<extra></extra>` }),
        ]}
        layout={{
          height: 260, showlegend: false,
          xaxis: { title: { text: `Time${result.unit ? ` (${result.unit})` : ""}` } },
          yaxis: { title: { text: "Probability" }, rangemode: "tozero" },
          shapes: result.t != null ? [{ type: "line", x0: result.t, x1: result.t, yref: "paper", y0: 0, y1: 1, line: { dash: "dot", width: 1 } }] : [],
        }}
      />
    </div>
  );
}

// System models › Fault trees › one tree: the outline editor, the selected
// node's fields, and the analysis (top event, drawn tree, cut sets, importance).
export default function FaultTreeEditor() {
  const { id: routeId } = useParams();
  const isNew = !routeId || routeId === "new";
  const navigate = useNavigate();
  const location = useLocation();
  const imported = isNew ? location.state?.imported : null;
  const confirm = useConfirm();
  const askText = useAskText();

  const [doc, setDoc] = useState(null); // the saved summary: {id, name, updated_at, read_only, is_sample, rbd_id}
  const [name, setName] = useState(imported?.name || UNTITLED);
  const [tree, setTree] = useState(() => imported?.tree || emptyTree());
  const [notes, setNotes] = useState(imported?.notes || []);
  const [dirty, setDirty] = useState(!!imported);
  useLeaveGuard(() => dirty, () => confirm(leaveConfirm("fault tree")));
  const [loadError, setLoadError] = useState(null);
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const [selected, setSelected] = useState(null); // a row key
  const [menuKey, setMenuKey] = useState(null);
  const [result, setResult] = useState(null);
  const [analysis, setAnalysis] = useState({ phase: "idle", error: null, sig: null });
  const [tInput, setTInput] = useState("");

  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (isNew) return;
    setLoadError(null);
    getFaultTree(routeId)
      .then((d) => {
        setDoc(d);
        setName(d.name);
        setTree(d.tree);
        setTInput(d.tree?.evaluate_at != null ? String(d.tree.evaluate_at) : "");
        setDirty(false);
        setNotes([]);
        setSelected(null);
      })
      .catch((e) => setLoadError(e.message || String(e)));
  }, [routeId, isNew, attempt]);

  const viewOnly = useViewOnly();
  const readOnly = !!doc?.read_only; // a sample: edits are kept by "Save a copy"
  const room = usePlaces("fault_trees", doc?.id); // the Free plan's places
  const full = !doc || doc.read_only ? room.hit : null; // a save that makes a new one
  const rows = useMemo(() => outlineRows(tree), [tree]);
  const issues = useMemo(() => treeIssues(tree), [tree]);
  // Open as RBD greyed with its reason when the tree has gates a block diagram can't draw (DES-J11).
  const noRbd = useMemo(() => rbdBlocker(tree), [tree]);
  // Vote gates that are likely set wrong (1 of n is an OR; a name stating
  // another vote): flagged, but they don't stop the analysis.
  const warnings = useMemo(() => voteWarnings(tree), [tree]);
  const issueOf = useMemo(() => Object.fromEntries([...warnings, ...issues].map((i) => [i.id, i.text])),
    [issues, warnings]);
  const selRow = rows.find((r) => r.key === selected) || rows[0];
  const selNode = selRow ? nodeOf(tree, selRow.id) : null;
  const sig = useMemo(() => JSON.stringify(tree), [tree]);

  const edit = (next) => {
    setTree(next);
    setDirty(true);
  };

  // Analyse whenever the tree is complete and has changed (a short pause after typing).
  const runAnalysis = useCallback(async (t) => {
    setAnalysis((a) => ({ ...a, phase: "loading", error: null }));
    try {
      const res = await analyseFaultTree(tree, t === "" || t == null ? null : Number(t));
      setResult(res);
      setAnalysis({ phase: "idle", error: null, sig });
    } catch (err) {
      setResult(null);
      setAnalysis({ phase: "error", error: err, sig });
    }
  }, [tree, sig]);
  useEffect(() => {
    if (issues.length || analysis.sig === sig) return undefined;
    const timer = setTimeout(() => runAnalysis(tInput), 500);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sig, issues.length]);

  const actions = {
    unit: tree.unit,
    perMillion: perMillionRates(tree),
    readOnlyRows: false,
    add: (row, type) => {
      const { tree: next, id } = addChild(tree, row.id, type);
      edit(next);
      setSelected(`${row.key}/${id}`);
    },
    canReuse: (row) => reusableEvents(tree, row.id).length > 0,
    // The panel's list of them, open to type in.
    reuse: (row) => {
      setSelected(row.key);
      setTimeout(() => document.getElementById("ft-reuse")?.click(), 60);
    },
    gate: (row, g) => edit(setGate(tree, row.id, g)),
    rename: async (row) => {
      const label = changedText(await askText({ title: "Rename", label: "Name", value: row.node.label, confirmLabel: "Rename" }), row.node.label);
      if (label) edit(rename(tree, row.id, label));
    },
    move: (row, dir) => {
      edit(moveRow(tree, row, dir));
      const parentKey = row.key.slice(0, row.key.lastIndexOf("/"));
      setSelected(`${parentKey}/${row.id}`);
    },
    indent: (row) => {
      const next = indentRow(tree, row);
      if (!next) return setError("There's no gate just above it to move it into.");
      setError(null);
      edit(next);
    },
    outdent: (row) => {
      const next = outdentRow(tree, rows, row);
      if (!next) return setError("It's already directly under the top event.");
      setError(null);
      edit(next);
    },
    remove: async (row) => {
      const below = (row.node.inputs || []).length;
      if (below && !(await confirm({
        title: `Delete “${row.node.label}”?`,
        body: "Its whole branch goes with it (a basic event used elsewhere in the tree stays there).",
        confirmLabel: "Delete branch", destructive: true,
      }))) return;
      edit(removeRow(tree, row));
      setSelected(null);
    },
  };

  const [naming, setNaming] = useState(null); // the first save's dialog: the name in it
  const send = async (saveName) => {
    const copy = readOnly || !doc;
    const saved = await saveFaultTree(copy && readOnly ? `${itemName(doc)} (copy)` : saveName, tree,
      copy ? null : doc.id, copy ? null : doc.updated_at);
    setNaming(null);
    setDoc(saved);
    setName(saved.name);
    setTree(saved.tree);
    setDirty(false);
    if (copy) navigate(`${FAULT_TREES_PATH}/${saved.id}`, { replace: !readOnly });
  };
  const save = async () => {
    setError(null);
    if (!doc) {
      // The first save asks for the tree's name, starting from the top event's. A refusal shows in the dialog.
      const top = nodeOf(tree, tree.top)?.label?.trim();
      setNaming(name === UNTITLED && top && top !== "Top event" ? top : name);
      return;
    }
    setSaving(true);
    try {
      await send(name);
    } catch (err) {
      setError(err); // past the Free limit: the upgrade card
    } finally {
      setSaving(false);
    }
  };

  const onRename = async () => {
    const next = changedText(await askText(renamePrompt({ kind: "fault tree", name })), name);
    if (next) {
      setName(next);
      setDirty(true);
    }
  };

  const onOpenRbd = async () => {
    setError(null);
    try {
      const made = await faultTreeToRbd(doc.id);
      // Saved: open it, with what the conversion noted above the diagram.
      navigate(`/systems/b/${made.rbd_id}`, { state: { fromFaultTree: { tree: name, notes: made.notes || [] } } });
    } catch (err) {
      setError(err); // the RBD limit refuses it too
    }
  };

  const onDelete = async () => {
    if (!(await confirm(deleteOrRemoveConfirm(doc, "fault tree", { name: itemName(doc) })))) return;
    try {
      await deleteFaultTree(doc.id);
      navigate(FAULT_TREES_PATH);
    } catch (err) {
      setError(err.message);
    }
  };

  const crumbs = [{ label: SYSTEM_MODELS_LABEL, to: RBDS_PATH }, { label: FAULT_TREES_TITLE, to: FAULT_TREES_PATH }];
  if (loadError) {
    return (
      <div className="app">
        <PageHeader crumbs={crumbs} title="Fault tree" />
        <LoadFailed onRetry={() => setAttempt((n) => n + 1)} error={loadError} to={FAULT_TREES_PATH} label="See all fault trees" notFound="Fault tree not found." />
      </div>
    );
  }
  if (!isNew && !doc) {
    return (
      <div className="app">
        <PageHeader crumbs={crumbs} title="Fault tree" />
        <Loading card />
      </div>
    );
  }

  const nGates = tree.nodes.filter((n) => n.type === "gate").length;
  const nEvents = tree.nodes.length - nGates;
  const timed = result?.kind === "reliability";
  const stale = result && analysis.sig !== sig;
  const unitWord = plainUnit(result?.unit);
  const answer = result ? topEventAnswer(result, unitWord) : null;

  return (
    <div className="app ft-editor">
      <PageTitle name={doc ? itemName(doc) : name} />
      <PageHeader
        crumbs={crumbs}
        title={doc ? itemName({ ...doc, name }) : name}
        id={doc?.id}
        badges={<>
          {doc?.is_sample && <Chip>Sample</Chip>}
          {(dirty || !doc) && <Chip title="Changes not saved yet">Unsaved</Chip>}
        </>}
        meta={`${nGates} gate${nGates === 1 ? "" : "s"} · ${nEvents} basic event${nEvents === 1 ? "" : "s"}${tree.unit ? ` · ${tree.unit}` : ""}`}
        primary={
          <Button onClick={save} disabled={saving || !!full || (!dirty && !!doc && !readOnly)} reason={capReason("fault_trees", full) || null}>
            {saving ? "Saving…" : readOnly ? "Save a copy" : "Save"}
          </Button>
        }
        actions={doc && (
          <>
            <button className="secondary" onClick={onOpenRbd} disabled={!!issues.length || !!noRbd}
                    title={issues.length || noRbd ? undefined : "Make an RBD from this tree (OR = series, AND = parallel, SPARE = standby)"}>
              Open as RBD
            </button>
            {issues.length > 0 ? <Reason>Finish the tree first</Reason> : noRbd && <Reason>{noRbd}</Reason>}
          </>
        )}
        menu={<>
          {!readOnly && <button className="ovm-item" onClick={onRename}>Rename…</button>}
          <button className="ovm-item" disabled={!!issues.length}
                  onClick={() => downloadFaultTreeOpenPsa(name, tree, result?.t ?? null).catch((e) => setError(e.message))}>
            Export Open-PSA XML
          </button>
          {doc && <DeleteMenuItem item={doc} onDelete={onDelete} label={doc.is_sample ? "Hide this sample" : null} />}
        </>}
      >
        {readOnly && (viewOnly
          ? <p className="text-muted ft-head-note">{viewOnly} You can try a change here and see its results, but it isn&rsquo;t saved.</p>
          : <p className="text-muted ft-head-note">A shared sample: change anything you like, then <b>Save a copy</b> to keep it.</p>)}
      </PageHeader>

      {notes.length > 0 && (
        <Card className="ft-notes">
          <b>Import notes</b>
          <ul>{notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
        </Card>
      )}
      {naming != null && (
        <FormModal title="Save fault tree" className="modal-sm" submitLabel="Save fault tree" submitOnEnter
                   canSubmit={!!naming.trim()} missing={naming.trim() ? null : "Give the fault tree a name to save it."}
                   onClose={() => setNaming(null)} onSubmit={() => send(naming.trim())}>
          <LastPlaceNote last={room.last} />
          <Field label="Name">
            <TextInput autoFocus value={naming} maxLength={200} onChange={(e) => setNaming(e.target.value)} />
          </Field>
        </FormModal>
      )}
      {doc?.rbd_id && (
        <p className="text-muted">An RBD was made from this tree: <a href={`/systems/b/${doc.rbd_id}`} onClick={(e) => { e.preventDefault(); navigate(`/systems/b/${doc.rbd_id}`); }}>open it</a>. It doesn't follow later edits to the tree.</p>
      )}
      {isNew && !doc && !isCapRefusal(error) && <NewCapNotice kind="fault_trees" can="build one and see its results here" hit={room.hit} />}
      <ErrorNotice error={error} />

      <div className="ft-layout">
        <Card as="section" className="ft-outline" aria-label="The tree">
          <div className="cluster justify-between gap-3">
            <b>The tree</b>
            <Field label="Time unit" size="compact" className="ft-unit">
              <TextInput value={tree.unit || ""} maxLength={40} placeholder="e.g. Hours"
                         onChange={(e) => edit({ ...tree, unit: e.target.value })} />
            </Field>
          </div>
          <p className="text-muted">Select a row to edit it; its ⋯ menu (or a right-click) adds, moves and deletes.</p>
          <ul className="ft-rows" role="list">
            {rows.map((row) => (
              <OutlineRow key={row.key} row={row} selected={selRow?.key === row.key} issue={issueOf[row.id]}
                menuAt={menuKey?.key === row.key ? menuKey.at : null} onSelect={() => setSelected(row.key)}
                onMenu={(at) => setMenuKey({ key: row.key, at })} onCloseMenu={() => setMenuKey(null)} actions={actions} />
            ))}
          </ul>
        </Card>
        {selNode && (
          <NodePanel tree={tree} node={selNode} unit={tree.unit} onChange={edit} readOnly={false} className="ft-side"
                     isTop={selRow?.depth === 0} onAdd={(gid, type) => actions.add(selRow, type)} />
        )}
      </div>

      <section className="ft-results" aria-label="Results">
        <h2 className="psec-title">Results</h2>
        {issues.length > 0 ? (
          <Card className="ft-todo">
            <b>To see the results, finish the tree:</b>
            <ul>{issues.slice(0, 8).map((i) => <li key={i.id}>{i.text}</li>)}</ul>
            {issues.length > 8 && <p className="text-muted">…and {issues.length - 8} more.</p>}
          </Card>
        ) : (
          <>
            {warnings.length > 0 && (
              <Card className="note ft-todo" role="status">
                <b>Check {warnings.length === 1 ? "this vote gate" : "these vote gates"}:</b>
                <ul>{warnings.map((w) => <li key={w.id}>{w.text}</li>)}</ul>
              </Card>
            )}
            {sharedNames(tree).map((s) => (
              <SharedName key={s.ids.join()} twin={s} readOnly={false} onMerge={() => { edit(mergeEvents(tree, s.ids)); setSelected(null); }} />
            ))}
            {analysis.error?.code === "pro_required" && (
              // Dynamic gates sharing basic events: only a simulation works it out, and that's Pro.
              <ProPrompt title="This tree needs a simulation">
                {analysis.error.message}
              </ProPrompt>
            )}
            {analysis.error && analysis.error.code !== "pro_required" && (
              // A failed evaluation (FSE-J06: "Failed to fetch"): plain words, and a way to run it again.
              <Callout tone="danger" actions={
                <button className="secondary" disabled={analysis.phase === "loading"}
                        onClick={() => runAnalysis(tInput)}>Try again</button>
              }>
                {plainLoadError(analysis.error)}
              </Callout>
            )}
            {analysis.phase === "loading" && !result && <p className="text-muted">Working out the top event…</p>}
            {result && (
              <div className={stale ? "ft-stale" : undefined}>
                {timed && (
                  <form className="ft-controls" onSubmit={(e) => { e.preventDefault(); runAnalysis(tInput); }}>
                    <Field label="Running time">
                      <QuantityInput unit={result.unit || null} min="0" chars={8} value={tInput}
                                     placeholder={result.t_default != null ? String(roundSig(result.t_default, 4)) : "auto"}
                                     onChange={(v) => { setTInput(v); edit(withEvaluateAt(tree, v)); }} />
                    </Field>
                    <button type="submit" disabled={analysis.phase === "loading"}>
                      {analysis.phase === "loading" ? "Evaluating…" : "Evaluate"}
                    </button>
                  </form>
                )}
                <ResultSummary tone={answer.tone} stats={answer.tiles}>
                  {answer.note ? `${answer.note} ` : ""}
                  {timed && result.t === result.t_default
                    ? "Evaluated at the time the top event reaches about 10% (reliability about 90%); type another time above to change it. "
                    : ""}
                  {methodText(result)}
                  {stale && " Updating…"}
                </ResultSummary>
                <UnitConversions result={result} />
                {/* A vote gate's note is the "Check this vote gate" card's, said once there. */}
                {result.notes?.filter((n) => !n.startsWith("Vote gate ")).map((n, i) => <Callout tone="warning" role={null} key={i}>{n}</Callout>)}
                <TopCurve result={result} />
                <div className="ft-section">
                  <div className="rbd-section-head">The tree, drawn</div>
                  <ReactFlowProvider>
                    <TreeCanvas key={analysis.sig} result={result} name={name} active />
                  </ReactFlowProvider>
                </div>
                <CutSetTable result={result} name={name} />
                <ImportanceTable result={result} />
              </div>
            )}
          </>
        )}
      </section>
    </div>
  );
}
