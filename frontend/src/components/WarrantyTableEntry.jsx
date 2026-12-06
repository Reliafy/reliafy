import { useEffect, useRef, useState } from "react";
import Fold from "./ui/Fold.jsx";
import Field from "./ui/Field.jsx";
import Button from "./ui/Button.jsx";
import { TextArea } from "./ui/Controls.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import Units from "./Units.jsx";
import PreviewTable from "./PreviewTable.jsx";
import Loading from "./ui/Loading.jsx";
import { useSpreadsheet } from "./ExcelSheetPicker.jsx";
import { SPREADSHEET_ACCEPT, excelToCsvFile, isSpreadsheetFile, readWarrantyTable } from "../api.js";
import { createNotationReader } from "../notationReading.js";
import { formatCount } from "../format.js";
import {
  WARRANTY_EXAMPLE, WARRANTY_EXAMPLE_AGE, WARRANTY_LAYOUTS, warrantyKey, warrantyView,
} from "../warrantyTable.js";

// The live reading of a pasted warranty table: what the server read it as, a short pause after each change
// (to the text, the layout or the unit). Answers warrantyView's object.
export function useWarrantyReading(text, layout, unit) {
  const [answer, setAnswer] = useState(null);
  const reader = useRef(null);
  if (!reader.current) {
    reader.current = createNotationReader((key, opts) => {
      const k = JSON.parse(key);
      return readWarrantyTable(k.text, k.unit, k.layout, opts);
    }, setAnswer);
  }
  const key = String(text || "").trim() ? warrantyKey(text, layout, unit) : "";
  useEffect(() => { reader.current.read(key); }, [key]);
  useEffect(() => () => reader.current.stop(), []);
  return warrantyView(key, answer);
}

// New dataset's "Warranty table": a shipment-by-return-period table (a Nevada chart) pasted or read from a
// file, its layout, the unit of one period, and the live reading: each shipment as read, and the life data
// it will be saved as (returns interval censored in their period, survivors right censored at their age).
export default function WarrantyTableEntry({ text, onText, layout, onLayout, unit, onUnit, view, disabled }) {
  const fileRef = useRef(null);
  const [fileError, setFileError] = useState(null);
  const { chooseSheet, modal: sheetModal } = useSpreadsheet();
  const onFile = async (file) => {
    if (!file) return;
    setFileError(null);
    try {
      if (isSpreadsheetFile(file)) {
        const excel = await chooseSheet(file);
        if (!excel) return;
        onText(await (await excelToCsvFile(file, excel.sheet, excel.headerRow)).text());
      } else {
        onText(await file.text());
      }
    } catch (e) {
      setFileError(e?.message || "The file couldn't be read.");
    }
  };
  const example = layout === "warranty_age" ? WARRANTY_EXAMPLE_AGE : WARRANTY_EXAMPLE;
  return (
    <div className="ds-notation">
      <SegmentedControl label="Columns" showLabel value={layout} onChange={onLayout} options={WARRANTY_LAYOUTS} />
      <Field label="Table" help="One row per shipment: its label, the number shipped, then its returns in each period."
             error={view.state === "error" ? view.error : fileError}>
        <TextArea className="paste-area ds-notation-text" value={text} spellCheck={false} disabled={disabled}
                  placeholder={example.text} onChange={(e) => onText(e.target.value)} />
      </Field>
      <div className="cluster gap-3">
        <Button variant="secondary" size="sm" disabled={disabled} onClick={() => fileRef.current?.click()}>
          Read from a file…
        </Button>
        <input ref={fileRef} type="file" accept={`.csv,.tsv,.txt,text/csv,${SPREADSHEET_ACCEPT}`} hidden
               onChange={(e) => { onFile(e.target.files?.[0]); e.target.value = ""; }} />
      </div>
      <Fold className="ds-more" title="What does the table look like?">
        <div className="stack">
          <p className="text-muted m-0">{example.words}</p>
          <PreviewTable columns={example.columns} rows={example.rows} />
          <p className="text-muted m-0">
            A header row is optional. Paste from a spreadsheet, or separate the cells with commas.
          </p>
        </div>
      </Fold>
      <Units value={unit} onChange={onUnit} listId="warranty-units" label="Unit of one period" />
      {view.state === "reading" && <Loading inline as="p" label="Reading…" />}
      {view.state === "ok" && (
        <section className="ds-notation-read" aria-label="What was read">
          <p className="ds-notation-summary m-0" role="status">
            Read as: <strong>{view.summary}</strong>
          </p>
          <div className="ds-section-h">Shipments</div>
          <PreviewTable columns={["Shipment", "Shipped", "In service", "Returned", "Still in service"]}
                        rows={view.shipments.slice(0, 8).map((s) => [
                          s.label, formatCount(s.shipped), formatCount(s.in_service), formatCount(s.returned),
                          formatCount(s.survivors)])} />
          <div className="ds-section-h">
            Saved as {view.nRows} row{view.nRows === 1 ? "" : "s"} · columns {view.columns.join(", ")}
          </div>
          <PreviewTable columns={view.columns} rows={view.rows} />
        </section>
      )}
      {sheetModal}
    </div>
  );
}
