import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  deleteFieldReport, getFieldReport, getFieldReportMediaBlob, keepFieldReport, listFieldReports, setFieldReportStatus,
} from "../api.js";
import { SectionHeader, SectionToolbar, ListFilter } from "../components/SectionPage.jsx";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import { today } from "../components/MaintenanceParts.jsx";
import {
  STATUS_CHIP, STATUS_LABEL, arrivingText, clockLength, contentsText, keepText, matches, takenText,
} from "../fieldReports.js";
import { workOrderPath } from "../maintenanceOrders.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import "./Maintenance.css";
import LoadFailed from "../components/LoadFailed.jsx";
import Loading from "../components/ui/Loading.jsx";
import Panel from "../components/Panel.jsx";
import Callout from "../components/ui/Callout.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import { useViewOnly, ViewOnlyNote } from "../components/MaintenanceDoor.jsx";

const STATUSES = [
  { value: "", label: "All" },
  { value: "new", label: "New" },
  { value: "parsed", label: "Read" },
  { value: "done", label: "Done" },
];
const KIND = { Position: "Position", Location: "Location", Item: "Item", WorkOrder: "Work order" };

// Maintenance › Field reports: what people in the field recorded (notes, photos,
// sound), newest first. A report changes nothing by itself: read it, make the
// changes with the ordinary pages, then mark it read and done.
export default function MaintenanceFieldReports() {
  const [status, setStatus] = useState("");
  const [query, setQuery] = useState("");
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [openId, setOpenId] = useState(null);
  const load = useCallback(() => listFieldReports(status ? { status } : {}).then(setData).catch((e) => setError(e.message)), [status]);
  useEffect(() => {
    setData(null);
    load();
  }, [load]);
  const rows = data?.reports;
  const shown = (rows || []).filter((r) => matches(r, query));
  const day = today();
  const opened = shown.find((r) => r.id === openId) || null;
  const canKeep = !useViewOnly({ keepReports: true });
  return (
    <div className="app">
      <SectionHeader
        section="maintenance"
        title="Field reports"
        purpose="What people saw in the field: notes, photos and sound, as they recorded them."
      />
      <ViewOnlyNote>{canKeep ? "You can still keep or delete a report." : null}</ViewOnlyNote>
      {error && <Callout tone="danger">{error}</Callout>}
      {data && (
        <p className="maint-answer">
          {data.total === 0 ? "No field reports here."
            : `${data.counts.new} new, ${data.counts.parsed} read, ${data.counts.done} done.`}
          {" "}A report's content is deleted {data.keep_days} days after it was made, or {data.keep_days_done} days
          after it is marked done, unless you keep it.
        </p>
      )}
      <SectionToolbar
        className="maint-filters"
        count={rows == null ? "Loading…" : shown.length === rows.length
          ? `${rows.length} ${rows.length === 1 ? "report" : "reports"}` : `${shown.length} of ${rows.length} reports`}
        search={{ value: query, onChange: setQuery, placeholder: "Search reports…" }}
      >
        <ListFilter label="Status" value={status} onChange={setStatus} options={STATUSES} />
      </SectionToolbar>
        {rows == null ? null : rows.length === 0 ? (
          <EmptyState body={status ? "No reports with that status." : "No field reports yet. They arrive from the field app, or from the API "
                + "(reliafy capture new)."} />
        ) : shown.length === 0 ? (
          <EmptyState inline>No report matches.</EmptyState>
        ) : (
          <div className="lib list-rows maint-scroll"><table className="table">
            <thead><tr><th>Report</th><th>Made</th><th>By</th><th>About</th><th>Holds</th><th>Status</th></tr></thead>
            <tbody>
              {shown.map((r) => (
                <ReportRows key={r.id} report={r} day={day} open={openId === r.id}
                  onToggle={() => setOpenId(openId === r.id ? null : r.id)} />
              ))}
            </tbody>
          </table></div>
        )}
        {/* The open report sits under the table, not inside it, so it wraps on a phone. */}
        {opened && <ReportDetail key={opened.id} id={opened.id} row={opened} day={day} onChanged={load} />}
    </div>
  );
}

