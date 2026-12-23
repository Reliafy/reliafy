import { Fragment, useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getLibrarySources, getLibraryUsed } from "../api.js";
import { LIBRARY_PATH, recordPath, sourcePath } from "../libraryModels.js";
import { otherWorkspaceOf } from "../libraries.js";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import { relativeTime } from "../instrument.js";
import { MODEL_COLLECTIONS, TYPE_LABEL, TYPE_FILTERS, deleteAnyModel, loadAllModels } from "../allModels.js";
import Chip from "../components/ui/Chip.jsx";
import { PlusIcon, RowActions, RowLink, itemName, rowOpen } from "../components/LibRows.jsx";
import { SectionHeader, SectionList } from "../components/SectionPage.jsx";
import { StorageCapNotice } from "../components/StorageCap.jsx";
import { useActivation } from "../components/FirstRun.jsx";
import UnsavedFitReminder from "../components/UnsavedFitReminder.jsx";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import { deleteOrRemoveConfirm } from "../confirm.js";
import { keptInIssues } from "../issuesHolding.js";
import Panel from "../components/Panel.jsx";
import "./AllModelsPage.css";
import Callout from "../components/ui/Callout.jsx";
import { CardHeader } from "../components/ui/Card.jsx";

export const MODELLING_HELP = { walkthrough: "fit", guide: "fit-your-first-model" };

// The Models section's landing page: every saved model — life data,
// recurrent, accelerated life, degradation, condition and life — in one
// list, filterable by type. Each type's own list is a child page.
export default function AllModelsPage() {
  const navigate = useNavigate();
  const [rows, setRows] = useState(null);
  const [error, setError] = useState(null);

  const [loadError, setLoadError] = useState(null);
  const load = useCallback(() => {
    setLoadError(null);
    loadAllModels().then(setRows).catch(setLoadError);
  }, []);
  useEffect(() => load(), [load]);
  useActivation(rows);

  const confirm = useConfirm();
  const onDelete = async (row) => {
    if (!(await confirm(deleteOrRemoveConfirm(row, "model", { name: itemName(row), also: keptInIssues(MODEL_COLLECTIONS[row.type], row.id) })))) return;
    try {
      await deleteAnyModel(row);
      load();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="app">
      <SectionHeader
        title="Models"
        purpose="Every model you've fitted: non-repairable, repairable, accelerated life, degradation, and condition and life."
        help={MODELLING_HELP}
        primary={<button onClick={() => navigate("/models/new")}><PlusIcon /> New model</button>}
      />

      {/* A fit left without saving, with its one-click save (#434). */}
      <UnsavedFitReminder />

      {error && <Callout tone="danger">{error}</Callout>}
      {/* The Free limit counts every saved model kind (the server's "models"). */}
      <StorageCapNotice kind="models" one="saved model" many="saved models" refreshKey={rows} />

      <SectionList
        loadError={loadError}
        onRetry={load}
        rows={rows}
        noun={["model", "models"]}
        placeholder="Search models…"
        // Searchable on name, detail, type — and the id, so an ID copied from
        // a model page (or an API response) pastes straight in.
        fields={(r) => [r.name, r.detail, TYPE_LABEL[r.type]]}
        types={TYPE_FILTERS}
        typeOf={(r) => r.type}
        help={MODELLING_HELP}
        empty={{
          title: "No saved models yet",
          body: "Fit a model to life data, repairs, an accelerated test, wear readings or condition readings, and save it to see it here.",
          action: <button onClick={() => navigate("/models/new")}><PlusIcon /> New model</button>,
        }}
        head={[
          <th key="m" style={{ width: "36%" }}>Model</th>,
          <th key="t" className="lib-opt" style={{ width: 150 }}>Type</th>,
          <th key="d">Detail</th>,
          <th key="s" className="lib-opt">Saved</th>,
          <th key="a"><span className="sr-only">Actions</span></th>,
        ]}
        render={(r) => (
          <tr key={`${r.type}-${r.id}`} className="is-clickable" onClick={rowOpen(navigate, r.to)}>
            <td>
              <div className="lib-name">
                <RowLink to={r.to}>{itemName(r)}</RowLink>
                {r.shared_by && <Chip title={`Shared by ${r.shared_by}`}>Shared</Chip>}
                {r.noMax && (
                  <Chip tone="warning" title="These data don't pin down the model: its numbers aren't estimates.">
                    No finite maximum
                  </Chip>
                )}
              </div>
            </td>
            <td className="lib-opt">{TYPE_LABEL[r.type]}</td>
            <td><Chip dot={r.color}>{r.detail}</Chip></td>
            <td className="text-muted sm lib-opt">{relativeTime(r.created_at)}</td>
            <RowActions item={r} to={r.to} onDelete={() => onDelete(r)} />
          </tr>
        )}
      />
      <LibraryList />
    </div>
  );
}

// After Yours and Samples: the data library (published rates and probabilities, each with its
// uncertainty: models to use as they are or as priors), its sources with their record counts, and
// the records used lately.
function LibraryList() {
  const { workspace, teams } = useWorkspace();
  const [sources, setSources] = useState(null);
  const [used, setUsed] = useState([]);
  useEffect(() => {
    getLibrarySources().then((d) => setSources(d.sources || []), () => setSources([]));
    getLibraryUsed().then((d) => setUsed(d.records || []), () => {});
  }, []);
  if (!sources?.length) return null;
  // Libraries are yours in each of your workspaces: one made in another says which.
  const mine = sources.filter((s) => s.mine).map((s) => ({ ...s, from: otherWorkspaceOf(s.made_in, { workspace, teams }) }));
  const groups = [["Yours", mine.filter((s) => !s.from)], ["From your other workspaces", mine.filter((s) => s.from)]];
  const published = sources.filter((s) => !s.mine);
  return (
    <Panel.Section title="Libraries" headingLevel={2} className="models-libraries" id="models-library" aside={<Link to={LIBRARY_PATH}>All libraries</Link>}>
      <p className="text-muted">Published failure rates and probabilities with their uncertainty, and libraries of your own data and models.</p>
      {mine.length > 0 && (
        <>
          {groups.filter(([, rows]) => rows.length > 0).map(([title, rows]) => (
            <Fragment key={title}>
              <CardHeader level={3} title={title} />
              <ul className="lib-list">
                {rows.map((s) => (
                  <li key={s.id}>
                    <Link to={sourcePath(s.id)}>{s.name}</Link>{" "}
                    <span className="text-muted sm">{s.records} {s.records === 1 ? "record" : "records"}{s.from ? ` · in ${s.from}` : ""}</span>
                  </li>
                ))}
              </ul>
            </Fragment>
          ))}
          <CardHeader level={3} title="Published" />
        </>
      )}
      <ul className="lib-list">
        {published.map((s) => (
          <li key={s.id}><Link to={sourcePath(s.id)}>{s.name}</Link> <span className="text-muted sm">{s.records} records</span></li>
        ))}
      </ul>
      {used.length > 0 && (
        <>
          <CardHeader level={3} title="Used lately" />
          <ul className="lib-list">
            {used.map((u) => (
              <li key={u.record_id}><Link to={recordPath(u.record_id)}>{u.label}</Link> <span className="text-muted sm">{u.source} · as <Link to={`/models/m/${u.model.id}`}>{u.model.name}</Link></span></li>
            ))}
          </ul>
        </>
      )}
    </Panel.Section>
  );
}
