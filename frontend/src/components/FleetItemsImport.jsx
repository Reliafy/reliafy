// A fleet forecast's items in bulk, in a pane inside the Items card (not a
// dialog): paste a block from Excel, upload a CSV or Excel file, or take the
// units still running in the model's own data. Columns are mapped by header
// with a preview ("30 items read; 2 rows skipped") before anything is added.
// The reading is fleetItemsImport.js; the page saves the items as usual.
import { useEffect, useMemo, useRef, useState } from "react";
import Select from "./Select.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import {
  SPREADSHEET_ACCEPT, excelToCsvFile, inspectExcel, isSpreadsheetFile, getFleetRunningUnits,
} from "../api.js";
import { nextSheet } from "../sheetChoice.js";
import { CONVERTIBLE_UNITS } from "../datasetGuess.js";
import {
  MAX_ITEMS, ROWS_NOTE, calendarUnit, capBlock, guessAgeUnit, leftOutText, mapColumn, mergeItems, readBlock, readItems, summary, targets, yearsNotAges,
} from "../fleetItemsImport.js";
import { formatCount, formatNumber } from "../format.js";
import Card, { CardHeader } from "./ui/Card.jsx";
import Callout from "./ui/Callout.jsx";
import Field from "./ui/Field.jsx";
import { TextArea } from "./ui/Controls.jsx";

const PREVIEW_ROWS = 5;

// The button that opens the pane on "the model's data", with its count when known.
export function runningUnitsLabel(units) {
  if (!units || !units.running) return null;
  const n = units.running;
  return units.kind === "systems"
    ? `Use the ${n} system${n === 1 ? "" : "s"} in this model's data`
    : `Use the ${n} still-running unit${n === 1 ? "" : "s"} from this model's data`;
}

// Whose units those are: the ones the model was fitted to, which may be another fleet's.
export function runningUnitsWhose(units) {
  const n = units.running;
  return units.kind === "systems"
    ? `The model was fitted to ${n} system${n === 1 ? "" : "s"}: take ${n === 1 ? "it" : "them"} only if ${n === 1 ? "it's" : "they're"} the fleet you're forecasting.`
    : `The data the model was fitted to has ${n} unit${n === 1 ? "" : "s"} still running: take ${n === 1 ? "it" : "them"} only if ${n === 1 ? "it's" : "they're"} the fleet you're forecasting, not another one's.`;
}

// modelId: asked again when the forecast changes to another model (the units are its data's).
export function useRunningUnits(fleetId, enabled, modelId = null) {
  const [units, setUnits] = useState(null);
  useEffect(() => {
    if (!enabled) return undefined;
    let live = true;
    getFleetRunningUnits(fleetId).then((u) => live && setUnits(u)).catch(() => live && setUnits(null));
    return () => { live = false; };
  }, [fleetId, enabled, modelId]);
  return units;
}

