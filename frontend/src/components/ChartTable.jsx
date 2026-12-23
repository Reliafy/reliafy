import { Fragment } from "react";
import Modal from "./Modal.jsx";
import Button from "./ui/Button.jsx";
import { chartCsvRows, evenRows } from "../chartNumbers.js";
import { csvFileName, downloadCsv } from "../csv.js";
import { formatCount } from "../format.js";

// A chart's numbers as a table (Plot.jsx's "Table" button): what a pointer reads one point at a time,
// all at once, for a keyboard, a screen reader or a figure to copy. A long line shows an even pick of
// its points; the CSV has every one.
export default function ChartTable({ title, tables, onClose }) {
  return (
    <Modal title={title} onClose={onClose} className="modal-xl"
           footer={<>
             <Button variant="secondary" onClick={() => downloadCsv(chartCsvRows(tables), csvFileName(title.replace(/ — /g, " "), "numbers"))}>
               Download CSV
             </Button>
             <Button onClick={onClose}>Done</Button>
           </>}>
      <div className="stack gap-4">
        {tables.map((t, i) => {
          const rows = evenRows(t.rows);
          return (
            <Fragment key={i}>
              {(tables.length > 1 || rows.length < t.rows.length) && (
                <p className="text-muted m-0">
                  {tables.length > 1 && t.name && t.head.length < 3 ? `${t.name}: ` : ""}
                  {rows.length < t.rows.length
                    ? `${formatCount(rows.length)} of the ${formatCount(t.rows.length)} points drawn, evenly spread. The CSV has them all.`
                    : `${formatCount(t.rows.length)} ${t.rows.length === 1 ? "point" : "points"}.`}
                </p>
              )}
              <div className="table-scroll">
                <table className={"table table-compact" + (t.words ? "" : " table-numbers")}>
                  <thead>
                    <tr>{t.head.map((h, k) => <th key={k} scope="col">{h.name}{h.sub && <span className="th-unit">{h.sub}</span>}</th>)}</tr>
                  </thead>
                  <tbody>
                    {rows.map((r, k) => <tr key={k}>{r.map((c, j) => (j === 0 ? <th key={j} scope="row">{c}</th> : <td key={j}>{c || "—"}</td>))}</tr>)}
                  </tbody>
                </table>
              </div>
            </Fragment>
          );
        })}
      </div>
    </Modal>
  );
}
