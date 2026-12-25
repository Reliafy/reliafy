import { useEffect, useMemo, useRef, useState } from "react";
import ImportPane from "./ImportPane.jsx";
import Select from "./Select.jsx";
import ExcelSheetPicker, { useExcelInspection } from "./ExcelSheetPicker.jsx";
import SheetColumnMapper, { mappingComplete } from "./SheetColumnMapper.jsx";
import { excelTable, importPositionRcm, previewPositionRcmImport } from "../api.js";
import { WORKSHEET_ACCEPT, columnsAllMatched, importSummary, isCsvFile, planFields, planMapping, planSummary } from "../rcmImport.js";
import { Checkbox } from "./ui/Controls.jsx";
import { formatCount } from "../format.js";
import { everyText } from "../rcmWorksheet.js";
import Loading from "./ui/Loading.jsx";
import Callout from "./ui/Callout.jsx";
import Fold from "./ui/Fold.jsx";
import ImportOwnPoints, { NotBrought, addOwnPoint } from "./ImportOwnPoints.jsx";
import { pointRows } from "../importPoints.js";

const CONSEQUENCES = [
  ["safety", "Safety"],
  ["environmental", "Environmental"],
  ["operational", "Operational"],
  ["non_operational", "Non-operational"],
  ["hidden", "Hidden (category to say)"],
];
const OUTCOMES = [
  ["on_condition", "On condition"],
  ["fixed_interval", "Replace at age"],
  ["rtf:random", "Run to failure — failures are random"],
  ["rtf:uneconomic", "Run to failure — prevention isn't economic"],
  ["failure_finding", "Failure finding"],
  ["redesign", "Redesign"],
  ["accept", "Accept"],
];

