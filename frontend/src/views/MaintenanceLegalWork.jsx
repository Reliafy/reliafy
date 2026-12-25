import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { downloadLegalWork, getLegalWork, listMaintenanceLocations } from "../api.js";
import { RowActions, RowLink, RowMore, rowOpen } from "../components/LibRows.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import { DocumentViewer, LocationPicker, fmtDate } from "../components/MaintenanceParts.jsx";
import { ListFilter, SectionHeader, SectionToolbar, countText } from "../components/SectionPage.jsx";
import useAddressWords from "../components/useAddressWords.js";
import Button from "../components/ui/Button.jsx";
import Chip from "../components/ui/Chip.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Loading from "../components/ui/Loading.jsx";
import Toast from "../components/ui/Toast.jsx";
import { formatCount } from "../format.js";
import {
  NO_PROOF, certificateText, lastDoneNote, lateWords, legalRowLinks, legalSentence, legalTaskPath, notSaidText, resultChips, showOf, showOptions, waitsWords,
} from "../legalWork.js";
import { safeHref } from "../maintenanceFields.js";
import { workOrderPath } from "../maintenanceOrders.js";
import { LEGAL_LABEL } from "../navigation.js";
import usePhone from "../usePhone.js";
import "./Maintenance.css";

const HELP = { guide: "maintenance-required-by-law" };
const PURPOSE = "Every task a law, a regulation or a standard requires: when it was last done, by whom, the result, the proof, and when it's next due.";
const PAGE = 100;

// Maintenance › Required by law: what to show an auditor. Overdue first, then what failed, then certificates that have
// run out, then by when it's next due. The place, what's shown and the words searched for are in the address.
export default function MaintenanceLegalWork() {
  const navigate = useNavigate();
  const phone = usePhone();
  const [params, setParams] = useSearchParams();
  const locationId = params.get("location") || "";
  const show = showOf(params.get("show"));
  const words = params.get("q") || "";
  const setParam = (key, value) => setParams((p) => {
    const next = new URLSearchParams(p);
    if (value) next.set(key, value); else next.delete(key);
    return next;
  }, { replace: true });
  const [query, setQuery] = useAddressWords(words, (w) => setParam("q", w.trim()));
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [locations, setLocations] = useState([]);
  const [viewing, setViewing] = useState(null); // a PDF, open over the list
  const seq = useRef(0);
  const asked = JSON.stringify({ location_id: locationId, show, q: words });
  const load = useCallback((offset = 0) => {
    const n = ++seq.current;
    setError(null);
    setBusy(true);
    getLegalWork({ ...JSON.parse(asked), limit: PAGE, offset }).then((d) => {
      if (n === seq.current) setData((was) => (offset && was ? { ...d, rows: [...was.rows, ...d.rows] } : d));
    }, (e) => n === seq.current && setError(e.message)).finally(() => n === seq.current && setBusy(false));
  }, [asked]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    listMaintenanceLocations().then((d) => setLocations(d.locations || [])).catch(() => {});
  }, []);
  const narrowed = locationId || words;
  const rows = data?.rows || [];
  const list = { rows, navigate, onView: setViewing };
  return (
    <div className="app">
      <SectionHeader section="maintenance" title={LEGAL_LABEL} help={HELP} purpose={PURPOSE} />
      {!data ? (error ? <LoadFailed what="Couldn't load the list." error={error} onRetry={() => load()} /> : <Loading card />) : !data.counts.all && !narrowed ? (
        <EmptyState level={2} title="Nothing is required by law yet" guide={HELP.guide}
                    body="On a task, set Where it comes from to Law, regulation or standard, and say which one. It's listed here with when it was last done, the result and the proof." />
      ) : (
        <>
          {data.counts.all > 0 && <p className="maint-answer">{legalSentence(data.counts)}</p>}
          <SectionToolbar className="maint-filters" count={countText(data.total, data.counts.all, ["task", "tasks"])}
                          search={{ value: query, onChange: setQuery, placeholder: "Search the list…", label: "Search the list" }}>
            {locations.length > 0 && (
              <label className="maint-row text-muted mt-0 gap-2">
                In
                <LocationPicker locations={locations} value={locationId} emptyLabel="Every location" onChange={(v) => setParam("location", v)} />
              </label>
            )}
            <ListFilter label="Show" value={show} onChange={(v) => setParam("show", v)} options={showOptions(data.counts)} />
            <Export asked={asked} disabled={!data.total} />
          </SectionToolbar>
          {error && <LoadFailed what="Couldn't load the list." error={error} onRetry={() => load()} />}
          {!rows.length ? <EmptyState inline>{data.counts.all ? "None like that." : "No task here is required by law."}</EmptyState>
            : phone ? <Cards {...list} /> : <Rows {...list} />}
          {data.total > rows.length && (
            <Button variant="secondary" size="sm" disabled={busy} onClick={() => load(rows.length)}>
              {busy ? "Loading…" : `Show ${formatCount(Math.min(PAGE, data.total - rows.length))} more of ${formatCount(data.total)}`}
            </Button>
          )}
        </>
      )}
      {viewing && <DocumentViewer doc={viewing} onClose={() => setViewing(null)} />}
    </div>
  );
}

