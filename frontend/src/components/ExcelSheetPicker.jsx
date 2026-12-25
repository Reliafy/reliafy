import { useCallback, useEffect, useRef, useState } from "react";
import FormModal from "./ui/FormModal.jsx";
import Button from "./ui/Button.jsx";
import { useSendOnce } from "./ui/useSendOnce.js";
import Select from "./Select.jsx";
import { excelToCsvFile, inspectExcel, isSpreadsheetFile } from "../api.js";
import { nextSheet, rememberSheet, usedSheets } from "../sheetChoice.js";
import { formatCount } from "../format.js";
import Loading from "./ui/Loading.jsx";
import Callout from "./ui/Callout.jsx";

// Choose a sheet of an Excel workbook and the row holding its column headers.
// ``inspection`` is the /api/excel/inspect response; ``value`` = { sheet,
// headerRow } (headerRow is the sheet's row number, 0 = no header row).
// Click a preview row to make it the header. Shared by every spreadsheet
// import (life data, RCM worksheets, RBD templates).
export default function ExcelSheetPicker({ inspection, value, onChange, sheetLabel = "Sheet" }) {
  const sheets = inspection?.sheets || [];
  const current = sheets.find((s) => s.name === value?.sheet) || sheets[0];
  if (!current) return null;
  const header = value?.headerRow ?? current.guessed_header_row;
  const setSheet = (name) => {
    const s = sheets.find((x) => x.name === name);
    onChange({ sheet: name, headerRow: s?.guessed_header_row ?? 1 });
  };
  const setHeader = (row) => onChange({ sheet: current.name, headerRow: row });
  const width = Math.min(current.cols || 0, 12);

  const rowOptions = [
    ...current.row_numbers
      .map((n, i) => ({ n, cells: current.preview[i] || [] }))
      .filter(({ cells }) => cells.some((c) => c !== ""))
      .map(({ n, cells }) => ({
        value: String(n),
        label: `Row ${n} — ${cells.filter(Boolean).slice(0, 3).join(" · ").slice(0, 60)}`,
      })),
    { value: "0", label: "No header row (name columns col 1, col 2, …)" },
  ];
  const firstRow = rowOptions.length > 1 ? Number(rowOptions[0].value) : 0;

  return (
    <div className="xl-picker stack gap-3">
      <div className="xl-picker-bar">
        {sheets.length > 1 ? (
          <label className="xl-inline">
            <span>{sheetLabel}</span>
            <Select
              value={current.name}
              onChange={setSheet}
              options={sheets.map((s) => ({
                value: s.name,
                label: s.name,
                hint: s.rows ? `${formatCount(s.rows)} rows × ${s.cols} cols` : "empty",
              }))}
            />
          </label>
        ) : (
          <span className="xl-sheet-name text-muted">
            {sheetLabel}: <b>{current.name}</b>
          </span>
        )}
        <label className="xl-inline">
          <span>Header row</span>
          <Select value={String(header)} onChange={(v) => setHeader(Number(v))} options={rowOptions} />
        </label>
        <span className="text-muted sm">
          {formatCount(current.rows)} non-blank row{current.rows === 1 ? "" : "s"} · {current.cols} column{current.cols === 1 ? "" : "s"}
        </span>
      </div>

      {current.rows === 0 ? (
        <p className="text-muted">This sheet is empty — pick another.</p>
      ) : (
        <div className="xl-preview">
          <table className="table table-sticky">
            <thead>
              <tr>
                <th className="xl-rn" />
                {Array.from({ length: width }, (_, i) => (
                  <th key={i}>{colLetter(i)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {current.preview.map((cells, i) => {
                const n = current.row_numbers[i];
                const cls = n === header ? "xl-head" : header && n < header ? "xl-above" : "";
                return (
                  <tr
                    key={n}
                    className={cls}
                    onClick={() => setHeader(n)}
                    title={n === header ? "Header row" : "Click to use this row as the header"}
                  >
                    <td className="xl-rn">{n}</td>
                    {cells.slice(0, width).map((c, j) => (
                      <td key={j}>{c}</td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {/* A guess of no header row (the first rows are all numbers) is said, with Undo (#434). */}
      {!header && current.guessed_header_row === 0 && firstRow ? (
        <p className="ds-header-note" role="status">
          <span>Your first row looks like data, so we've treated it as data.</span>
          <button type="button" className="link" onClick={() => setHeader(firstRow)}>Undo</button>
        </p>
      ) : null}
      <p className="text-muted m-0">
        {header
          ? <>Row {header} holds the column names{header > 1 ? "; rows above it are skipped" : ""}. Click another row to change it.</>
          : <>No header row — every row is data. Click a row to use it as the header.</>}
        {current.cols > width && ` Showing the first ${width} of ${current.cols} columns.`}
      </p>
      {current.notes?.map((n, i) => (
        <p key={i} className="xl-note">{n}</p>
      ))}
    </div>
  );
}

function colLetter(i) {
  let s = "";
  for (let n = i + 1; n > 0; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(65 + ((n - 1) % 26)) + s;
  return s;
}

// Loads a workbook's sheets for the picker. Returns { inspection, error, loading }.
export function useExcelInspection(file) {
  const [state, setState] = useState({ inspection: null, error: null, loading: !!file });
  useEffect(() => {
    if (!file) return undefined;
    let live = true;
    setState({ inspection: null, error: null, loading: true });
    inspectExcel(file)
      .then((inspection) => live && setState({ inspection, error: null, loading: false }))
      .catch((e) => live && setState({ inspection: null, error: e.message, loading: false }));
    return () => { live = false; };
  }, [file]);
  return state;
}

// The picker with its buttons: resolves the chosen { sheet, headerRow }. In a
// modal, or ``inline`` as part of the page it was opened from (the fit flow's
// source step), so choosing a sheet isn't a separate box over the work.
function SheetModal({ file, confirmLabel, onDone, convert, inline = false }) {
  const { inspection, error, loading } = useExcelInspection(file);
  const [value, setValue] = useState(null);
  useEffect(() => {
    // A sheet not used yet from this workbook (its readings after its life data).
    const first = nextSheet(inspection?.sheets, usedSheets(file));
    if (first) setValue({ sheet: first.name, headerRow: first.guessed_header_row });
  }, [inspection, file]);

  // Converting the sheet can be refused: the dialog stays open, saying why.
  const confirm = async () => {
    rememberSheet(file, value?.sheet);
    if (!convert) return onDone(value);
    return onDone(await excelToCsvFile(file, value.sheet, value.headerRow));
  };
  const current = inspection?.sheets?.find((s) => s.name === value?.sheet);
  const ready = !!value && !!current?.rows;
  const why = ready ? null : error ? "This workbook couldn't be read." : !value ? "Reading the workbook…" : "This sheet is empty: pick another.";
  const body = (
    <>
      {loading && <Loading inline as="p" label="Reading the workbook…" />}
      {error && <Callout tone="danger" className="m-0">{error}</Callout>}
      {inspection && value && (
        <ExcelSheetPicker inspection={inspection} value={value} onChange={setValue} />
      )}
    </>
  );
  if (inline) return <InlineSheetPanel file={file} body={body} ready={ready} confirmLabel={confirmLabel} onConfirm={confirm} onCancel={() => onDone(null)} />;
  return (
    <FormModal title={`Import from ${file.name}`} className="modal-xl" submitLabel={confirmLabel} pendingLabel="Reading…"
               canSubmit={ready} missing={why} onClose={() => onDone(null)} onSubmit={confirm}>
      {body}
    </FormModal>
  );
}

// The picker drawn in the page it was opened from (the fit flow's source step), with the same
// send as the dialog: once, "Reading…" meanwhile, a refusal said under it.
function InlineSheetPanel({ file, body, ready, confirmLabel, onConfirm, onCancel }) {
  const { busy, error, submit } = useSendOnce(onConfirm, ready);
  return (
    <section className="xl-inline-panel" aria-label={`Import from ${file.name}`}>
      <h3 className="xl-inline-title">Which sheet of {file.name}?</h3>
      {body}
      {error && <Callout tone="danger">{error}</Callout>}
      <div className="row xl-inline-actions">
        <Button variant="secondary" onClick={onCancel} disabled={busy}>Cancel</Button>
        <Button onClick={submit} disabled={busy || !ready} aria-busy={busy || undefined}>{busy ? "Reading…" : confirmLabel}</Button>
      </div>
    </section>
  );
}

// For CSV upload paths: ``toCsv(file)`` passes a CSV straight through, and for
// an Excel workbook asks which sheet (and header row) to use, then converts it
// to a CSV File server-side — so everything downstream (column mapping,
// censoring, the fit) behaves exactly as for a CSV. Resolves null on cancel.
// ``chooseSheet(file)`` resolves just the { sheet, headerRow } choice.
// Render ``modal`` somewhere in the component; with ``inline`` it is a panel
// to place where the file was picked, not a modal.
export function useSpreadsheet({ inline = false } = {}) {
  const [pending, setPending] = useState(null); // { file, convert, resolve }
  const resolver = useRef(null);
  const ask = useCallback((file, convert) => new Promise((resolve) => {
    resolver.current = resolve;
    setPending({ file, convert });
  }), []);
  const toCsv = useCallback((file) => (file && isSpreadsheetFile(file) ? ask(file, true) : Promise.resolve(file)), [ask]);
  const chooseSheet = useCallback((file) => ask(file, false), [ask]);
  const modal = pending ? (
    <SheetModal
      file={pending.file}
      convert={pending.convert}
      inline={inline}
      confirmLabel={pending.convert ? "Use this sheet" : "Continue"}
      onDone={(result) => {
        setPending(null);
        resolver.current?.(result);
        resolver.current = null;
      }}
    />
  ) : null;
  return { toCsv, chooseSheet, modal };
}