// Import an FMEA / RCM worksheet onto a position's RCM (``position``: {id,
// name}), in the Explorer's table area with the tree beside it (ImportPane: a
// TablePane, not a dialog; ``phone``: it takes the screen). Pick the file (Excel, or CSV: no sheet to pick), the sheet and
// header row, map columns (function / functional failure / failure mode /
// effects / consequence / decision…), check how consequence and decision
// values map onto Reliafy's categories, then add it. The preview says what it
// adds and what's there already, and the import only adds.
//
// ``mode="plan"`` (the Maintenance tab's Import maintenance plan…): the same
// file, sheet and preview, but the mapping is a task's own columns only (Task,
// Interval and its unit, task type, Task ID, trade, labour hours, tools, spares…) and each row
// becomes a task on the position: no functions, failures, consequences or
// decision values (rcmImport.js planFields).
// ``dirtyRef``: set while closing would lose something (a file chosen), so the
// Explorer asks before another tab takes the pane away.
export default function RcmImportPane({ position, onClose, onImported, mode = "rcm", phone = false, dirtyRef = null }) {
  const plan = mode === "plan";
  const fileRef = useRef(null);
  const [file, setFile] = useState(null);
  const [step, setStep] = useState("file"); // file | sheet | map | points
  const csv = isCsvFile(file);
  const { inspection, error: inspectError, loading } = useExcelInspection(csv ? null : file);
  const [sel, setSel] = useState(null);
  const [table, setTable] = useState(null);
  const [mapping, setMapping] = useState({});
  // How many columns matched by name, when that's all of them: the mapping is folded to a line saying so.
  const [matched, setMatched] = useState({ all: 0, changed: false });
  const [extras, setExtras] = useState([]);
  const [extrasOn, setExtrasOn] = useState(true);
  const [consequenceMap, setConsequenceMap] = useState({});
  const [outcomeMap, setOutcomeMap] = useState({});
  const [preview, setPreview] = useState(null);
  const [previewError, setPreviewError] = useState(null);
  // A CSV read straight after it's picked (no sheet to choose): its wait and any failure show
  // in the file step. The steps' own sends (Next, Add) are ImportPane's.
  const [reading, setReading] = useState(false);
  // Imported: its answer, and the measuring points its checks read, as this position's own to add.
  const [added, setAdded] = useState(null);
  const [points, setPoints] = useState([]);
  const [readError, setReadError] = useState(null);

  useEffect(() => {
    if (dirtyRef) dirtyRef.current = !!file && step !== "points";
  }, [file, step, dirtyRef]);
  useEffect(() => () => { if (dirtyRef) dirtyRef.current = false; }, [dirtyRef]);

  useEffect(() => {
    const first = inspection?.sheets?.find((s) => s.rows > 0) || inspection?.sheets?.[0];
    if (first) setSel({ sheet: first.name, headerRow: first.guessed_header_row });
  }, [inspection]);

  const pick = (f) => {
    if (!f || reading) return;
    setFile(f);
    setReadError(null);
    if (isCsvFile(f)) {
      // One table, its header on the first line: straight to the columns.
      const whole = { sheet: null, headerRow: null };
      setSel(whole);
      setReading(true);
      toMapping(f, whole).catch((e) => { setFile(null); setReadError(e.message); }).finally(() => setReading(false));
    } else setStep("sheet");
  };

  // The table to map, from the sheet and header row chosen (a refusal throws, for the step to show).
  const toMapping = async (f = file, at = sel) => {
    const t = await excelTable(f, at.sheet, at.headerRow, "rcm");
    setTable(t);
    const guess = plan ? planMapping(t.guess) : t.guess || {};
    setMapping(guess);
    setMatched({ all: columnsAllMatched(t.columns, guess), changed: false });
    setExtras(t.extra_columns || []);
    setConsequenceMap({});
    setOutcomeMap({});
    setPreview(null);
    setStep("map");
  };

  const options = useMemo(() => ({
    mapping,
    consequence_map: consequenceMap,
    outcome_map: outcomeMap,
    extra_columns: extrasOn && !plan ? extras : [],
  }), [mapping, consequenceMap, outcomeMap, extras, extrasOn, plan]);

  // Failure mode isn't required here: a plain plan (a task on each row, no failure modes yet)
  // imports as tasks on the position, to link to failure modes later. One of the two is.
  // A plan: only a task's columns, Task and Interval required.
  const fields = useMemo(() => (plan ? planFields(table?.fields)
    : (table?.fields || []).map((f) => (f.id === "mode" ? { ...f, required: false } : f))), [table, plan]);
  const ready = table && mappingComplete(fields, mapping, plan ? null : ["mode", "task", "causes"]);

  // Live preview from the server (debounced) whenever the mapping changes.
  useEffect(() => {
    if (step !== "map" || !ready) { setPreview(null); return undefined; }
    let live = true;
    const t = setTimeout(() => {
      previewPositionRcmImport(position.id, file, sel.sheet, sel.headerRow, options)
        .then((p) => { if (live) { setPreview(p); setPreviewError(null); } })
        .catch((e) => { if (live) { setPreview(null); setPreviewError(e.message); } });
    }, 300);
    return () => { live = false; clearTimeout(t); };
  }, [step, ready, file, sel, options, position]);

  const unmapped = table ? table.columns.filter((c) => !Object.values(mapping).includes(c)) : [];

  const doImport = async () => {
    const done = await importPositionRcm(position.id, file, sel.sheet, sel.headerRow, options);
    if (!done.ok) {
      setPreview(done);
      throw new Error("Nothing was added: fix the rows listed and try again.");
    }
    // The checks it added read points on the position the file came from: this one's own are offered next.
    const at = done.left?.points?.length ? table.columns.indexOf(mapping.position) : -1;
    const from = at < 0 ? "" : String(table.rows[0]?.[at] || "").split(" › ")[0];
    const rows = pointRows((done.left?.points || []).filter((p) => p.task_id), from, position.name);
    if (!rows.length) { onImported(done); return; }
    setAdded(done);
    setPoints(rows);
    setStep("points");
  };

  // Each ticked point in turn; one that's refused stays, with the ones after it, and says why.
  const addPoints = async () => {
    for (const row of points) {
      if (!row.on || row.done) continue;
      await addOwnPoint(row);
      setPoints((all) => all.map((r) => (r.key === row.key ? { ...r, done: true } : r)));
    }
    onImported(added);
  };

  const summary = preview ? (plan ? planSummary(preview.counts) : importSummary(preview.counts)) : null;
  const canImport = !!(ready && preview && preview.ok && !summary.nothing);

  // Each step's footer (FormModal's, in ImportPane): Cancel, Back (past the file), and the step's own action;
  // a greyed action says why, and the last step says what it adds (the full preview is above,
  // maybe out of view).
  const steps = {
    file: {
      submitLabel: "Next",
      canSubmit: false,
      missing: reading ? "Reading the file…" : "Choose the file to import.",
      onSubmit: async () => {},
    },
    sheet: {
      submitLabel: "Next: map columns",
      pendingLabel: "Reading…",
      canSubmit: !!(sel && inspection),
      missing: loading ? "Reading the workbook…" : !inspection ? "Choose another file: this one couldn't be read." : "",
      onSubmit: () => toMapping(),
      onBack: () => { setFile(null); setStep("file"); },
    },
    map: {
      submitLabel: `Add to “${clip(position.name, 40)}”`,
      pendingLabel: "Adding…",
      canSubmit: canImport,
      missing: !ready ? "Map the columns marked as needed to go on."
        : !preview ? (previewError ? "The preview didn't load: see above." : "Reading the columns…")
          : preview.errors?.length ? "Fix the rows listed, then try again."
            : summary.nothing ? "Nothing new to add." : "",
      note: summary && !summary.nothing ? `Adds ${summary.adds.join(" · ")}.` : null,
      onSubmit: doImport,
      onBack: () => (csv ? (setFile(null), setStep("file")) : setStep("sheet")),
    },
    points: {
      submitLabel: `Add ${countText(points.filter((r) => r.on).length, "measuring point") || "measuring points"}`,
      pendingLabel: "Adding…",
      cancelLabel: "Not now",
      canSubmit: points.some((r) => r.on) && points.every((r) => !r.on || r.name.trim()),
      missing: points.some((r) => r.on) ? "Name each point ticked." : "Tick a measuring point to add it.",
      onSubmit: addPoints,
    },
  };
  const at = steps[step];
  const folded = matched.all > 0 && ready;
  const mapper = step === "map" && table && (
    <SheetColumnMapper fields={fields} columns={table.columns} mapping={mapping} rows={table.rows}
                       onChange={(m) => { setMapping(m); setMatched((x) => ({ ...x, changed: true })); }} />
  );

  return (
    <ImportPane title={plan ? "Import a maintenance plan" : "Import a worksheet"} subject={position.name}
                phone={phone} dirty={!!file && !added} step={step} className="rcm-import"
                onClose={() => (added ? onImported(added) : onClose())} {...at}>
      {step === "file" && (
        <div className="fit-step">
          {plan ? (
            <>
              <p className="text-muted import-pane-intro">
                The maintenance plan you have, one task per row — columns like Task, Interval and
                Interval unit, and optionally Task ID, Trade, Labour hours, Tools, Spares, Consumables, Permits,
                Downtime hours and Cost each time.
              </p>
              <p className="text-muted import-pane-intro">
                Each task is added to {clip(position.name)}, ready to link to the failure modes it prevents on
                the RCM tab. Nothing there is changed or removed: a task with the same Task ID (or, without one,
                the same name) is left as it is, so importing the same file again adds nothing.
              </p>
            </>
          ) : (
            <>
              <p className="text-muted import-pane-intro">
                An FMEA or RCM worksheet with one row per failure mode — columns like Function,
                Functional failure, Failure mode, Effects, Consequence, Task and Interval. Blank
                function / failure cells carry down from the row above, as in most worksheets. For a
                maintenance plan with no failure modes yet, use Import maintenance plan… on the Maintenance tab.
              </p>
              <p className="text-muted import-pane-intro">
                It's added to {clip(position.name)}'s RCM. Nothing there is changed or removed: a function or
                functional failure with the same words is used as it is, and a failure mode already there is left
                alone unless nothing is decided on it yet, when it takes the file's decision. Importing the same
                file again adds nothing.
              </p>
              <p className="text-muted import-pane-intro">
                The same analysis on a like position: choose Export CSV on the one that has it, then import that file
                here. Its Position column puts each row on the same place inside {clip(position.name)}.
              </p>
            </>
          )}
          {reading && <Loading inline as="p" label="Reading the file…" />}
          {readError && <Callout tone="danger">{readError}</Callout>}
          <div className="dropzone" onClick={() => fileRef.current?.click()}
               onDragOver={(e) => e.preventDefault()}
               onDrop={(e) => { e.preventDefault(); pick(e.dataTransfer.files?.[0]); }}>
            <span className="dz-big">Drop an Excel workbook or a CSV file here or <strong>click to browse</strong></span>
            <span className="dz-hint">.xlsx or .csv</span>
            <input ref={fileRef} type="file" accept={WORKSHEET_ACCEPT} hidden
                   aria-label={plan ? "Maintenance plan file" : "Worksheet file"}
                   onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} />
          </div>
        </div>
      )}

      {step === "sheet" && (
        <div className="fit-step">
          {loading && <Loading inline as="p" label="Reading the workbook…" />}
          {inspectError && <Callout tone="danger">{inspectError}</Callout>}
          {inspection && sel && <ExcelSheetPicker inspection={inspection} value={sel} onChange={setSel} />}
        </div>
      )}

      {step === "points" && <ImportOwnPoints rows={points} name={clip(position.name)} onChange={setPoints} />}

      {step === "map" && table && (
        <div className="fit-step">
          <p className="text-muted import-pane-lead">
            {folded ? <><b>{table.sheet}</b> · {formatCount(table.n_rows)} row{table.n_rows === 1 ? "" : "s"}.</> : plan ? (
              <><b>{table.sheet}</b> · {formatCount(table.n_rows)} rows. Map Task and Interval: each row
              with a task becomes a task on {clip(position.name)}. A row with no interval is left out.</>
            ) : (
              <><b>{table.sheet}</b> · {formatCount(table.n_rows)} rows. Map Failure mode, or Task for
              a plain maintenance plan: a row with a task and no failure mode becomes a task on {clip(position.name)},
              ready to link to a failure mode. A missing Function or Functional failure column puts everything under “Imported”.</>
            )}
          </p>
          {folded ? (
            <Fold title="Columns" summary={matched.changed ? "Changed by you" : `All ${formatCount(matched.all)} matched by name`}>{mapper}</Fold>
          ) : mapper}

          {!plan && (!folded || matched.changed) && unmapped.length > 0 && (
            <div className="stack">
              <Checkbox className="ds-check" checked={extrasOn} onChange={(e) => setExtrasOn(e.target.checked)}
                        label="Keep the other columns ticked here in each failure mode's notes" />
              {extrasOn && (
                <div className="xl-chips">
                  {unmapped.map((c) => (
                    <Checkbox key={c} className={"xl-chip" + (extras.includes(c) ? " on" : "")} checked={extras.includes(c)}
                              onChange={(e) => setExtras((cur) => e.target.checked ? [...cur, c] : cur.filter((x) => x !== c))}
                              label={c} />
                  ))}
                </div>
              )}
            </div>
          )}

          {previewError && <Callout tone="danger">{previewError}</Callout>}
          {preview && plan && <PositionResult preview={preview} summary={summary} name={position.name} plan />}
          {preview && !plan && (
            <>
              <ValueMap title="Consequence values" items={preview.values.consequence} choices={CONSEQUENCES}
                        map={consequenceMap} setMap={setConsequenceMap} />
              <ValueMap
                title={preview.outcome_source === "task" ? "Decision type — read from the Task column" : "Decision type values"}
                items={preview.values.outcome} choices={OUTCOMES} map={outcomeMap} setMap={setOutcomeMap} />
              <PositionResult preview={preview} summary={summary} name={position.name} />
            </>
          )}
        </div>
      )}
    </ImportPane>
  );
}

