import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { listRbdRunDiagrams, listRbdRuns } from "../api.js";
import PageHeader from "../components/ui/PageHeader.jsx";
import { SectionHeader } from "../components/SectionPage.jsx";
import Chip from "../components/ui/Chip.jsx";
import { formatDate, formatDateTime } from "../dates.js";
import { relativeTime } from "../instrument.js";
import { availabilityText, byText, keptLine, runtimeText, statusChip, viaText } from "../rbdRuns.js";
import "../components/RbdRuns.css";
import { RBDS_PATH, SYSTEM_MODELS_LABEL } from "../navigation.js";
import { RowActions, RowLink, rowOpen } from "../components/LibRows.jsx";
import Loading from "../components/ui/Loading.jsx";
import { Checkbox } from "../components/ui/Controls.jsx";
import SectionToolbar, { ListFilter } from "../components/SectionToolbar.jsx";
import LoadFailed from "../components/LoadFailed.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import { ProLink } from "../components/ui/ProPrompt.jsx";
import Reason from "../components/ui/Reason.jsx";

const MAX_COMPARE = 6;
const PURPOSE = "Availability simulations from the app and your connectors.";

// Simulation run history (#112): the user's availability simulations, newest
// first, from the app or any MCP connector — filter by diagram, open one, or
// tick a few finished ones to compare.
export default function RbdRuns() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const rbdId = params.get("rbd") || "";
  const [data, setData] = useState(null);
  const [diagrams, setDiagrams] = useState([]);
  const [error, setError] = useState(null);
  const [picked, setPicked] = useState([]);

  const load = useCallback(() => {
    setError(null);
    setData(null);
    listRbdRuns({ rbdId: rbdId || null })
      .then(setData)
      .catch((err) => setError(err.message));
  }, [rbdId]);

  useEffect(load, [load]);
  useEffect(() => {
    listRbdRunDiagrams().then((d) => setDiagrams(d.diagrams || [])).catch(() => {});
  }, []);
  // A run still going: look again in a few seconds.
  const active = (data?.runs || []).some((r) => r.status === "queued" || r.status === "running");
  useEffect(() => {
    if (!active) return undefined;
    const t = setTimeout(() => listRbdRuns({ rbdId: rbdId || null }).then(setData).catch(() => {}), 4000);
    return () => clearTimeout(t);
  }, [active, data, rbdId]);

  const runs = data?.runs || [];
  const kept = keptLine(data);
  const diagram = diagrams.find((d) => d.rbd_id === rbdId);
  const toggle = (id) =>
    setPicked((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id].slice(-MAX_COMPARE)));
  const compare = () => navigate(`/systems/runs/compare?ids=${picked.join(",")}`);
  // Secondary: it acts on the ticked rows, so it isn't the page's next step.
  const compareButton = (
    <>
      {picked.length < 2 && <Reason>Tick two or more finished runs</Reason>}
      <button type="button" className="secondary" disabled={picked.length < 2} onClick={compare}>
        Compare{picked.length >= 2 ? ` ${picked.length} runs` : ""}
      </button>
    </>
  );

  return (
    <div className="app rbd-runs">
      {/* A list page: the section header every list uses. Filtered to one
          diagram, the header keeps its breadcrumb back to that diagram. */}
      {rbdId ? (
        <PageHeader
          crumbs={[{ label: SYSTEM_MODELS_LABEL, to: RBDS_PATH }, { label: diagram?.name || "Diagram", to: `/systems/b/${rbdId}` }]}
          title="Simulation runs"
          meta={PURPOSE}
          actions={compareButton}
        />
      ) : (
        <SectionHeader section="systems" title="Simulation runs" purpose={PURPOSE} actions={compareButton} />
      )}

      {error && <LoadFailed what="Couldn't load the simulation runs." error={error} onRetry={load} />}

      <SectionToolbar count={data ? `${runs.length}${data.more ? "+" : ""} run${runs.length === 1 ? "" : "s"}` : null}>
        <ListFilter
          label="Diagram"
          value={rbdId}
          onChange={(v) => {
            setPicked([]);
            setParams(v ? { rbd: v } : {});
          }}
          options={[
            { value: "", label: "All diagrams" },
            ...diagrams.map((d) => ({ value: d.rbd_id, label: d.name })),
            ...(rbdId && !diagram ? [{ value: rbdId, label: "This diagram" }] : []),
          ]}
        />
      </SectionToolbar>

      {data === null && !error ? (
        <Loading card />
      ) : runs.length === 0 && !error ? (
        <EmptyState level={2} title="No simulation runs yet"
                    body="Run a simulation from a repairable diagram’s Calculator tab to see it here."
                    action={rbdId && <Link to={`/systems/b/${rbdId}`}>Open the diagram</Link>} />
      ) : (
        <div className="lib list-rows">
          <table className="table">
            <thead>
              <tr>
                <th className="rbd-runs-pick"><span className="sr-only">Compare</span></th>
                <th>When</th>
                {!rbdId && <th>Diagram</th>}
                <th>Availability over the window</th>
                <th className="lib-opt">Method</th>
                <th className="lib-opt">Runtime</th>
                <th className="lib-opt">Ran by</th>
                <th className="lib-opt">Kept until</th>
                <th><span className="sr-only">Status</span></th>
                <th><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => {
                const a = availabilityText(r.availability);
                const chip = statusChip(r.status);
                return (
                  <tr key={r.run_id} className="is-clickable" onClick={rowOpen(navigate, `/systems/runs/${r.run_id}`)}>
                    <td className="rbd-runs-pick lib-pick" onClick={(e) => e.stopPropagation()}>
                      <Checkbox
                        aria-label="Compare this run"
                        disabled={r.status !== "done"}
                        checked={picked.includes(r.run_id)}
                        onChange={() => toggle(r.run_id)}
                      />
                    </td>
                    <td title={r.created_at ? formatDateTime(r.created_at) : ""}>
                      <RowLink to={`/systems/runs/${r.run_id}`} aria-label={`Open the run from ${relativeTime(r.created_at)}`}>{relativeTime(r.created_at)}</RowLink>
                    </td>
                    {!rbdId && <td className="rbd-runs-name">{r.rbd_name || "Unsaved diagram"}</td>}
                    <td className="lib-n">
                      {a.value}
                      {a.interval && <span className="rbd-runs-ci text-muted sm"> {a.interval}</span>}
                    </td>
                    <td className="lib-opt">{r.method.label}</td>
                    <td className="lib-opt lib-n">{runtimeText(r.runtime_s)}</td>
                    <td className="lib-opt">
                      {byText(r)}
                      <span className="text-muted sm"> · {viaText(r)}</span>
                    </td>
                    <td className="lib-opt">{r.kept_until ? formatDate(r.kept_until) : "—"}</td>
                    <td className="rbd-runs-status">
                      {r.status !== "done" && <Chip tone={chip.tone}>{chip.label}</Chip>}
                    </td>
                    <RowActions name={`the run from ${relativeTime(r.created_at)}`} to={`/systems/runs/${r.run_id}`}
                                actions={[r.rbd_id && { id: "diagram", label: "Open the diagram", onSelect: () => navigate(`/systems/b/${r.rbd_id}`) }]} />
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* How long runs are kept: 7 days free, 90 on Pro (#282). */}
      {kept && (
        <p className="rbd-runs-kept text-muted sm">
          {kept.text}
          {kept.upgrade && <>{" "}<ProLink /></>}
        </p>
      )}
    </div>
  );
}
