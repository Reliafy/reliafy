import { useEffect, useMemo, useRef, useState } from "react";
import Fold from "./ui/Fold.jsx";
import { LibraryChoice, libraryChoiceReady, resolveLibraryChoice } from "./LibraryParts.jsx";
import Modal from "./Modal.jsx";
import FormModal from "./ui/FormModal.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import DatesToDays from "./DatesToDays.jsx";
import WholeAges from "./WholeAges.jsx";
import { dateColumns } from "../datesToDays.js";
import { holdsDates } from "../datasetGuess.js";
import { guardedClose, useTypedLeaveGuard } from "../useLeaveGuard.js";
import Button from "./ui/Button.jsx";
import { CapDialog, ErrorNotice, LastPlaceNote, UploadCapNotice, usePlaces } from "./StorageCap.jsx";
import PreviewTable from "./PreviewTable.jsx";
import { useSpreadsheet } from "./ExcelSheetPicker.jsx";
import {
  SPREADSHEET_ACCEPT, createNotationDataset, createWarrantyDataset, excelToCsvFile, isSpreadsheetFile, pasteDataset, uploadDataset,
  uploadSplitDatasets,
} from "../api.js";
import NotationEntry, { useNotationReading } from "./NotationEntry.jsx";
import WarrantyTableEntry, { useWarrantyReading } from "./WarrantyTableEntry.jsx";
import Callout from "./ui/Callout.jsx";
import { looksLikeWarrantyTable } from "../warrantyTable.js";
import { wholeAges } from "../wholeAges.js";
import { noTimeIssue, unitSettled } from "../lifeData.js";
import { useDatasetSplit } from "./DatasetSplit.jsx";
import { emptyRows, sourceStem, withoutBlankRows, withoutRowsBelowZero, withoutValueRows } from "../datasetSplit.js";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import DatasetPartInput, { EMPTY_PART, PART_WORDS, partHasData, submitPart } from "./DatasetPartInput.jsx";
import { columnTypeLabel, fileStem, firstRowIsData, parsePreview } from "../datasetGuess.js";
import ReadingEditor, { readingWaiting } from "./ReadingEditor.jsx";
import ReadingSummary from "./ReadingSummary.jsx";
import { useUploadReading } from "../useUploadReading.js";
import { ITEM_NAMES, emptyReading, readingPayload, valueKind, withItem, withoutColumn } from "../datasetReading.js";
import "./Datasets.css";
import { Checkbox, TextArea, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import { formatCount } from "../format.js";
import SuspectReadingsNotice from "./SuspectReadingsNotice.jsx";
import { inchesToMm, lifeRepeatsChecked, suspectReadings, withoutRows } from "../readingChecks.js";
import Loading from "./ui/Loading.jsx";

// ---- structured form fields (SurPyval survival inputs, no covariates) --------
// One comma-separated value list per field. Canonical column order for the CSV.
const FIELD_ORDER = ["x", "xl", "xr", "c", "n", "tl", "tr"];
// Plain labels; the CSV keeps SurPyval's column names (x, c, n, …).
const FIELDS = {
  x: { label: "Times", title: "One time per unit: when it failed, or how long it has run" },
  c: { label: "Censor flag 0/1", title: "Per time: 0 failed · 1 still running · -1 failed before · 2 interval" },
  n: { label: "Count", title: "How many units share each value (blank: one each)" },
  xl: { label: "Interval from", title: "Interval lower bounds (with Interval to)" },
  xr: { label: "Interval to", title: "Interval upper bounds (with Interval from)" },
  tl: { label: "Observed from", title: "Left truncation: a single value applies to every row" },
  tr: { label: "Observed until", title: "Right truncation: a single value applies to every row" },
};
// What the rows left out had, one and several, by the issue they were left out for.
const LEFT_OUT = {
  blank: ["no value", "no value"],
  "bad-number": ["a cell that isn't a number", "cells that aren't numbers"],
  "below-zero": ["a value below 0", "values below 0"],
  "no-time": ["no time", "no time"],
};
const splitList = (s) => String(s || "").split(",").map((v) => v.trim());
const listLen = (s) => {
  const parts = splitList(s);
  while (parts.length && parts[parts.length - 1] === "") parts.pop();
  return parts.length;
};

// One labelled comma-separated value list for a survival field. When
// ``broadcast`` is set, a single value is treated as applying to every row.
// ``bad`` (its count doesn't match the times') shows the count in red.
// The preview as the server read the file: the same columns, cells and types
// the dataset will be saved with, each column's type (text, integer, number,
// date) under its name so a text column stands out before the reading below
// says why. null until that read is in (the caller shows its own parse then).
function serverPreview(up) {
  const cols = up?.cols;
  if (!cols?.columns?.length || !cols.preview?.length) return null;
  // A column of numbers held back by a few cells that aren't numbers says so, not "text".
  const typeOf = (c) => {
    const bad = up.facts?.[c]?.badNumbers;
    return bad ? `number · ${bad.n} to fix` : columnTypeLabel(up.facts?.[c]);
  };
  const types = Object.fromEntries(cols.columns.map((c) => [c, typeOf(c)]));
  // Number columns written with thousands separators or decimal commas: read as numbers, and said.
  const notes = cols.number_notes || [];
  return (
    <>
      <PreviewTable columns={cols.columns} rows={cols.preview.slice(0, 5)} types={types} />
      {notes.length > 0 && (
        <ul className="text-muted ds-number-notes" aria-label="How the numbers were read">
          {notes.map((n) => <li key={n}>{n}</li>)}
        </ul>
      )}
    </>
  );
}

function ListField({ f, v, onChange, disabled, placeholder, broadcast, bad }) {
  const n = disabled ? 0 : listLen(v || "");
  const count = n === 0 ? "" : broadcast && n === 1 ? "all rows" : `${n} value${n === 1 ? "" : "s"}`;
  const id = `ds-field-${f}`;
  // The count sits at the label's end (aria-hidden there) and is read with the box.
  return (
    <Field id={id} className="ds-fieldwrap" label={FIELDS[f].label} title={FIELDS[f].title}
           count={count ? <span id={`${id}-count`} className={"ds-listcount text-muted xs" + (bad ? " bad" : "")}>{count}</span> : null}>
      <TextInput className="ds-listinput" value={v || ""} disabled={disabled}
                 placeholder={placeholder} spellCheck={false} aria-invalid={bad || undefined}
                 aria-describedby={count ? `${id}-count` : undefined}
                 onChange={(e) => onChange(f, e.target.value)} />
    </Field>
  );
}

// ``withMeasurements``: also offer the dataset's measurements (readings on
// the same units), added to the dataset right after it is created. ``open``
// starts with that section open (the condition and life page). ``onSplit``:
// offer "Group by" for an uploaded file (the Data section), and
// call it once the datasets are saved (the modal then lists them).
// ``initialFile``: a file (or pasted values made a file) to start from, as a
// fit flow's upload or paste does: saved as a dataset here, then the flow goes
// on from it (``onCreated``). ``initialName``: its default name.
//
// After the file (and sheet, header row) the modal asks how the columns are
// read for modelling (ReadingEditor: x with its range, c, n, tl, tr, i, m,
// the failure mode, and Z), and keeps that reading with the dataset (or every
// dataset of a split), so building a model from it asks nothing about columns.
// ``readings``: the file is a table of readings (Measurements), read as which item, when and the
// value, with no failure status needed (Degradation's "Save the readings as a dataset").
// ``repairable``: it is saved for a repairable fit, which needs to know which system each row
// belongs to: asked here, not after the save.
export default function NewDatasetModal({
  onClose, onCreated, onSplit = null, withMeasurements = true, measurementsOpen = false,
  initialFile = null, initialName = "", title = "New dataset", libraryChoice = false, libraryId: presetLibrary = null,
  readings = false, repairable = false,
}) {
  // A file chosen and read, or rows typed, is work: Escape, Cancel, × and a link away ask first.
  const confirm = useConfirm();
  const askLeave = () => confirm({
    title: "Discard this dataset?", body: "What you've entered here isn't saved yet.",
    confirmLabel: "Discard", cancelLabel: "Keep editing",
  });
  const typedIn = useTypedLeaveGuard(".ds-new", askLeave);
  const close = guardedClose(typedIn, askLeave, onClose);
  const { hit: full, last } = usePlaces("datasets"); // the Free plan's places
  // Opens on the dropzone; "paste or type" switches to entering data.
  const [step, setStep] = useState("upload"); // upload | enter
  // paste | notation (typed text) | warranty (a warranty table, a Nevada chart) | form (by column)
  const [enterMode, setEnterMode] = useState("paste");
  const [name, setName] = useState(initialName);
  // No header row: the user's choice, or null to guess from the data (#434:
  // a first row of only numbers is data).
  const [headerChoice, setHeaderChoice] = useState(null);
  // Leaving out the blank rows can fail (the file can't be changed here); a refused save shows in
  // the dialog's own error place (FormModal).
  const [error, setError] = useState(null);
  const [dragging, setDragging] = useState(false);
  const fileRef = useRef(null);
  const { chooseSheet, modal: sheetModal } = useSpreadsheet();
  // The measurements, when given: added once the dataset exists. If that
  // second step fails the dataset still exists, so the error says so and the
  // button opens it.
  const [measurements, setMeasurements] = useState(EMPTY_PART);
  // Each fold opens itself once something is in it, until it's opened or closed by hand (null).
  const [measOpen, setMeasOpen] = useState(measurementsOpen || null);
  const [moreOpen, setMoreOpen] = useState(null);
  const [created, setCreated] = useState(null);
  // "Also add to library" (``libraryChoice``: the Data section and a library's Upload data…): every
  // dataset made goes into it as a snapshot, in the same save. A new library is made just before.
  const [library, setLibrary] = useState({ libraryId: presetLibrary || "", newName: "" });
  const libraryTarget = async () => {
    if (!libraryChoice) return null;
    const id = await resolveLibraryChoice(library);
    if (id && library.libraryId === "new") setLibrary({ libraryId: id, newName: "" });
    return id;
  };
  const libraryBox = (busy) => libraryChoice && (
    <LibraryChoice value={library} onChange={setLibrary} disabled={busy} />
  );
  const addMeasurements = async (ds, typedName) => {
    if (!withMeasurements || !partHasData(measurements)) return onCreated(ds, typedName);
    try {
      onCreated(await submitPart(ds.id, "measurements", measurements), typedName);
    } catch (e) {
      setCreated({ ds, typedName });
      throw new Error(`The dataset was created, but its measurements weren't added: ${e.message}`);
    }
  };

  // upload: the picked file, previewed before it's created. A CSV keeps its
  // text for the preview; an Excel workbook its chosen sheet (the sheet picker
  // already showed its rows).
  const [picked, setPicked] = useState(null); // { file, text?, excel? }
  // An Excel sheet as CSV, for the split's preview and save, the row checks and the days worked out
  // from dates: { file, text } (the plain upload sends the workbook).
  const [sheetCsv, setSheetCsv] = useState(null);
  useEffect(() => {
    setSheetCsv(null);
    if (!picked?.excel) return undefined;
    let live = true;
    excelToCsvFile(picked.file, picked.excel.sheet, picked.excel.headerRow)
      .then(async (file) => { const text = await file.text(); if (live) setSheetCsv({ file, text }); })
      .catch(() => {});
    return () => { live = false; };
  }, [picked]);
  // paste
  const [text, setText] = useState("");
  // typed in: SurPyval's notation, read live; the unit is needed, as for an upload
  const [typed, setTyped] = useState("");
  const [typedUnit, setTypedUnit] = useState("");
  const typedView = useNotationReading(step === "enter" && enterMode === "notation" ? typed : "");
  // a warranty table: pasted (or read from a file), its layout and the unit of one period
  const [warranty, setWarranty] = useState("");
  const [warrantyLayout, setWarrantyLayout] = useState("warranty");
  const [warrantyUnit, setWarrantyUnit] = useState("Months");
  const warrantyView = useWarrantyReading(step === "enter" && enterMode === "warranty" ? warranty : "",
                                          warrantyLayout, warrantyUnit);

  // The data on show (the picked CSV, or the paste) and whether its first row
  // looks like data; the guess holds until the user says otherwise.
  const shownText = step === "enter" ? (enterMode === "paste" ? text : null) : picked?.text ?? null;
  const guessedNoHeader = useMemo(() => shownText != null && firstRowIsData(shownText), [shownText]);
  const noHeader = headerChoice ?? guessedNoHeader;
  const filePreview = useMemo(
    () => (picked?.text != null ? parsePreview(picked.text, { noHeader }) : null),
    [picked, noHeader]
  );
  const preview = useMemo(() => parsePreview(text, { noHeader }), [text, noHeader]);
  // A picked CSV that looks like a warranty table (WQA-J03): offer its reader rather than leave the
  // return columns to be read as covariates.
  const warrantyLike = useMemo(() => {
    if (readings || picked?.text == null) return false;
    const all = parsePreview(picked.text, { rows: 500 });
    return Boolean(all) && looksLikeWarrantyTable(all.columns, all.preview);
  }, [picked, readings]);

  // "Group by": an uploaded file only (DatasetSplit.jsx).
  const split = useDatasetSplit({
    enabled: !!onSplit && step === "upload" && !!picked,
    text: picked?.excel ? sheetCsv?.text ?? null : picked?.text ?? null,
    noHeader: picked?.excel ? false : noHeader,
    // The typed dataset name is each part's prefix, the file's stem when none is typed.
    source: name.trim() || sourceStem(picked?.file?.name),
  });
  // How the columns are read (useUploadReading): the file's or the paste's
  // columns as they will be stored, guessed first, checked by the user.
  // ``keep``: the reading to keep when the same columns are read again after rows were left out.
  const [keep, setKeep] = useState(null);
  const readingSource = useMemo(() => {
    if (step === "upload" && picked) return { file: picked.file, noHeader: picked.excel ? null : noHeader, excel: picked.excel || null, keep };
    if (step === "enter" && enterMode === "paste" && text.trim()) return { text, noHeader, keep };
    return null;
  }, [step, picked, noHeader, enterMode, text, keep]);
  const up = useUploadReading(readingSource, { events: repairable });
  // The split column has no role: it's left out of every dataset.
  const splitCol = split.active ? split.column : "";
  const lastSplit = useRef("");
  useEffect(() => {
    if (lastSplit.current === splitCol) return;
    const back = lastSplit.current;
    lastSplit.current = splitCol;
    up.setReading((cur) => (cur ? withoutColumn(cur, splitCol, up.facts, up.nRows, back) : cur));
  }, [splitCol]); // eslint-disable-line react-hooks/exhaustive-deps
  const readingCols = (up.cols?.columns || []).filter((c) => c !== splitCol);
  const reading = up.reading;
  // Rows with no value in x, left out on the user's word: the file (an Excel
  // sheet as its CSV) or the paste is read again without them, the reading
  // kept, and the dialog says how many went.
  // Also rows whose cell in a number column isn't a number (``issue.kind`` "bad-number"), named by the server.
  const [leftOut, setLeftOut] = useState([]); // [{ n, col, kind }], one a reason
  // The file or paste as CSV text, to work on: an Excel sheet as the CSV it's stored as.
  const putText = (next, pasted) => {
    setHeaderChoice(false);
    if (pasted) setText(next);
    else setPicked({ file: new File([next], `${fileStem(picked.file.name)}.csv`, { type: "text/csv" }), text: next });
  };
  const leaveOutBlank = async (col, issue = null) => {
    const kind = issue?.kind === "bad-number" || issue?.kind === "below-zero" || issue?.kind === "no-time" ? issue.kind : "blank";
    setError(null);
    try {
      const pasted = step === "enter";
      const source = pasted ? text
        : picked.excel ? (sheetCsv?.text ?? await (await excelToCsvFile(picked.file, picked.excel.sheet, picked.excel.headerRow)).text())
          : picked.text;
      const what = LEFT_OUT[kind][0];
      if (source == null) throw new Error(`This file can't be changed here. Delete the rows with ${what} in the file, then choose it again.`);
      const header = pasted || !picked.excel ? noHeader : false;
      const out = kind === "bad-number" ? withoutValueRows(source, col, issue.values, header)
        : kind === "below-zero" ? withoutRowsBelowZero(source, col, header)
          : kind === "no-time" ? withoutRows(source, issue.rows, header) : withoutBlankRows(source, col, header);
      if (!out.left) throw new Error(`No rows with ${what} in “${col}” could be found to leave out. Delete them in the file, then choose it again.`);
      setKeep(reading);
      putText(out.text, pasted);
      setLeftOut((cur) => {
        const same = (l) => l.col === col && l.kind === kind;
        return [...cur.filter((l) => !same(l)), { col, kind, n: out.left + (cur.find(same)?.n || 0) }];
      });
    } catch (e) { setError(e); }
  };
  // Readings that look wrong (CMA-J06): exact repeated rows and readings far out of scale for their item,
  // on a file or paste whose reading has m (degradation or measurement data). Said, with a fix offered;
  // never changed without the user's word.
  // An Excel sheet is checked as the CSV it's stored as (the same text Leave out works on).
  const checkText = step === "enter" ? (enterMode === "paste" ? text : null)
    : picked ? (picked.excel ? sheetCsv?.text ?? null : picked.text) : null;
  const checkNoHeader = step !== "enter" && picked?.excel ? false : noHeader;
  // Life data too (NEW-J14: two seals entered twice were counted, the mean 6% high), for exact repeats
  // only (lifeRepeatsChecked): where rows carry an item's id, a repeated row is the same record twice.
  const suspects = useMemo(
    () => (checkText && (reading?.m || lifeRepeatsChecked(reading))
      ? suspectReadings(checkText, { noHeader: checkNoHeader, i: reading.i || "", m: reading.m || "" }) : null),
    [checkText, checkNoHeader, reading?.i, reading?.m, reading?.x, reading?.xl],
  );
  // Rows with a blank time and a blank range (a running unit with no age, never mentioned).
  const noTime = useMemo(() => {
    const cols = reading?.x && reading.xl && reading.xr ? [reading.x, reading.xl, reading.xr] : null;
    const rows = cols && checkText ? emptyRows(checkText, cols, checkNoHeader) : [];
    return rows.length ? [noTimeIssue(cols, rows)] : [];
  }, [checkText, checkNoHeader, reading?.x, reading?.xl, reading?.xr]);
  const [fixed, setFixed] = useState(null);
  const applyFix = (kind) => {
    const pasted = step === "enter";
    const source = checkText;
    const out = kind === "inches"
      ? inchesToMm(source, suspects.scale.map((x) => x.row), reading.m, checkNoHeader)
      : withoutRows(source, kind === "duplicates" ? suspects.duplicates : suspects.scale.map((x) => x.row), checkNoHeader);
    setKeep(reading);
    putText(out.text, pasted);
    const n = out.left ?? out.changed;
    setFixed(kind === "inches" ? `Converted ${n === 1 ? "1 reading" : `${formatCount(n)} readings`} from inches (× 25.4).`
      : `Left out ${n === 1 ? "1 row" : `${formatCount(n)} rows`}. The dataset is saved without ${n === 1 ? "it" : "them"}.`);
  };
  // Dates or calendar years and no lengths of time: the ages are worked out here and added as a column.
  const wantsDays = reading && !reading.xl && (!reading.x || holdsDates(up.facts[reading.x]));
  const ofReadings = readings || !!reading?.m;
  const dateCols = useMemo(() => (wantsDays && checkText ? dateColumns(checkText, checkNoHeader) : []), [wantsDays, checkText, checkNoHeader]);
  const itemCols = useMemo(() => (reading?.i ? [reading.i] : (up.cols?.columns || []).filter((c) => ITEM_NAMES.test(c.replace(/[_\-.]+/g, " ")) && !dateCols.some((d) => d.name === c))),
    [reading?.i, up.cols, dateCols]);
  // Until the days are added there's no time to read, so the columns wait behind a link; after, they're one line
  // with Change. ``daysReady``: DatesToDays can add them now, so Create does it on the way (addDaysFirst).
  const [colsOpen, setColsOpen] = useState(false);
  const [daysAdded, setDaysAdded] = useState(false);
  const daysFirst = dateCols.length > 0 && !reading?.x;
  const daysAdd = useRef(null);
  const [daysReady, setDaysReady] = useState(false);
  const onDaysReady = (add) => { daysAdd.current = add; setDaysReady(!!add); };
  const inYears = dateCols.some((d) => d.years) && (dateCols.every((d) => d.years) || !!up.facts[reading?.x]?.years);
  const onDays = (out, { item, kind, years }) => {
    if (ofReadings) setKeep({ ...reading, x: out.column, unit: years ? "Years" : "Days" });
    else setKeep({
      ...reading, x: out.column, unit: years ? "Years" : "Days", i: item || reading.i,
      // One line of failures with no column naming what failed is one stream of events.
      one_stream: kind === "start" && !item && !reading.i,
      ...(out.recordEnd != null ? { record_end: out.recordEnd } : {}),
      ...(out.status ? { c: out.status, c_map: { failed: 0, running: 1 }, c_invert: false, all_failed: false }
        : { all_failed: !reading.c }),
      ...(out.observed ? { tl: out.observed } : {}),
    });
    putText(out.text, step === "enter");
    setDaysAdded(true);
    setFixed(`Added “${out.column}” to ${formatCount(out.n)} rows${out.running ? `, ${formatCount(out.running)} of them still running` : ""}`
      + `${out.observed ? `, and “${out.observed}”: ${formatCount(out.late)} in service before the record started` : ""}`
      + `${out.half ? `. ${out.half === 1 ? "1 that came and went in one year counts" : `${formatCount(out.half)} that came and went in one year count`} half a year` : ""}`
      + `${out.left ? `. ${out.left === 1 ? "1 row with nothing" : `${formatCount(out.left)} rows with nothing`} to count from ${out.left === 1 ? "is" : "are"} left out` : ""}.`);
  };
  // Failures heaped on a few whole months: exact ages, or "during that month"? Asked, not assumed.
  const heaped = useMemo(() => (!readings && checkText && reading ? wholeAges(checkText, reading, checkNoHeader) : null),
    [readings, checkText, reading, checkNoHeader]);
  const onRanges = (out) => {
    setKeep({ ...reading, x: "", xl: out.xl, xr: out.xr });
    putText(out.text, step === "enter");
    setFixed(`${formatCount(out.n)} failures are read as ranges, from “${out.xl}” to “${out.xr}”.`);
  };
  const suspectBox = (busy) => <SuspectReadingsNotice suspects={suspects} m={reading?.m} busy={busy} onFix={applyFix} />;
  // With readings of the same units beside it, each row has to say which unit it is: the id is read as the item.
  const withReadings = withMeasurements && partHasData(measurements);
  useEffect(() => {
    if (!withReadings || !up.reading) return;
    const next = withItem(up.reading, up.facts, up.nRows);
    if (next !== up.reading) up.setReading(next);
  }, [withReadings, up.reading]); // eslint-disable-line react-hooks/exhaustive-deps
  const forFit = repairable ? { need: ["i"], events: true } : withReadings ? { need: ["i"] } : {};
  const readingWait = reading ? readingWaiting(reading, up.facts, up.nRows, { readings, dates: inYears ? "years" : dateCols.length > 0, ...forFit })
    : up.error ? "The columns couldn't be read." : readingSource ? "Reading the columns…" : null;
  const colsTidy = !colsOpen && (daysFirst || (daysAdded && !readingWait));
  const readingBox = (busy) => (readingSource || up.reading) && (
    <section className="ds-reading" aria-label="How the columns are read">
      {/* Under the table, not after the columns, where it was below the fold and the form's button. */}
      {suspectBox(busy)}
      <div className="ds-section-h">How the columns are read for modelling</div>
      <p className="text-muted m-0">
        Checked once, here: every model built from this dataset reads it this way. You can change it later.
      </p>
      {up.loading && !reading && <Loading inline as="p" label="Reading the columns…" />}
      <ErrorNotice error={up.error} />
      {reading && (
        <>
        {dateCols.length > 0 && (
          <DatesToDays key={dateCols.map((d) => d.name).join("|")} text={checkText} noHeader={checkNoHeader} dates={dateCols}
                       picked={reading.x} items={itemCols} readings={ofReadings} events={repairable} disabled={busy} onAdd={onDays} onReady={onDaysReady} />
        )}
        {heaped && (
          <WholeAges text={checkText} noHeader={checkNoHeader} reading={reading} found={heaped} disabled={busy} onRead={onRanges} />
        )}
        {fixed && <p className="text-muted m-0" role="status">✓ {fixed}</p>}
        {leftOut.map((l) => (
          <p key={`${l.kind} ${l.col}`} className="text-muted m-0" role="status">
            ✓ Left out {l.n === 1 ? "1 row" : `${formatCount(l.n)} rows`} with {LEFT_OUT[l.kind][l.n === 1 ? 0 : 1]} in “{l.col}”{l.kind === "no-time" ? " or its range" : ""}. The dataset is saved without {l.n === 1 ? "it" : "them"}.
          </p>
        ))}
        {colsTidy && daysFirst && (
          <p className="m-0"><Button variant="link" onClick={() => setColsOpen(true)} disabled={busy}>Or pick the columns yourself</Button></p>
        )}
        {colsTidy && !daysFirst && (
          <ReadingSummary reading={reading} onChange={() => setColsOpen(true)}
                          kind={valueKind(reading, up.facts, up.nRows, { readings, events: repairable })} />
        )}
        {!colsTidy && (
          <ReadingEditor key={fixed || ""} columns={readingCols} facts={up.facts} nRows={up.nRows} reading={reading}
                         onChange={up.setReading} disabled={busy} readings={readings}
                         onLeaveOut={readings ? null : leaveOutBlank} onDates={inYears ? "years" : dateCols.length > 0}
                         extra={readings ? [] : noTime} {...forFit} />
        )}
        </>
      )}
    </section>
  );
  const payload = reading ? readingPayload(reading) : null;

  const onSaveSplit = () => split.save(async (column) => {
    const libId = await libraryTarget();
    const out = picked.excel
      ? await uploadSplitDatasets(sheetCsv.file, name.trim() || sourceStem(picked.file.name), column, false, payload, libId)
      : await uploadSplitDatasets(picked.file, name.trim() || sourceStem(picked.file.name), column, noHeader, payload, libId);
    onSplit?.(out);
    return out;
  });

  // form — one comma-separated value list per field
  const [vals, setVals] = useState({});
  const setVal = (f, v) => setVals((cur) => ({ ...cur, [f]: v }));

  const go = (next) => { setError(null); setStep(next); };

  // --- upload ---
  const onFile = async (file) => {
    if (!file) return;
    setError(null);
    setKeep(null);
    setLeftOut([]);
    setFixed(null);
    setDaysAdded(false);
    setColsOpen(false);
    let next = { file };
    if (isSpreadsheetFile(file)) {
      // An Excel workbook: pick the sheet and header row; the server converts
      // that sheet to CSV and stores it exactly as the CSV would be.
      const excel = await chooseSheet(file);
      if (!excel) return;
      next = { file, excel };
    } else {
      try {
        next = { file, text: await file.text() };
      } catch {
        next = { file };
      }
    }
    setPicked(next);
    // The file's name is the default; one typed already stands.
    if (!name.trim() && !initialName) setName(fileStem(file.name));
  };
  // A fit flow's file or pasted values: straight to the reading.
  const started = useRef(false);
  useEffect(() => {
    if (!initialFile || started.current) return;
    started.current = true;
    onFile(initialFile);
  }, [initialFile]); // eslint-disable-line react-hooks/exhaustive-deps
  const onUpload = async () => {
    const { file, excel } = picked;
    const libId = await libraryTarget();
    await addMeasurements(await uploadDataset(file, name.trim() || undefined, excel ? false : noHeader, excel || null,
                                              payload, libId), name.trim());
  };

  // --- paste ---
  const pasteValid = name.trim() && preview && preview.nCols > 1;
  const onPaste = async () => {
    const libId = await libraryTarget();
    await addMeasurements(await pasteDataset(name.trim(), text, noHeader, payload, libId), name.trim());
  };

  // --- typed in ---
  const typedValid = name.trim() && unitSettled(typedUnit) && typedView.state === "ok";
  const onTyped = async () => {
    const libId = await libraryTarget();
    await addMeasurements(await createNotationDataset(name.trim(), typed, typedUnit, libId), name.trim());
  };

  // --- a warranty table ---
  const warrantyValid = name.trim() && unitSettled(warrantyUnit) && warrantyView.state === "ok";
  const onWarranty = async () => {
    const libId = await libraryTarget();
    await addMeasurements(await createWarrantyDataset(name.trim(), warranty, warrantyUnit, warrantyLayout, libId),
                          name.trim());
  };

  // --- form ---
  const usingX = listLen(vals.x) > 0;
  const usingInterval = listLen(vals.xl) > 0 || listLen(vals.xr) > 0;
  const fieldDisabled = (f) =>
    (f === "x" && usingInterval) || ((f === "xl" || f === "xr") && usingX);

  // Fields with content, in canonical order. Truncation (tl/tr) may be a single
  // value that broadcasts to every row (a uniform truncation window).
  const active = FIELD_ORDER.filter((f) => !fieldDisabled(f) && listLen(vals[f]) > 0);
  const broadcastable = (f) => f === "tl" || f === "tr";
  const isBroadcast = (f) => broadcastable(f) && listLen(vals[f]) === 1;
  // c (censor flag) and n (count) are optional: for plain x data, a blank field
  // is written as 0 (all exact) / 1 (one each) so the dataset is explicit.
  const DEFAULTS = { c: "0", n: "1" };
  const isDefaulted = (f) => usingX && f in DEFAULTS && listLen(vals[f]) === 0;
  // Row count comes from the per-observation value fields, not truncation.
  const rowCount = usingX
    ? listLen(vals.x)
    : Math.max(listLen(vals.xl), listLen(vals.xr));
  const hasValue = usingX || (listLen(vals.xl) > 0 && listLen(vals.xr) > 0);
  const mismatched = (f) => active.includes(f) && !isBroadcast(f) && listLen(vals[f]) !== rowCount;
  const lengthsMatch = !active.some(mismatched);
  const formValid = name.trim() && hasValue && rowCount > 0 && lengthsMatch;
  // "More fields" opens by itself when one of them holds something.
  const moreSet = ["n", "xl", "xr", "tl", "tr"].filter((f) => listLen(vals[f]) > 0);
  const moreUsed = moreSet.length > 0;
  // Folded with fields filled in, the fold says which ("Count, Observed from").
  const moreSummary = moreSet.map((f) => FIELDS[f].label).join(", ");

  const onForm = async () => {
    // Output columns: the filled-in fields plus defaulted c/n for x data.
    const outFields = FIELD_ORDER.filter(
      (f) => !fieldDisabled(f) && (listLen(vals[f]) > 0 || isDefaulted(f))
    );
    const header = outFields.join(",");
    const lists = Object.fromEntries(outFields.map((f) => {
      if (isDefaulted(f)) return [f, Array(rowCount).fill(DEFAULTS[f])];
      const parts = splitList(vals[f]);
      while (parts.length && parts[parts.length - 1] === "") parts.pop();
      return [f, isBroadcast(f) ? Array(rowCount).fill(parts[0]) : parts];
    }));
    const rows = Array.from({ length: rowCount }, (_, i) =>
      outFields.map((f) => (lists[f][i] ?? "").trim()).join(",")
    );
    const csv = [header, ...rows].join("\n");
    const file = new File([csv], `${name.trim() || "dataset"}.csv`, { type: "text/csv" });
    // The fields name their roles, so the reading is theirs: x (or its range), c, n, tl, tr.
    const typed = { ...emptyReading(), ...Object.fromEntries(outFields.map((f) => [f, f])) };
    const libId = await libraryTarget();
    await addMeasurements(await uploadDataset(file, name.trim() || undefined, null, null, readingPayload(typed), libId),
                          name.trim());
  };

  // ---- the one submit: what it does, and why it's greyed (said beside it) ----
  const enter = step === "enter";
  // The reading must be settled (x and c at least) before a file or paste is saved.
  // (Typed text and the form name their own columns.)
  const needsReading = !(enter && (enterMode === "form" || enterMode === "notation" || enterMode === "warranty"));
  const enterValid = { paste: pasteValid, notation: typedValid, warranty: warrantyValid, form: formValid }[enterMode];
  const libraryReady = !libraryChoice || libraryChoiceReady(library);
  const valid = (enter ? enterValid : !!picked) && (!needsReading || !readingWait) && libraryReady;
  const run = enter ? { paste: onPaste, notation: onTyped, warranty: onWarranty, form: onForm }[enterMode] : onUpload;
  const libraryWait = libraryReady ? null : "Name the new library.";
  // Why Create is greyed: the reading, then what the chosen way of entering still needs.
  const createWait = !enter ? (!picked ? "Choose a file first." : readingWait || libraryWait)
    : enterMode === "notation" ? (!typed.trim() ? "Type the lives first." : typedView.state === "error" ? "Correct the text above."
      : !unitSettled(typedUnit) ? "Say the unit of the times." : !name.trim() ? "Give the dataset a name." : libraryWait)
    : enterMode === "warranty" ? (!warranty.trim() ? "Paste the warranty table first." : warrantyView.state === "error" ? "Correct the table above."
      : warrantyView.state !== "ok" ? "Reading the table…"
      : !unitSettled(warrantyUnit) ? "Say the unit of one period." : !name.trim() ? "Give the dataset a name." : libraryWait)
      : enterMode === "paste" ? (!name.trim() ? "Give the dataset a name." : !(preview && preview.nCols > 1) ? "Paste a header row and at least one row of data, in two or more columns." : readingWait || libraryWait)
        : (!name.trim() ? "Give the dataset a name." : !hasValue || rowCount === 0 ? "Fill in the times." : !lengthsMatch ? `Give each list one value per unit: ${rowCount} here.` : libraryWait);
  // The days worked out and the file read again with them, then created. Anything the new columns still ask
  // leaves the dialog open on it.
  const now = useRef(null);
  now.current = { valid: !!valid, run, reading: reading?.x || "", settled: !up.loading && !!reading, failed: up.error };
  const addDaysFirst = async () => {
    const problem = daysAdd.current?.();
    if (problem) return;
    for (let k = 0; k < 600 && !now.current.valid; k += 1) {
      await new Promise((done) => setTimeout(done, 100));
      const at = now.current;
      if (at.failed || (at.settled && at.reading && !at.valid && k > 10)) return;
    }
    if (now.current.valid) await now.current.run();
  };
  const submit = split.active ? {
    submitLabel: split.saveLabel, pendingLabel: "Saving…", onSubmit: onSaveSplit,
    canSubmit: split.canSave && !readingWait && libraryReady, missing: split.waitingFor || readingWait || libraryWait,
  } : created ? {
    // The dataset exists but its measurements didn't go in: open it (the refusal said why).
    submitLabel: "Open the dataset", pendingLabel: "Opening…", onSubmit: async () => onCreated(created.ds, created.typedName),
    canSubmit: true, missing: null,
  } : daysFirst && daysReady && !readings && (!enter || enterMode === "paste") ? {
    // The one thing left is adding the days, as they're set above: done on the way.
    submitLabel: `Add the ${inYears ? "ages" : "days"} and create`, pendingLabel: "Creating…", onSubmit: addDaysFirst,
    onBack: enter ? () => go("upload") : null,
    canSubmit: libraryReady && (!enter || !!pasteValid), missing: libraryWait || (enter && !pasteValid ? createWait : null), note: last,
  } : {
    submitLabel: "Create dataset", pendingLabel: "Creating…", onSubmit: run,
    // Entering data: Back to the file drop.
    onBack: enter ? () => go("upload") : null,
    canSubmit: !!valid, missing: valid ? null : createWait || "Settle the notes above first.",
  };

  // The optional second table: readings on the dataset's units.
  const measurementsBox = (busy) => withMeasurements && (
    <Fold className="ds-more ds-meas" title="Add measurements for these units (optional)"
          summary={partHasData(measurements) ? "Readings added" : ""}
          open={measOpen ?? partHasData(measurements)} onToggle={setMeasOpen}>
      <div className="stack">
        <p className="text-muted m-0">{PART_WORDS.measurements.hint}</p>
        <DatasetPartInput value={measurements} onChange={setMeasurements} label="readings"
                          placeholder={PART_WORDS.measurements.placeholder} disabled={busy} />
      </div>
    </Fold>
  );

  const noHeaderBox = (excelNote) => (
    <>
      {headerChoice === null && guessedNoHeader && shownText != null && (
        <p className="ds-header-note" role="status">
          <span>Your first row looks like data, so we've treated it as data.</span>
          <button type="button" className="link" onClick={() => setHeaderChoice(false)}>Undo</button>
        </p>
      )}
      <Checkbox className="ds-check" checked={noHeader} onChange={(e) => setHeaderChoice(e.target.checked)}
                label={<>
                  No header row — the first row is data. Columns are named <code>col 1</code>, <code>col 2</code>, …
                  {excelNote && " (for an Excel file you choose the header row next)"}
                </>} />
    </>
  );

  // Saved as several datasets: the list of them (links to each), and Done.
  if (split.saved) typedIn.current = false; // saved: its links and Done just go
  if (split.saved) return <SplitSavedDialog title={title} list={split.savedList} onClose={onClose} />;
  if (full) return <CapDialog title={title} onClose={onClose}><UploadCapNotice onNavigate={onClose} /></CapDialog>;
  return (
    <FormModal title={title} className="ds-new" onClose={close} {...submit}>
      {({ busy }) => (<>
      {/* A fit's page has said it already, beside the file drop this dialog came from. */}
      {!initialFile && <UploadCapNotice onNavigate={close} />}
      <LastPlaceNote last={last} />
      {step === "upload" && (
        <div className="fit-step">
          {!picked ? (
            <>
              <div
                className={"dropzone" + (dragging ? " dragging" : "")}
                role="button"
                tabIndex={0}
                onClick={() => fileRef.current?.click()}
                onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileRef.current?.click(); } }}
                onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
                onDragLeave={() => setDragging(false)}
                onDrop={(e) => { e.preventDefault(); setDragging(false); typedIn.current = true; onFile(e.dataTransfer.files?.[0]); }}
              >
                <span className="dz-ic">
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M12 16V4m0 0 4 4m-4-4-4 4" /><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" />
                  </svg>
                </span>
                <span className="dz-big">Drop a CSV or Excel file here or <strong>click to browse</strong></span>
              </div>
              <p className="ds-new-alt text-muted">
                No file? <button className="link" onClick={() => { setEnterMode("paste"); go("enter"); }}>Paste the data</button>
                {" · "}
                <button className="link" onClick={() => { setEnterMode("notation"); go("enter"); }}>Type it in</button>
                {!readings && (<>
                  {" · "}
                  <button className="link" onClick={() => { setEnterMode("warranty"); go("enter"); }}>Warranty table</button>
                </>)}
              </p>
              {noHeaderBox(true)}
            </>
          ) : (
            <>
              <div className="ds-file-line">
                <span className="ds-file-name">{picked.file.name}</span>
                {filePreview && (
                  <span className="text-muted">
                    {formatCount(filePreview.nRows)} row{filePreview.nRows === 1 ? "" : "s"} ·{" "}
                    {filePreview.nCols} column{filePreview.nCols === 1 ? "" : "s"}
                  </span>
                )}
                {picked.excel?.sheet && <span className="text-muted">Sheet “{picked.excel.sheet}”</span>}
                {picked.excel && (
                  // Another sheet (or header row) of the same workbook: the picker again, the file kept.
                  <button className="link" disabled={busy}
                          onClick={async () => {
                            const excel = await chooseSheet(picked.file);
                            if (excel) { setError(null); setKeep(null); setLeftOut([]); setPicked({ file: picked.file, excel }); }
                          }}>
                    Change sheet
                  </button>
                )}
                <button className="link" onClick={() => { setPicked(null); setHeaderChoice(null); setError(null); setKeep(null); setLeftOut([]); }}
                        disabled={busy}>
                  Choose another file
                </button>
              </div>
              {!split.active && (
                <Field label="Dataset name">
                  <TextInput value={name} placeholder="e.g. Pump bearing lives"
                             onChange={(e) => setName(e.target.value)} />
                </Field>
              )}
              {warrantyLike && !split.active && (
                <Callout tone="info" role={null} actions={
                  <button disabled={busy} onClick={() => {
                    setWarranty(picked.text);
                    setEnterMode("warranty");
                    go("enter");
                  }}>Read as a warranty table</button>
                }>
                  This file has a shipment column, then counts in each period: the layout of a warranty table.
                </Callout>
              )}
              {serverPreview(up) || (filePreview ? <PreviewTable columns={filePreview.columns} rows={filePreview.preview} /> : null)}
              {picked.text != null && noHeaderBox(false)}
              {split.picker}
              {split.summary}
              {readingBox(busy)}
              {libraryBox(busy)}
              {!split.active && measurementsBox(busy)}
            </>
          )}
          <input ref={fileRef} type="file" accept={`.csv,text/csv,${SPREADSHEET_ACCEPT}`} hidden
                 aria-label="The dataset's file"
                 onChange={(e) => { onFile(e.target.files?.[0]); e.target.value = ""; }} />
          <ErrorNotice error={error} />
          {sheetModal}
        </div>
      )}

      {step === "enter" && (
        <div className="fit-step">
          <SegmentedControl
            label="Entry"
            value={enterMode}
            onChange={setEnterMode}
            style={{ alignSelf: "flex-start" }}
            options={[
              { value: "paste", label: "Paste" },
              { value: "notation", label: "Type it in", title: "Type the lives as text: 120, 310, [400, 450], 1000+" },
              ...(readings ? [] : [{ value: "warranty", label: "Warranty table",
                                     title: "Shipments by return period (a Nevada chart): units shipped and returns each period" }]),
              { value: "form", label: "By column", title: "One list of values per column: times, status, counts…" },
            ]}
          />
          <Field label="Dataset name">
            <TextInput autoFocus value={name} placeholder="e.g. Pump bearing lives"
                       onChange={(e) => setName(e.target.value)} />
          </Field>

          {enterMode === "warranty" ? (
            <>
              <WarrantyTableEntry text={warranty} onText={setWarranty} layout={warrantyLayout} onLayout={setWarrantyLayout}
                                  unit={warrantyUnit} onUnit={setWarrantyUnit} view={warrantyView} disabled={busy} />
              {libraryBox(busy)}
            </>
          ) : enterMode === "notation" ? (
            <>
              <NotationEntry text={typed} onText={setTyped} unit={typedUnit} onUnit={setTypedUnit} view={typedView}
                             disabled={busy} />
              {libraryBox(busy)}
              {measurementsBox(busy)}
            </>
          ) : enterMode === "paste" ? (
            <>
              <Field label="Data">
                <TextArea className="paste-area" value={text} spellCheck={false}
                          placeholder={"hours,failed\n1240,1\n980,1\n1500,0"}
                          onChange={(e) => { setText(e.target.value); setKeep(null); setLeftOut([]); }} />
              </Field>
              {preview ? (
                <div>
                  <div className="ds-section-h">Preview · {preview.nRows} row{preview.nRows === 1 ? "" : "s"} · {preview.nCols} column{preview.nCols === 1 ? "" : "s"}</div>
                  {serverPreview(up) || <PreviewTable columns={preview.columns} rows={preview.preview} />}
                  {preview.nCols === 1 && <p className="text-muted">Only one column detected — separate columns with commas or tabs.</p>}
                </div>
              ) : text.trim() ? <p className="text-muted">Add a header row and at least one data row.</p> : null}
              {noHeaderBox(false)}
              {readingBox(busy)}
              {libraryBox(busy)}
              {measurementsBox(busy)}
            </>
          ) : (
            <div className="stack">
              <p className="text-muted m-0">
                One value per unit, separated by commas.
              </p>
              <ListField f="x" v={vals.x} onChange={setVal} disabled={fieldDisabled("x")}
                         placeholder="1240, 980, 1500, 2100" bad={mismatched("x")} />
              <ListField f="c" v={vals.c} onChange={setVal} placeholder="0 failed · 1 still running (blank: all failed)"
                         bad={mismatched("c")} />
              <Fold className="ds-more" title="More fields" summary={moreSummary}
                    open={moreOpen ?? moreUsed} onToggle={setMoreOpen}>
                <div className="stack">
                  <ListField f="n" v={vals.n} onChange={setVal} placeholder="blank: one each" bad={mismatched("n")} />
                  <div className="ds-pair cluster flex-nowrap items-stretch">
                    <ListField f="xl" v={vals.xl} onChange={setVal} disabled={fieldDisabled("xl")} placeholder="100, 200"
                               bad={mismatched("xl")} />
                    <ListField f="xr" v={vals.xr} onChange={setVal} disabled={fieldDisabled("xr")} placeholder="150, 250"
                               bad={mismatched("xr")} />
                  </div>
                  <div className="ds-pair cluster flex-nowrap items-stretch">
                    <ListField f="tl" v={vals.tl} onChange={setVal} placeholder="one value, or one per unit" broadcast
                               bad={mismatched("tl")} />
                    <ListField f="tr" v={vals.tr} onChange={setVal} placeholder="optional" broadcast bad={mismatched("tr")} />
                  </div>
                </div>
              </Fold>
              {hasValue && !lengthsMatch && (
                <p className="text-muted">Each list needs one value per unit: {rowCount} here.</p>
              )}
              {libraryBox(busy)}
              {measurementsBox(busy)}
            </div>
          )}
          <ErrorNotice error={error} />
        </div>
      )}
      </>)}
    </FormModal>
  );
}

// What a split saved: each dataset, with its link. Nothing more to send, so Done is its one button.
function SplitSavedDialog({ title, list, onClose }) {
  return (
    <Modal title={title} className="ds-new" onClose={onClose} footer={<Button onClick={onClose}>Done</Button>}>
      <div className="fit-step">{list}</div>
    </Modal>
  );
}