// Distinct cell values -> Reliafy categories. Unlisted values use the server's
// guess (shown as "auto"); "Leave unset" keeps the mode undecided.
function ValueMap({ title, items, choices, map, setMap }) {
  if (!items?.length) return null;
  const options = [{ value: "", label: "Leave unset" }, ...choices.map(([value, label]) => ({ value, label }))];
  const unmappedCount = items.filter((it) => !(map[it.value] ?? it.guess)).length;
  return (
    <div className="xl-valuemap">
      <div className="ds-section-h">
        {title}
        {unmappedCount > 0 && <span className="text-muted sm"> · {unmappedCount} not mapped</span>}
      </div>
      <div className="xl-valuemap-grid">
        {items.map((it) => {
          const value = map[it.value] ?? it.guess ?? "";
          const auto = !(it.value in map) && it.guess;
          return (
            <div key={it.value} className={"xl-value" + (value ? "" : " unset")}>
              <span className="xl-value-raw" title={it.value}>
                {it.value} <span className="text-muted sm">×{it.count}</span>
              </span>
              <Select value={value} onChange={(v) => setMap((m) => ({ ...m, [it.value]: v }))} options={options} />
              {auto && <span className="xl-auto">Auto</span>}
              {!value && it.hint && <span className="xl-value-hint">{it.hint}</span>}
            </div>
          );
        })}
      </div>
    </div>
  );
}

