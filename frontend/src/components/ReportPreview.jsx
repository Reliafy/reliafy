import { useEffect, useState } from "react";
import { viewReport } from "../api.js";
import { showAsIssued } from "../asIssued.js";
import ReportView from "../views/PublicReport.jsx";
import { itemPath } from "../navigation.js";
import { installPrintFit } from "../printFit.js";
import { drawChartAt } from "../chartRedraw.js";
import { Body } from "../views/PublicArtifact.jsx";
import "./ReportComposer.css";
import Loading from "./ui/Loading.jsx";
import Callout from "./ui/Callout.jsx";

// A saved report read inside the app (Reports › a report › View): the same
// page its share link shows (and a fleet forecast's cost by year, which the link
// leaves out), section by section, read in this workspace, so a
// team's report (which has no public link yet) can be read and printed here.
// Print prints the report alone: the app's menu and bars are left off paper.
// Where a section's item opens: its own page in this workspace (the model behind a
// figure), or nothing for an item that's gone or has no page.
export const sectionPath = (s) => (s?.item_id ? itemPath(s.collection, s.item_id) : null);

// Read here, a section has what its item's own page has that the share page leaves out.
const InAppBody = (props) => <Body {...props} inApp />;

// ``load`` reads something else in its place: an issue of it, as it was (ReportIssues.jsx), which ``onLoaded`` hears.
export default function ReportPreview({ id, load = null, onLoaded = null }) {
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let live = true;
    setReport(null);
    setError(null);
    (load ? load() : viewReport(id)).then((r) => {
      if (!live) return;
      showAsIssued(r.as_of);
      setReport(r);
      onLoaded?.(r);
    }, (e) => live && setError(e.message));
    return () => { live = false; showAsIssued(null); };
  }, [id, load, onLoaded]);

  // While it shows, printing prints the report only.
  useEffect(() => {
    document.body.classList.add("printing-report");
    const unfit = installPrintFit(".rc-view", drawChartAt); // its charts and diagrams fitted to the paper
    return () => { unfit(); document.body.classList.remove("printing-report"); };
  }, []);

  if (error) return <Callout tone="danger">{error}</Callout>;
  if (!report) return <Loading card label="Loading the report…" />;
  return (
    <div className="rc-view">
      <ReportView report={report} sharedBy={null} Item={InAppBody} openPath={sectionPath} />
    </div>
  );
}
