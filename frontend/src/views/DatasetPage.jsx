import { useEffect, useRef, useState } from "react";
import { AddedToLibrary } from "../components/DatasetSplit.jsx";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import LoadFailed from "../components/LoadFailed.jsx";
import { getDataset, getDatasetRows, deleteDataset, downloadDatasetCsv, pasteDataset, removeMeasurements, renameDataset, splitDataset } from "../api.js";
import { csvWithoutRepeats } from "../readingChecks.js";
import { datasetPath } from "../navigation.js";
import PreviewTable from "../components/PreviewTable.jsx";
import DatasetAllRows from "../components/DatasetAllRows.jsx";
import DatasetAsText, { AS_TEXT_MAX_ROWS } from "../components/DatasetAsText.jsx";
import CompareGroups from "../components/CompareGroups.jsx";
import { ShareButton } from "../components/ShareDialog.jsx";
import { DatasetPartModal } from "../components/DatasetPartInput.jsx";
import Tabs from "../components/ui/Tabs.jsx";
import { distColor, relativeTime } from "../instrument.js";
import Chip from "../components/ui/Chip.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import { itemName } from "../components/LibRows.jsx";
import { COMPARE_PARAMS } from "../compareMemory.js";
import { columnTypeLabel, nameSaysDistribution } from "../datasetGuess.js";
import { datasetActions, datasetMeta, datasetParts, splitText } from "../datasetFit.js";
import "../components/Datasets.css";
import Panel from "../components/Panel.jsx";
import { useAskText, useConfirm } from "../components/ConfirmProvider.jsx";
import { deleteOrRemoveConfirm, renamePrompt } from "../confirm.js";
import { keptInIssues } from "../issuesHolding.js";
import { PageTitle } from "../components/usePageTitle.js";
import { AddToLibraryDialog } from "../components/LibraryParts.jsx";
import ProTag from "../components/ProTag.jsx";
import FromLibrary from "../components/FromLibrary.jsx";
import { datasetModelsForLibrary } from "../libraries.js";
import ReadingSummary, { ReadingChange } from "../components/ReadingSummary.jsx";
import { useDatasetReading } from "../useDatasetReading.js";
import LifetimesView from "../components/LifetimesView.jsx";
import { formatCount } from "../format.js";
import { unitsNamed } from "../components/unitText.js";
import Callout from "../components/ui/Callout.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Loading from "../components/ui/Loading.jsx";

import Card from "../components/ui/Card.jsx";
// Where each kind of model fitted to a dataset opens.
const MODEL_PATH = {
  alt_models: "/models/alt/",
  recurrent_models: "/models/recurrent/",
  degradation_models: "/models/degradation/",
};
const KIND_LABEL = { "ALT model": "ALT", "recurrent model": "Repairable", "degradation model": "Degradation" };

const PART_TABS = [
  { id: "life", label: "Life data", title: "One row per unit: its age at failure or now, and whether it failed" },
  { id: "measurements", label: "Measurements", title: "Readings taken on the units at ages: unit, age, value" },
];