function Export({ asked, disabled }) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState("");
  const save = async () => {
    setBusy(true);
    setFailed("");
    try {
      await downloadLegalWork(JSON.parse(asked));
    } catch (e) {
      setFailed(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Button variant="secondary" size="sm" onClick={save} disabled={disabled || busy} aria-busy={busy || undefined}>{busy ? "Exporting…" : "Export to Excel"}</Button>
      {failed && <Toast message={failed} tone="danger" onClose={() => setFailed("")} />}
    </>
  );
}

// A row's ⋯: the asset at the task, then the jobs behind what the row says.
const menuOf = (r, navigate) => legalRowLinks(r).map((x) => ({ id: x.id, label: x.label, onSelect: () => navigate(x.to) }));

function Rows({ rows, navigate, onView }) {
  return (
    <div className="lib maint-scroll"><table className="table">
      <thead><tr><th>Task</th><th>On</th><th>How often</th><th>Last done</th><th>Result</th><th>Proof</th><th>Next due</th><th><span className="sr-only">Actions</span></th></tr></thead>
      <tbody>
        {rows.map((r) => {
          const to = legalTaskPath(r);
          return (
            <tr key={r.task_id} className="is-clickable" onClick={rowOpen(navigate, to)}>
              <td><RowLink to={to}>{r.name}</RowLink>{r.law && <div className="text-muted sm">{r.law}</div>}</td>
              <td title={r.where}>{r.on.name}{r.place && r.place !== r.on.name && <div className="text-muted sm">{r.place}</div>}</td>
              <td className="text-muted sm">{r.timing}</td>
              <td><LastDone row={r} /></td>
              <td><Result row={r} /></td>
              <td><Proof row={r} onView={onView} /></td>
              <td>
                <span className="maint-nowrap">{r.next_due ? fmtDate(r.next_due) : waitsWords(r) || "—"}</span>
                {r.overdue && <div><Chip tone="danger">{lateWords(r)}</Chip></div>}
                {r.open_work_order && <div className="text-muted sm"><JobLink job={r.open_work_order} /> is open</div>}
              </td>
              <RowActions name={r.name} to={to} actions={menuOf(r, navigate)} />
            </tr>
          );
        })}
      </tbody>
    </table></div>
  );
}

// A job's number inside a row: it opens the job, not the row's task.
const JobLink = ({ job }) => <Link to={workOrderPath(job.id)} onClick={(e) => e.stopPropagation()}>#{job.number}</Link>;

function LastDone({ row }) {
  const { last } = row;
  if (!row.last_done) return <span className="text-muted sm">No record</span>;
  return (
    <>
      <span className="maint-nowrap">{fmtDate(row.last_done)}</span>
      {last?.who && <div className="text-muted sm">{last.who}</div>}
      <div className="text-muted sm">
        {last ? <JobLink job={last.work_order} /> : "No work order"}
        {lastDoneNote(row) && ` · ${lastDoneNote(row)}`}
      </div>
    </>
  );
}

function Result({ row }) {
  const blank = notSaidText(row.missing);
  const chips = resultChips(row);
  if (!chips.length && !blank) return "—";
  return <>{chips.map((c) => <Chip key={c.label} tone={c.tone}>{c.label}</Chip>)}{blank && <div className="text-muted sm">{blank}</div>}</>;
}

// The certificate: its number, the files and links (each opens), when it runs out.
function Proof({ row, onView }) {
  const { last } = row;
  if (!row.last_done) return "—";
  return (
    <>
      {row.missing.includes("proof") && <Chip tone="warning">{NO_PROOF}</Chip>}
      {last?.number && <div className="wrap-anywhere">{last.number}</div>}
      {(last?.files || []).map((d) => <div key={d.id} className="wrap-anywhere"><File doc={d} onView={onView} /></div>)}
      {last?.expired ? <div><Chip tone="danger">Ran out {fmtDate(last.expires)}</Chip></div>
        : last?.expires && <div className="text-muted sm">Runs out {fmtDate(last.expires)}</div>}
    </>
  );
}

function File({ doc, onView }) {
  if (doc.stored) return <button type="button" className="link maint-doc-title" onClick={(e) => { e.stopPropagation(); onView(doc); }}>{doc.title}</button>;
  const href = safeHref(doc.url);
  return href ? <a href={href} target="_blank" rel="noopener noreferrer" onClick={(e) => e.stopPropagation()}>{doc.title}</a> : doc.title;
}

// On a phone each is a card row: the task and what's wrong with it, then the rest in a line. Its files open from its
// last job, in the ⋯.
function Cards({ rows, navigate, onView }) {
  return (
    <ul className="maint-cards">
      {rows.map((r) => {
        const proof = (r.last?.files || [])[0];
        const menu = [{ id: "open", label: "Open", onSelect: () => navigate(legalTaskPath(r)) },
          proof?.stored && { id: "proof", label: `Open ${proof.title}`, onSelect: () => onView(proof) },
          proof && !proof.stored && safeHref(proof.url) && { id: "proof", label: `Open ${proof.title}`, onSelect: () => window.open(safeHref(proof.url), "_blank", "noopener") },
          ...menuOf(r, navigate)].filter(Boolean);
        const meta = [r.on.name, r.place !== r.on.name && r.place, r.law, r.last_done ? `Last done ${fmtDate(r.last_done)}${r.last?.who ? ` by ${r.last.who}` : ""}` : "No record of it being done",
          lastDoneNote(r), notSaidText(r.missing), r.last && certificateText(r.last), r.last?.files.length ? `${r.last.files.length} ${r.last.files.length === 1 ? "file" : "files"}` : "",
          r.next_due ? `Next due ${fmtDate(r.next_due)}` : waitsWords(r)].filter(Boolean);
        return (
          <li key={r.task_id}>
            <Link to={legalTaskPath(r)} className="maint-card-row">
              <span className="maint-card-title">{r.name}
                {r.overdue && <> <Chip tone="danger">{lateWords(r)}</Chip></>}
                {resultChips(r).map((c) => <span key={c.label}> <Chip tone={c.tone}>{c.label}</Chip></span>)}
                {r.missing.includes("proof") && <> <Chip tone="warning">{NO_PROOF}</Chip></>}
              </span>
              <span className="maint-card-meta text-muted sm">{meta.join(" · ")}</span>
            </Link>
            <RowMore name={r.name} actions={menu} />
          </li>
        );
      })}
    </ul>
  );
}