export default function FleetItemsImport({
  mode, onMode, existing, onApply, unit, fields = [], repairable = false, warranty = false, defaultRate,
  periodLabel, runningUnits, useNote = null,
}) {
  const [text, setText] = useState("");
  const [fileNote, setFileNote] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [mapping, setMapping] = useState(null);
  const [ageUnit, setAgeUnit] = useState(null);
  const [workbook, setWorkbook] = useState(null); // { file, sheets, sheet }
  const fileRef = useRef(null);
  const opts = { fields, repairable, warranty };
  const modelCal = calendarUnit(unit);

  // Only as many rows as a forecast holds are read: the rest are counted, not parsed.
  const capped = useMemo(() => (mode === "model" ? null : capBlock(text, MAX_ITEMS)), [text, mode]);
  const block = useMemo(() => (capped ? readBlock(capped.text, opts) : null),
    // opts is rebuilt each render from these
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [capped, fields, repairable, warranty]);
  const pastedRows = capped?.cut && block ? capped.rows - (block.header ? 1 : 0) : 0;
  const map = mapping && block && mapping.length === block.headers.length ? mapping : block?.mapping || [];
  const ageCol = map.indexOf("current_use");
  const guessedUnit = block && ageCol >= 0
    ? guessAgeUnit(block.headers[ageCol], block.rows.slice(0, 20).map((r) => r[ageCol])) : "";
  const fromUnit = ageUnit ?? (CONVERTIBLE_UNITS.includes(guessedUnit) ? guessedUnit : "");

  const result = useMemo(() => {
    if (mode === "model") {
      return runningUnits ? { items: runningUnits.items || [], skipped: (runningUnits.skipped || []).map((why) => ({ why })),
                               notes: [] } : null;
    }
    if (!block || !block.rows.length) return null;
    return readItems(block.rows, map, {
      modelUnit: unit, ageUnit: modelCal ? fromUnit : "", defaultRate, periodLabel, fields, firstRow: block.firstRow,
    });
  }, [mode, runningUnits, block, map, unit, modelCal, fromUnit, defaultRate, periodLabel, fields]);

  const reset = () => { setText(""); setMapping(null); setAgeUnit(null); setError(null); setFileNote(null); setWorkbook(null); };
  const close = () => { reset(); onMode(null); };

  const readSheet = async (file, sheet) => {
    setBusy(true);
    setError(null);
    try {
      const csv = await excelToCsvFile(file, sheet.name, sheet.guessed_header_row);
      setMapping(null);
      setText(await csv.text());
      setFileNote(`${file.name} › ${sheet.name}`);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const onFile = async (file) => {
    if (!file) return;
    reset();
    if (isSpreadsheetFile(file)) {
      setBusy(true);
      try {
        const info = await inspectExcel(file);
        const sheets = (info.sheets || []).filter((s) => s.rows > 0);
        const first = nextSheet(sheets);
        if (!first) throw new Error("That workbook has no rows to read.");
        setWorkbook({ file, sheets, sheet: first.name });
        await readSheet(file, first);
      } catch (err) {
        setError(err.message);
        setBusy(false);
      }
      return;
    }
    try {
      setText(await file.text());
      setFileNote(file.name);
    } catch {
      setError("Couldn't read that file. Save it as .csv or .xlsx and try again.");
    }
  };

  const apply = (replace) => {
    if (!result?.items?.length) return;
    onApply(mergeItems(existing, result.items, replace));
    close();
  };

  if (!mode) return null;
  const options = targets(opts);
  const leftOut = block ? leftOutText(block.headers, map, options) : null;
  const room = MAX_ITEMS - existing.length;
  const n = result?.items?.length || 0;
  const counted = (result?.items || []).some((it) => Number(it.count) > 1);
  const u = unit ? ` (${unit})` : "";

  return (
    <Card as="section" size="inner" pad="sm" className="fleet-import" aria-label="Add items in bulk" data-testid="fleet-import">
      <div className="fleet-import-head cluster justify-between">
        <SegmentedControl size="sm" label="Add items from" value={mode} onChange={(m) => { reset(); onMode(m); }}
                          options={[
                            { value: "paste", label: "Paste" },
                            { value: "file", label: "Upload file" },
                            ...(runningUnits?.running ? [{ value: "model", label: "Model's data" }] : []),
                          ]} />
        <button className="secondary sm" onClick={close}>Close</button>
      </div>

      {mode === "paste" && (
        <Field className="fleet-import-paste"
               label={`Paste rows from Excel or a CSV: a name and the current use${u} for each item, and its units when a row is a batch of identical units; a header row optional`}>
          <TextArea rows={6} value={text} spellCheck={false} autoFocus
                    placeholder={"Batch\tAge\tUnits\nMar\t9\t240\nApr\t8\t310"}
                    onChange={(e) => { setText(e.target.value); setMapping(null); }} />
        </Field>
      )}
      {mode === "file" && (
        <div className="stack">
          <div className="dropzone fleet-import-drop" role="button" tabIndex={0}
               onClick={() => fileRef.current?.click()}
               onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), fileRef.current?.click())}
               onDragOver={(e) => e.preventDefault()}
               onDrop={(e) => { e.preventDefault(); onFile(e.dataTransfer.files?.[0]); }}>
            <span className="dz-big">
              {busy ? "Reading…" : fileNote ? <>Read {fileNote}. Drop another or <strong>browse</strong></>
                : <>Drop a CSV or Excel file here or <strong>click to browse</strong></>}
            </span>
            <span className="dz-hint">.csv or .xlsx, one row per item</span>
            <input ref={fileRef} type="file" hidden accept={`.csv,.tsv,.txt,text/csv,${SPREADSHEET_ACCEPT}`}
                   aria-label="Items file" onChange={(e) => { onFile(e.target.files?.[0]); e.target.value = ""; }} />
          </div>
          {workbook && workbook.sheets.length > 1 && (
            <Field label="Sheet" className="fleet-import-pick">
              <Select value={workbook.sheet}
                      options={workbook.sheets.map((s) => ({ value: s.name, label: s.name, hint: `${s.rows} rows` }))}
                      onChange={(name) => {
                        setWorkbook((w) => ({ ...w, sheet: name }));
                        readSheet(workbook.file, workbook.sheets.find((s) => s.name === name));
                      }} />
            </Field>
          )}
        </div>
      )}
      {mode === "model" && runningUnits && (
        <p className="text-muted mt-0">
          {runningUnits.kind === "systems"
            ? "Each system in the model's data, at its age at the end of its record. An item named as a system uses that system's own history."
            : `The units the model's data records as still running (not failed), each at the age it had reached${runningUnits.name_column ? `, named from the “${runningUnits.name_column}” column` : ""}.`}
          {runningUnits.reason ? ` ${runningUnits.reason}` : ""}
          {runningUnits.grouped ? ` ${runningUnits.grouped}` : ""}
        </p>
      )}
      {/* The ages asked for are today's, whatever day the forecast starts; and the limit before a long list, not after. */}
      {mode !== "model" && !pastedRows && (
        <p className="text-muted mb-0" data-testid="fleet-import-use">{useNote ? `${useNote} ` : ""}{ROWS_NOTE}</p>
      )}
      {error && <Callout tone="danger">{error}</Callout>}
      {pastedRows > 0 && (
        <Callout tone="warning" data-testid="fleet-import-cap">
          {`${formatCount(pastedRows)} rows: a forecast holds ${formatCount(MAX_ITEMS)} items, so only the first ${formatCount(MAX_ITEMS)} are read. For a batch of identical units (same age and use), give one row with a Units column instead of a row per unit.`}
        </Callout>
      )}

      {block && block.rows.length > 0 && mode !== "model" && (
        <div className="fleet-import-map">
          <CardHeader level={3} spaced title="Columns" />
          <div className="alt-map">
            {block.headers.map((h, j) => (
              <div className="alt-map-row" key={`${h}-${j}`}>
                <span className="alt-map-k" title={h}>{h}</span>
                <Select value={map[j] || ""} ariaLabel={`Column ${h}`}
                        onChange={(v) => setMapping(mapColumn(map, j, v, options))}
                        options={[{ value: "", label: "Leave out" }, ...options.map((t) => ({ value: t.key, label: t.label }))]} />
              </div>
            ))}
          </div>
          {leftOut && <p className="text-muted mb-0" data-testid="fleet-import-left-out">{leftOut}</p>}
          {ageCol >= 0 && modelCal && (
            <Field label="Ages in the file are in" className="fleet-import-pick fleet-import-ageunit">
              <Select value={fromUnit || modelCal} onChange={setAgeUnit}
                      options={CONVERTIBLE_UNITS.map((x) => ({ value: x, label: x, hint: x === modelCal ? "the model's unit" : undefined }))} />
            </Field>
          )}
          {ageCol >= 0 && yearsNotAges(block.rows.map((r) => r[ageCol]), fromUnit || modelCal) && (
            <Callout tone="warning" data-testid="fleet-import-years">
              {`“${block.headers[ageCol]}” holds calendar years, read here as ages of ${formatNumber(Number(block.rows.find((r) => r[ageCol])[ageCol]))} ${(fromUnit || modelCal).toLowerCase()}. Choose In service since, or last replaced, for the year each item went in.`}
            </Callout>
          )}
          {ageCol >= 0 && !modelCal && unit && (
            <p className="text-muted">Ages are read in the model's unit ({unit}).</p>
          )}
        </div>
      )}

      {result && (n > 0 || result.skipped.length > 0) && (
        <div className="fleet-import-preview" data-testid="fleet-import-preview">
          <p className="fleet-import-sum" role="status"><b>{summary(result, existing.length)}</b>
            {result.skipped.length > 0 && ":"}</p>
          {result.skipped.length > 0 && (
            <ul className="fleet-import-skipped">
              {result.skipped.slice(0, 5).map((s, k) => (
                <li key={k}>{s.row ? `Row ${s.row}: ` : ""}{s.why}</li>
              ))}
              {result.skipped.length > 5 && <li>and {result.skipped.length - 5} more</li>}
            </ul>
          )}
          {result.notes.map((t) => <p key={t} className="text-muted">{t}</p>)}
          {n > 0 && (
            <ScrollCue className="table-scroll">
              <table className="table table-compact">
                <thead>
                  <tr>
                    <th>Item</th>
                    {counted && <th className="num">Units</th>}
                    <th className="num">Current use{u}</th>
                    {fields.map((f) => <th key={f.name}>{f.label || f.name}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {result.items.slice(0, PREVIEW_ROWS).map((it, k) => (
                    <tr key={k}>
                      <td>{it.name}</td>
                      {counted && <td className="num">{formatCount(it.count ?? 1)}</td>}
                      <td className="num">{formatNumber(it.current_use, { sig: 4 })}</td>
                      {fields.map((f) => <td key={f.name}>{it.covariates?.[f.name] ?? "—"}</td>)}
                    </tr>
                  ))}
                </tbody>
              </table>
            </ScrollCue>
          )}
          {n > PREVIEW_ROWS && <p className="text-muted">and {n - PREVIEW_ROWS} more.</p>}
          <div className="fleet-import-acts cluster">
            <button onClick={() => apply(existing.length === 0)} disabled={n === 0 || room <= 0}>
              Add {Math.min(n, Math.max(room, 0))} item{Math.min(n, room) === 1 ? "" : "s"}
            </button>
            {existing.length > 0 && (
              <button className="secondary" onClick={() => apply(true)} disabled={n === 0}>
                Replace the {existing.length} item{existing.length === 1 ? "" : "s"}
              </button>
            )}
            <span className="text-muted">Then Save &amp; forecast.</span>
          </div>
        </div>
      )}
    </Card>
  );
}