// Detail view for one dataset: its two parts as tabs (the life data, and the
// measurements: readings on the same units), each a preview of the rows
// with every column's type under its name, and the models fitted from it.
export default function DatasetPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const [ds, setDs] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(null); // "split" | "remove" | "csv"
  const [partModal, setPartModal] = useState(null); // { part, replacing }
  const [keepOne, setKeepOne] = useState(false);
  const [adding, setAdding] = useState(false);
  // "Show all rows": the table's every row, a window at a time, instead of the short preview.
  const [allRows, setAllRows] = useState(false);
  // "Show as text": the life data in SurPyval's notation, to copy out (small datasets).
  const [asText, setAsText] = useState(false);
  // Creating a dataset whose data you already had opens that one: say so,
  // and offer the name you just typed (location state from the New flow).
  const [reused, setReused] = useState(() => (location.state?.reused ? location.state : null));
  // New dataset's "Also add to library": which library it went into (this visit only).
  const [addedTo] = useState(() => location.state?.library || null);
  // A new dataset whose exact rows you already had under another name or reading: say which.
  const [sameRows] = useState(() => location.state?.sameRows || null);
  // ?compare=<column> opens "Compare groups" split by that column (the MCP
  // analyse compare_groups action links here); ?part= picks the tab.
  const [params, setParams] = useSearchParams();
  const compareBy = params.get("compare");
  const comparing = compareBy !== null;
  const compareOpen = useRef(comparing); // an answer that arrives after Close doesn't open it again
  compareOpen.current = comparing;
  // A dataset of readings alone opens on them, not on the life data it hasn't got.
  const firstPart = datasetParts(ds).readingsOnly ? "measurements" : "life";
  const part = ["life", "measurements"].includes(params.get("part")) ? params.get("part") : firstPart;
  const setAll = (values) => {
    const next = new URLSearchParams(window.location.search); // as it is now: a comparison can finish after a tab changed
    for (const [key, value] of Object.entries(values)) {
      if (value == null) next.delete(key);
      else next.set(key, value);
    }
    setParams(next, { replace: true });
  };
  const setParam = (key, value) => setAll({ [key]: value });
  // The comparison's own settings are in the address too (compareMemory.js), and go with it.
  const setComparing = (on) => setAll({ ...Object.fromEntries(COMPARE_PARAMS.map((k) => [k, null])), compare: on ? "" : null });
  const setPart = (p) => { setAllRows(false); setAsText(false); setParam("part", p === firstPart ? null : p); };

  // How the columns are read, with Change: kept with the dataset for later fits.
  const rd = useDatasetReading(ds);
  // Rows that repeat an earlier row exactly (NEW-J14): a copy of the dataset without them, saved
  // under a new name with the same reading, and opened. The dataset itself stays as it is.
  const [copyError, setCopyError] = useState(null);
  const leaveOutRepeats = async () => {
    setCopyError(null);
    try {
      let columns = [];
      const rows = [];
      for (let offset = 0; ; offset += 1000) {
        const page = await getDatasetRows(ds.id, { offset, limit: 1000 });
        columns = page.columns;
        rows.push(...page.rows);
        if (!page.rows.length || rows.length >= page.n_rows) break;
      }
      const { text } = csvWithoutRepeats(columns, rows);
      const made = await pasteDataset(`${itemName(ds)} (without repeated rows)`, text, false, ds.reading || null);
      navigate(datasetPath(made.id));
    } catch (e) {
      setCopyError(e.message);
    }
  };
  const reload = () => getDataset(id).then(setDs).catch((e) => setError(e.message));

  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    setDs(null);
    setError(null);
    getDataset(id).then(setDs).catch((e) => setError(e.message));
  }, [id, attempt]);

  // The notice is for this visit only, not a reload.
  useEffect(() => {
    if (location.state?.reused || location.state?.library || location.state?.sameRows) window.history.replaceState({}, "");
  }, [location.state]);

  const confirm = useConfirm();
  const askText = useAskText();
  const onDelete = async () => {
    if (!(await confirm(deleteOrRemoveConfirm(ds, "dataset", { name: itemName(ds), also: keptInIssues("datasets", id) })))) return;
    try {
      await deleteDataset(id);
      navigate("/data");
    } catch (e) {
      setError(e.message);
    }
  };

  const rename = async (name) => {
    if (!name || !name.trim() || name.trim() === ds.name) return;
    try {
      const updated = await renameDataset(id, name.trim());
      setDs((d) => ({ ...d, name: updated.name }));
      setReused(null);
    } catch (e) {
      setError(e.message);
    }
  };
  const onRename = async () => rename(await askText(renamePrompt({ kind: "dataset", name: ds.name })));

  const onSplit = async () => {
    setBusy("split"); setError(null);
    try {
      setDs(await splitDataset(id));
      setPart("measurements");
    } catch (e) { setError(e.message); } finally { setBusy(null); }
  };
  const onRemoveMeasurements = async () => {
    if (!(await confirm({
      title: "Remove the measurements?",
      body: "The readings come off this dataset; its life data stays. A model fitted to the readings keeps it from happening.",
      confirmLabel: "Remove measurements", destructive: true,
    }))) return;
    setBusy("remove"); setError(null);
    try { setDs(await removeMeasurements(id)); setPart("life"); }
    catch (e) { setError(e.message); } finally { setBusy(null); }
  };

  const onDownloadCsv = async () => {
    setBusy("csv"); setError(null);
    try { await downloadDatasetCsv(id, part, itemName(ds)); }
    catch (e) { setError(e.message); } finally { setBusy(null); }
  };
  const parts = datasetParts(ds);
  const { primary: fit, secondary: alsoFit } = ds ? datasetActions(ds, parts) : {};
  // Compare treats each row as a unit, so it's not offered for unit histories
  // (a ?compare= link still opens it, with a warning).
  const canCompare = ds && parts.life && ds.n_columns >= 2 && !ds.profile?.repeated_units;
  const offerName = reused?.name && ds && !ds.read_only && reused.name !== ds.name ? reused.name : null;
  const nModels = ds ? ds.models.length + (ds.other_models || []).length : 0;
  const writable = ds && !ds.read_only;
  const split = ds && writable && !keepOne && ds.profile?.split;
  const shown = parts[part];
  // A column's first value: dates are stored as text, and the preview calls them dates.
  const sampleOf = (table, c) => table.preview.map((r) => r[table.columns.indexOf(c)]).find((v) => v != null && v !== "");
  const types = shown ? Object.fromEntries(Object.entries(shown.types).map(([c, t]) => [c, columnTypeLabel({ dtype: t, sample: sampleOf(shown, c) })])) : {};
  const modelPath = (m) => (m.kind === "joint" ? `/models/joint/${m.id}` : `/models/m/${m.id}`);

  return (
    <div className="app">
      <PageTitle name={ds && itemName(ds)} />
      {adding && ds && (
        <AddToLibraryDialog datasetId={ds.id} datasetName={itemName(ds)} models={datasetModelsForLibrary(ds)}
                            onClose={() => setAdding(false)} />
      )}
      <PageHeader
        crumbs={[{ label: "Data", to: "/data" }]}
        title={ds ? itemName(ds) : "Dataset"}
        badges={ds && (ds.is_sample || ds.tags?.length > 0) && (
          // The Data list's tags, so the page says what kind of data this is.
          <>
            {ds.is_sample && <Chip>Sample</Chip>}
            {(ds.tags || []).map((t) => <Chip key={t}>{t}</Chip>)}
          </>
        )}
        meta={ds && (
          // The list's count ("20 bearings · 14 failed", with the readings when they're all it has) and time unit first.
          [ds.summary, ds.time_unit && unitsNamed(ds.time_unit), !(ds.summary && parts.readingsOnly) && datasetMeta(ds),
            !ds.is_sample && `added ${relativeTime(ds.created_at)}`].filter(Boolean).join(" · ")
        )}
        primary={fit && (
          // While comparing, Compare is the view's next step.
          <button className={"ds-fit-action" + (comparing ? " secondary" : "")} onClick={() => navigate(fit.to)}>
            {fit.label}
          </button>
        )}
        actions={ds && (
          <>
            {alsoFit && <button className="secondary ds-fit-action" onClick={() => navigate(alsoFit.to)}>{alsoFit.label}</button>}
            {canCompare && !comparing && (
              <button className="secondary" onClick={() => setComparing(true)}>Compare groups</button>
            )}
            {/* Out of the ⋯ menu: keeping data (and its fit) for the next project is a common step. */}
            <button className="secondary" onClick={() => setAdding(true)}>Add to library… <ProTag /></button>
          </>
        )}
        id={ds?.id}
        menu={ds && (
          <>
            {!ds.read_only && <button className="ovm-item" onClick={onRename}>Rename…</button>}
            {writable && !parts.readingsOnly && (
              <button className="ovm-item" onClick={() => setPartModal({ part: "measurements", replacing: !!parts.measurements })}>
                {parts.measurements ? "Replace measurements" : "Add measurements"}
              </button>
            )}
            {writable && parts.measurements && !parts.readingsOnly && (
              <button className="ovm-item" onClick={onRemoveMeasurements} disabled={busy === "remove"}>Remove measurements</button>
            )}
            {writable && parts.readingsOnly && (
              <button className="ovm-item" onClick={() => setPartModal({ part: "life", replacing: false })}>Add life data</button>
            )}
            <button className="ovm-item" onClick={onDownloadCsv} disabled={busy === "csv"}
                    title="Every row of the table on show, as saved">
              {busy === "csv" ? "Preparing…" : parts.life && parts.measurements && part === "measurements"
                ? "Download measurements CSV" : "Download CSV"}
            </button>
            <ShareButton
              collection="datasets"
              artifactId={ds.id}
              name={ds.name}
              readOnly={ds.read_only}
              notice={comparing ? "This shares the dataset, with every row in it. The comparison isn't included: download its CSV, or put its figures in a report's text." : null}
              className="ovm-item"
            />
            <button className="ovm-item danger" onClick={onDelete}>
              {ds.read_only ? "Remove from my view" : "Delete"}
            </button>
          </>
        )}
      >
        {ds?.from_library && <FromLibrary from={ds.from_library} />}
        {addedTo && <AddedToLibrary library={addedTo} />}
        {reused && ds && (
          <p className="ds-reused" role="status">
            You already had this data with this name and reading, so it opened here.
            {offerName && (
              <button className="link" onClick={() => rename(offerName)}>Rename it “{offerName}”</button>
            )}
          </p>
        )}
        {sameRows && ds && sameRows.id !== ds.id && (
          <p className="ds-reused" role="status">
            You already have these rows as <Link to={`/data/${sameRows.id}`}>“{sameRows.name}”</Link>. This is a new
            dataset, saved with the name and reading you just chose.
          </p>
        )}
      </PageHeader>

      {error && (ds ? <Callout tone="danger">{error}</Callout>
        : <LoadFailed onRetry={() => setAttempt((n) => n + 1)} error={error} to="/data" label="See all your data" />)}

      {/* A file of 100,000 rows takes a few seconds to open: the page says it's on its way. */}
      {!ds && !error && <Loading card label="Opening the dataset…" />}

      {ds && (
        <>
          {comparing && (
            <CompareGroups dataset={ds} splitBy={compareBy || null} onCompared={(p) => compareOpen.current && setAll(p)} onClose={() => setComparing(false)} />
          )}

          {split && (
            <Card className="note stack gap-3" role="status">
              <p className="m-0">{splitText(split)}</p>
              <div className="actions items-stretch">
                <button type="button" onClick={onSplit} disabled={!!busy}>{busy === "split" ? "Splitting…" : "Split it"}</button>
                <button type="button" className="secondary" onClick={() => setKeepOne(true)} disabled={!!busy}>Keep as one table</button>
              </div>
            </Card>
          )}

          <div className="ds-grid">
            <div className="ds-main">
              <Tabs tabs={PART_TABS} value={part} onChange={setPart} label="Parts of the dataset" className="ds-tabs" idPrefix="ds" />
              <div id="ds-panel" role="tabpanel" aria-labelledby={`ds-tab-${part}`}>
                {part === "life" && parts.life && rd.reading && (
                  <div className="ds-reading">
                    {!rd.editing && (
                      <ReadingSummary name={itemName(ds)} reading={rd.reading} source={rd.source} kind={rd.kind}
                                      onChange={writable && !ds.is_sample ? rd.startChange : undefined}
                                      onConfirm={writable && !ds.is_sample ? async () => { if (await rd.confirm()) reload(); } : undefined}
                                      confirming={rd.saving} readOnly={!writable || ds.is_sample} />
                    )}
                    {writable && !ds.is_sample && <ReadingChange name={itemName(ds)} rd={rd} fit={false} onDone={reload} />}
                  </div>
                )}
                {part === "life" && parts.life && rd.reading && (
                  /* One line per unit, read the way a fit reads it; while the
                     reading is being changed, drawn with the change. */
                  <LifetimesView datasetId={ds.id} name={itemName(ds)} draft={rd.editing ? rd.draft : null}
                                 version={JSON.stringify(ds.reading || null)}
                                 onLeaveOutRepeats={leaveOutRepeats}
                                 onChange={writable && !ds.is_sample ? () => {
                                   rd.startChange();
                                   document.querySelector(".ds-reading")?.scrollIntoView?.({ block: "start", behavior: "smooth" });
                                 } : undefined} />
                )}
                {copyError && <Callout tone="danger">{copyError}</Callout>}
                {shown ? (
                  <>
                    <div className="ds-section-h">
                      {shown.preview.length < shown.n_rows && !allRows
                        ? `Preview · first ${shown.preview.length} of ${formatCount(shown.n_rows)} rows · ${shown.n_columns} column${shown.n_columns === 1 ? "" : "s"}`
                        : `${formatCount(shown.n_rows)} row${shown.n_rows === 1 ? "" : "s"} · ${shown.n_columns} column${shown.n_columns === 1 ? "" : "s"}`}
                      {part === "measurements" && parts.readingsOnly && " · readings alone"}
                      {part === "life" && parts.combined && " · readings in the same table"}
                    </div>
                    {allRows && shown.preview.length < shown.n_rows ? (
                      <DatasetAllRows key={`${ds.id}-${part}`} datasetId={ds.id} part={part} nRows={shown.n_rows}
                                      types={types} onClose={() => setAllRows(false)} />
                    ) : (
                      <>
                        <PreviewTable columns={shown.columns} rows={shown.preview} types={types} className="ds-preview" />
                        <div className="ds-preview-actions">
                          {shown.preview.length < shown.n_rows && (
                            <button type="button" className="secondary ds-allrows-open" onClick={() => setAllRows(true)}>
                              Show all {formatCount(shown.n_rows)} rows
                            </button>
                          )}
                          {part === "life" && shown.n_rows <= AS_TEXT_MAX_ROWS && !asText && (
                            <button type="button" className="secondary" onClick={() => setAsText(true)}
                                    title="The lives as text (120, 310, 1000+), to copy into an email, a report or Type it in">
                              Show as text
                            </button>
                          )}
                        </div>
                        {asText && part === "life" && (
                          <DatasetAsText key={`${ds.id}-${rd.reading ? JSON.stringify(rd.reading) : ""}`}
                                         datasetId={ds.id} onClose={() => setAsText(false)} />
                        )}
                      </>
                    )}
                  </>
                ) : part === "measurements" && parts.combined ? (
                  <EmptyState title="The readings are in the one table"
                              body="They sit with the life data: a reading on every row, each unit's outcome on one of its rows. Split the table to keep them here as the dataset's own measurements."
                              action={writable && <button type="button" onClick={onSplit} disabled={!!busy}>{busy === "split" ? "Splitting…" : "Split the table"}</button>}
                              none={writable ? null : "This dataset is read-only; a condition and life model reads the table as it is."} />
                ) : part === "measurements" ? (
                  <EmptyState title="No measurements yet"
                              actions={writable ? [{ id: "add-measurements", label: "Add measurements", primary: true, onSelect: () => setPartModal({ part: "measurements", replacing: false }) }] : []}
                              none={writable ? null : "This dataset is read-only, so none can be added here."}
                              body={<>
                      Readings taken on these units over time (vibration, wear, oil
                      debris) go here: one row per reading, with the unit's id, its age when read and the value. With them,
                      a <Link to="/guides/condition-based-risk">condition and life model</Link> gives each running unit its
                      own risk.
                    </>} />
                ) : (
                  <EmptyState title="No life data yet"
                              actions={writable ? [{ id: "add-life", label: "Add life data", primary: true, onSelect: () => setPartModal({ part: "life", replacing: false }) }] : []}
                              none={writable ? null : "This dataset is read-only, so none can be added here."}
                              body={<>
                      This dataset holds readings alone. Add one row per unit (its id, its age
                      at failure or now, and whether it failed) and the readings become its measurements, ready for a{" "}
                      <Link to="/guides/condition-based-risk">condition and life model</Link>.
                    </>} />
                )}
              </div>
            </div>

            {/* The side column: a compact inline Panel, one row per model fitted on this data. */}
            <aside className="ds-aside">
              <Panel mode="inline" compact className="ds-models" title="Models from this dataset" headingLevel={2}>
                {nModels === 0 ? (
                  <EmptyState inline as="div" className="ds-aside-note">No models fitted yet.</EmptyState>
                ) : (
                  <>
                    {ds.models.map((m) => (
                      <button
                        key={m.id}
                        className="plain ds-model-row"
                        onClick={() => navigate(modelPath(m))}
                      >
                        <span className="ds-model-name" title={itemName(m)}>{itemName(m)}</span>
                        {m.kind === "joint" ? (
                          <Chip>Condition and life</Chip>
                        ) : (!nameSaysDistribution(itemName(m), m.distribution) || m.kind === "regression") && (
                          /* The distribution, unless the name already says it. */
                          <Chip dot={distColor(m.distribution)}>
                            {String(m.distribution || "").replace(/\s*\(.*$/, "").replace(/\s+PH$/, "")}
                            {m.kind === "regression" && " · PH"}
                          </Chip>
                        )}
                      </button>
                    ))}
                    {(ds.other_models || []).map((m) => (
                      <button
                        key={m.id}
                        className="plain ds-model-row"
                        onClick={() => navigate(`${MODEL_PATH[m.collection]}${m.id}`)}
                      >
                        <span className="ds-model-name" title={itemName(m)}>{itemName(m)}</span>
                        <Chip>{KIND_LABEL[m.kind] || m.kind}</Chip>
                      </button>
                    ))}
                  </>
                )}
              </Panel>
            </aside>
          </div>
        </>
      )}

      {partModal && ds && (
        <DatasetPartModal
          datasetId={ds.id}
          part={partModal.part}
          replacing={partModal.replacing}
          onClose={() => setPartModal(null)}
          onDone={(updated) => { setPartModal(null); setDs(updated); setPart(partModal.part === "life" ? "life" : "measurements"); }}
        />
      )}
    </div>
  );
}
