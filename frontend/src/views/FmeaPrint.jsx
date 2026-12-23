import { useEffect, useMemo, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { getPositionRcm } from "../api.js";
import usePageTitle from "../components/usePageTitle.js";
import { LETTERS_NOTE, ORDERS, printHead, printLabel, printMeta, printTable } from "../fmeaPrint.js";
import { formatDay } from "../dates.js";
import { fmt3 } from "../fmea.js";
import { formatNumber } from "../format.js";
import { explorerPath } from "../assetTree.js";
import "./Maintenance.css";
import "../components/FmeaPanels.css";
import LoadFailed from "../components/LoadFailed.jsx";
import Loading from "../components/ui/Loading.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import ScrollCue from "../components/ui/ScrollCue.jsx";
import SegmentedControl from "../components/ui/SegmentedControl.jsx";

// The print view of a position's FME(C)A (/asset-register/positions/:id/fmea):
// one plain, full-width worksheet table, it and everything inside it, one row
// per failure mode (the rows the CSV export writes, rcmImport.js; which of
// them and in what order, fmeaPrint.js), with print CSS for a landscape page. Opened from the FME(C)A tab's overflow menu
// (Print view); Print prints it.

const NUMERIC = new Set(["Severity", "Occurrence", "Detection", "RPN", "Failure rate", "Mode ratio", "Loss probability", "Operating time", "Mode criticality"]);
const ROUNDED = new Set(["Failure rate", "Mode ratio", "Loss probability", "Operating time", "Mode criticality"]);

export default function FmeaPrint() {
  const { id } = useParams();
  const navigate = useNavigate();
  // Back to where it was opened (a product's structure tab, or the Explorer);
  // opened from a link, the Explorer on this position.
  const back = useLocation().state?.back || explorerPath("positions", { tab: "fmea", sel: id });
  const [sheet, setSheet] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let live = true;
    setSheet(null);
    setError(null);
    getPositionRcm(id, "below").then((d) => live && setSheet(d), (e) => live && setError(e.message));
    return () => { live = false; };
  }, [id]);
  const top = sheet?.positions?.[0];
  usePageTitle(top ? `${top.name} FME(C)A` : "FME(C)A");
  const [order, setOrder] = useState("tree");
  const { columns, rows, left, same } = useMemo(() => (sheet ? printTable(sheet, order) : { columns: [], rows: [], left: [], same: [] }), [sheet, order]);
  const meta = printMeta(sheet, sheet?.today ? formatDay(sheet.today) : null);
  return (
    <div className="app fm-print">
      <div className="fm-print-head">
        <div>
          <h1>{top ? top.name : "FME(C)A"}</h1>
          <p className="text-muted m-0">FME(C)A worksheet{top ? `: ${top.name} and everything inside it` : ""}</p>
          {meta && <p className="text-muted m-0">{meta}</p>}
        </div>
        <div className="fm-print-acts">
          <SegmentedControl label="Order" options={ORDERS} value={order} onChange={setOrder} />
          <button type="button" className="secondary" onClick={() => navigate(back)}>Back</button>
          <button type="button" onClick={() => window.print()}>Print</button>
        </div>
      </div>
      {error ? (
        <LoadFailed what="Couldn't load the worksheet." error={error} />
      ) : !sheet ? (
        <Loading card />
      ) : !rows.length ? (
        <EmptyState body="No functions or failure modes here yet. Add them on the Explorer's FME(C)A tab." />
      ) : (
        <>
        {same.length > 0 && (
          <p className="text-muted sm">On every row: {same.map((x) => `${x.label.toLowerCase()} ${x.label === "Operating time" ? formatNumber(x.value, { sig: 3 }) : ROUNDED.has(x.label) ? fmt3(x.value) : x.value}`).join(" · ")}.</p>
        )}
        <ScrollCue className="maint-scroll">
          <table className="table table-compact table-sticky">
            <thead>
              <tr>{columns.map((h) => <th key={h} scope="col" className={NUMERIC.has(h) ? "num" : undefined}>{printHead(h)}</th>)}</tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (r.place != null ? (
                <tr key={i} className="fm-place"><th scope="colgroup" colSpan={columns.length}>{r.place && <>{r.place} · </>}<span className="fm-place-fn">{r.fn}</span></th></tr>
              ) : (
                <tr key={i} className={r.mode ? undefined : "fm-fn"}>
                  {columns.map((h, c) => {
                    const v = r.cells[c];
                    // A failure mode with no criticality (a figure missing): a dash, as on the tab, never a number.
                    const none = h === "Mode criticality" && r.mode ? "–" : "";
                    const text = v == null || v === "" ? none : ROUNDED.has(h) ? fmt3(v) : h === "Due date" ? formatDay(v) : String(v);
                    return <td key={h} className={NUMERIC.has(h) ? "num" : undefined}>{text}</td>;
                  })}
                </tr>
              )))}
            </tbody>
          </table>
        </ScrollCue>
        <p className="text-muted sm">{LETTERS_NOTE}{left.length > 0 && ` Not filled in, so not shown: ${left.map(printLabel).join(", ")}.`}</p>
        </>
      )}
    </div>
  );
}