function ReportRows({ report, day, open, onToggle }) {
  const holds = contentsText(report);
  return (
    <>
      <tr className={`is-clickable${open ? " field-report-open" : ""}`} onClick={onToggle}>
        <td className="field-report-name">
          <button type="button" className="link quiet lib-name" aria-expanded={open} onClick={(e) => { e.stopPropagation(); onToggle(); }}>
            {report.title}
          </button>
          <div className="text-muted sm">{report.notes_preview || "No notes"}</div>
        </td>
        <td className="maint-nowrap text-muted sm">{takenText(report.taken_at)}</td>
        <td className="text-muted sm">{report.by_name || "—"}</td>
        <td className="text-muted sm">{report.about.map((a) => a.name || KIND[a.kind]).join(", ") || "—"}</td>
        <td className="text-muted sm">{holds || "Notes only"}{!report.complete && <> <span className="chip chip-warning">arriving</span></>}</td>
        <td className="maint-nowrap">
          <span className={`chip ${STATUS_CHIP[report.status]}`}>{STATUS_LABEL[report.status]}</span>
          <div className="text-muted sm">{keepText(report, day)}</div>
        </td>
      </tr>
    </>
  );
}

// The open report: a Panel inline (a card under the table). Its head: the title and status; its key
// facts: when, by whom, about what, what it holds; its notes and attachments; its footer: the
// status changes and Keep, how long it's kept, and Delete content last.
function ReportDetail({ id, row, day, onChanged }) {
  const viewOnly = useViewOnly();
  const cantKeep = useViewOnly({ keepReports: true }); // Keep and Delete outlast a person's own plan
  const confirm = useConfirm();
  const workOrders = useWorkManagementOn();
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let live = true;
    getFieldReport(id).then((r) => live && setReport(r)).catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [id]);

  const act = async (work) => {
    setBusy(true);
    setError(null);
    try {
      const next = await work();
      if (next && next.id) setReport(next);
      await onChanged();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    const ok = await confirm({
      title: "Delete this report's content?",
      body: "Its notes, photos, sound and files are deleted for good. A photo you have linked to a position, item, "
        + "location or work order stays there. The record that the report existed stays.",
      confirmLabel: "Delete content",
    });
    if (ok) await act(async () => { await deleteFieldReport(id); return getFieldReport(id); });
  };

  const frame = { mode: "inline", className: "field-report-panel", title: row.title, ariaLabel: `Field report: ${row.title}` };
  if (error && !report) return <Panel {...frame}><LoadFailed what="Couldn't load the report." error={error} /></Panel>;
  if (!report) return <Panel {...frame}><Loading /></Panel>;
  const photos = report.media.filter((m) => m.kind === "photo");
  const sounds = report.media.filter((m) => m.kind === "audio");
  const files = report.media.filter((m) => m.kind === "file");
  const arriving = arrivingText(report);
  const holds = contentsText(report);
  return (
    <Panel {...frame} busy={busy}
           status={<span className={`chip ${STATUS_CHIP[report.status]}`}>{STATUS_LABEL[report.status]}</span>}
           facts={[
             { key: "made", label: "Made", value: takenText(report.taken_at) },
             { key: "by", label: "By", value: report.by_name || "—" },
             { key: "holds", label: "Holds", value: holds || "Notes only", bound: report.complete === false ? "still arriving" : null },
           ]}
           footer={(
             <Panel.Footer status={keepText(report, day)}
                           danger={!report.expired ? { label: "Delete content", onClick: remove, disabled: !!cantKeep || busy } : null}>
               {report.status !== "done" && <button disabled={!!viewOnly || busy} onClick={() => act(() => setFieldReportStatus(id, "done"))}>Mark done</button>}
               {report.status === "new" && <button className="secondary" disabled={!!viewOnly || busy} onClick={() => act(() => setFieldReportStatus(id, "parsed"))}>Mark read</button>}
               {report.status !== "new" && <button className="secondary" disabled={!!viewOnly || busy} onClick={() => act(() => setFieldReportStatus(id, "new"))}>Mark new</button>}
               {!report.expired && (
                 <button className="secondary" disabled={!!cantKeep || busy} onClick={() => act(() => keepFieldReport(id, !report.keep))}>
                   {report.keep ? "Stop keeping" : "Keep"}
                 </button>
               )}
               {report.status_note && <span className="text-muted">Note: {report.status_note}</span>}
             </Panel.Footer>
           )}>
      <div className="field-report">
      {error && <Callout tone="danger">{error}</Callout>}
      {report.expired ? (
        <p className="text-muted">This report's content was deleted on {report.expired_on}. Only the record that it existed is kept.</p>
      ) : (
        <>
          {report.clock_suspect && (
            <p className="text-muted">The phone's clock was ahead of the server's when this arrived, so the time it shows may be wrong.</p>
          )}
          {arriving && <p className="text-muted">{arriving}</p>}
          <p className="field-report-notes">{report.notes || <span className="text-muted">No notes.</span>}</p>
          {report.about.length > 0 && (
            <p className="text-muted">
              About:{" "}
              {report.about.map((a, i) => (
                <span key={a.id}>
                  {i > 0 && ", "}
                  {a.kind === "WorkOrder" && !workOrders
                    ? <>{a.number != null ? `#${a.number} ` : ""}{a.name} (work order)</>
                    : a.kind === "WorkOrder"
                    ? <Link to={workOrderPath(a.id)}>{a.number != null ? `#${a.number} ` : ""}{a.name}</Link>
                    : <>{a.name} ({KIND[a.kind].toLowerCase()})</>}
                </span>
              ))}
            </p>
          )}
          {report.about_missing > 0 && (
            <p className="text-muted">It also pointed at {report.about_missing} thing{report.about_missing === 1 ? "" : "s"} that
              {report.about_missing === 1 ? " is" : " are"} no longer in the workspace.</p>
          )}
          {report.location && (
            <p className="text-muted">
              Location (added by its author): {report.location.lat}, {report.location.lon}
              {report.location.accuracy_m != null && ` (within ${Math.round(report.location.accuracy_m)} m)`}
            </p>
          )}
          {photos.length > 0 && (
            <div className="maint-photos">
              {photos.map((m) => (
                <figure key={m.id}>
                  <Media reportId={id} media={m} size="full" />
                  {(m.caption || m.also_on?.length > 0) && (
                    <figcaption className="text-muted">
                      {m.caption}{m.also_on?.length > 0 && ` Also on ${m.also_on.map((t) => t.name).join(", ")}.`}
                    </figcaption>
                  )}
                </figure>
              ))}
            </div>
          )}
          {sounds.map((m, i) => (
            <div key={m.id} className="field-report-sound cluster">
              <span className="text-muted">Recording {i + 1}{m.duration_s ? ` (${clockLength(m.duration_s)})` : ""}</span>
              <Media reportId={id} media={m} />
            </div>
          ))}
          {files.map((m) => (
            <div key={m.id} className="field-report-sound cluster">
              <span className="text-muted">{m.name}</span>
              <Media reportId={id} media={m} />
            </div>
          ))}
        </>
      )}
      </div>
    </Panel>
  );
}

// One attachment from the signed-in endpoint, through an object URL: a photo
// shown, a recording with the browser's player, a file as a link that opens it.
function Media({ reportId, media, size = "full" }) {
  const [src, setSrc] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let url = null;
    let alive = true;
    getFieldReportMediaBlob(reportId, media.id, size)
      .then((blob) => {
        url = URL.createObjectURL(blob);
        if (alive) setSrc(url);
      })
      .catch(() => alive && setFailed(true));
    return () => {
      alive = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [reportId, media.id, size]);
  if (failed) return <span className="text-muted">Could not be loaded.</span>;
  if (media.kind === "photo") {
    return src ? <a href={src} target="_blank" rel="noreferrer"><img src={src} alt={media.caption || "Photo from the report"} className="maint-photo" /></a>
      : <div className="maint-photo maint-photo-blank" />;
  }
  if (!src) return <Loading inline />;
  if (media.kind === "audio") return <audio controls preload="metadata" src={src} aria-label="Recording from the report" />;
  return <a href={src} target="_blank" rel="noreferrer">Open {media.name}</a>;
}