const clip = (text, max = 60) => (String(text || "").length > max ? `${String(text).slice(0, max - 1)}…` : String(text || ""));

const countText = (n, one) => (n ? `${formatCount(n)} ${one}${n === 1 ? "" : "s"}` : null);

// What the worksheet adds to the position (the preview: nothing written yet),
// what's there already, and any rows in error (then nothing can be added).
function PositionResult({ preview, summary, name, plan = false }) {
  const notes = [...(preview.notes || []), ...(preview.warnings || [])];
  return (
    <div className="xl-summary" data-testid="rcm-import-result">
      <div className="ds-section-h">What this adds to {clip(name)}</div>
      <p>
        {summary.nothing ? <b>Nothing new: it's all on {clip(name)} already.</b>
          : <>Adds {summary.adds.map((t, i) => <span key={t}>{i ? " · " : ""}<b>{t}</b></span>)}</>}
      </p>
      {summary.there.length > 0 && (
        <p className="text-muted sm">Already there, left as they are: {summary.there.join(" · ")}.</p>
      )}
      {/* More than one position: how much goes on each. */}
      {!plan && preview.positions?.length > 1 && (
        <ul className="xl-tree" data-testid="rcm-import-positions">
          {preview.positions.slice(0, 12).map((p) => (
            <li key={p.id}>
              <b>{p.name}</b>
              <span className="text-muted sm"> — {[countText(p.modes, "new failure mode"), countText(p.decisions, "decision"), countText(p.tasks, "task")]
                .filter(Boolean).join(" · ") || "no new failure modes"}</span>
            </li>
          ))}
          {preview.positions.length > 12 && <li className="text-muted sm">+ {preview.positions.length - 12} more positions</li>}
        </ul>
      )}
      {!plan && !(preview.positions?.length > 1) && preview.functions.length > 0 && (
        <ul className="xl-tree">
          {preview.functions.slice(0, 4).map((f, i) => (
            <li key={i}>
              <b>{f.text}</b>{!f.new && <span className="text-muted sm"> (there already)</span>}
              <ul>
                {f.failures.slice(0, 3).map((x, j) => (
                  <li key={j}>
                    {x.text}
                    <span className="text-muted sm"> — {x.modes ? `${x.modes} new failure mode${x.modes === 1 ? "" : "s"}` : "no new failure modes"}</span>
                  </li>
                ))}
                {f.failures.length > 3 && <li className="text-muted sm">+ {f.failures.length - 3} more</li>}
              </ul>
            </li>
          ))}
          {preview.functions.length > 4 && <li className="text-muted sm">+ {preview.functions.length - 4} more functions</li>}
        </ul>
      )}
      {preview.tasks?.length > 0 && (
        <>
          <p className="m-0">{plan ? "Tasks (link each to its failure modes on the RCM tab):" : "Tasks with no failure mode (link each to one on the RCM tab):"}</p>
          <ul className="xl-tree" data-testid="rcm-import-tasks">
            {preview.tasks.slice(0, 6).map((t) => (
              <li key={t.row}>
                {t.reference ? <span className="text-muted sm">{t.reference} · </span> : null}{t.name}
                <span className="text-muted sm"> — {everyText({ interval: t.interval, unit: t.unit })}{t.new ? "" : " (there already)"}</span>
              </li>
            ))}
            {preview.tasks.length > 6 && <li className="text-muted sm">+ {preview.tasks.length - 6} more</li>}
          </ul>
        </>
      )}
      {!plan && <NotBrought left={preview.left} name={clip(name)} />}
      {preview.errors?.length > 0 && (
        <Callout tone="danger">
          <p>
            {preview.errors.length === 1 ? "One row needs fixing" : `${preview.counts.errors} rows need fixing`} before
            anything can be added:
          </p>
          <ul>{preview.errors.map((e, i) => <li key={i}>{e}</li>)}</ul>
        </Callout>
      )}
      {notes.map((w, i) => <p key={i} className="xl-note">{w}</p>)}
    </div>
  );
}
