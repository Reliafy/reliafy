import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import ErrorBoundary from "../components/ErrorBoundary.jsx";
import ModelNotFound, { ModelDrawFailed } from "../components/ModelNotFound.jsx";
import ResultView from "../components/ResultView.jsx";
import EditFitPane from "../components/EditFitPane.jsx";
import usePhone from "../usePhone.js";
import { ParamsModal } from "../components/ModelTable.jsx";
import { enteredOfModel } from "../explorerModels.js";
import { AddToLibraryDialog } from "../components/LibraryParts.jsx";
import ProTag from "../components/ProTag.jsx";
import { usePageGuide } from "../components/HelpButton.jsx";
import { lifeModelGuide } from "../guideFilter.js";
import FromLibrary from "../components/FromLibrary.jsx";
import { ShareButton } from "../components/ShareDialog.jsx";
import { compareModel, getModel, deleteModel, downloadModelPython, renameModel } from "../api.js";
import DownloadPythonItem from "../components/model/DownloadPythonItem.jsx";
import { relativeTime } from "../instrument.js";
import Chip from "../components/ui/Chip.jsx";
import SameItemsNote from "../components/SameItemsNote.jsx";
import ModelFrame from "../components/model/ModelFrame.jsx";
import useTabParam from "../components/model/useTabParam.js";
import { itemName } from "../components/LibRows.jsx";
import ModelNextSteps from "../components/ModelNextSteps.jsx";
import { rememberModel } from "../modelNext.js";
import { otherModelPage } from "../modelRoute.js";
import { answerParts, modelTabs } from "../modelFrame.js";
import { useAskText, useConfirm } from "../components/ConfirmProvider.jsx";
import { changedText, deleteOrRemoveConfirm, renamePrompt } from "../confirm.js";
import { keptInIssues } from "../issuesHolding.js";
import { PageTitle } from "../components/usePageTitle.js";
import LoadFailed from "../components/LoadFailed.jsx";
import ModelSetsInterval from "../components/ModelSetsInterval.jsx";
import ModelUsedIn from "../components/ModelUsedIn.jsx";
import Loading from "../components/ui/Loading.jsx";
import AdjustModelPanel from "../components/AdjustModelPanel.jsx";
import { askedTimes } from "../calcMemory.js";
import { adjustableWhy, adjustedLine } from "../modelAdjust.js";
import Callout from "../components/ui/Callout.jsx";
import Card from "../components/ui/Card.jsx";

const CRUMBS = [{ label: "Models", to: "/models" }, { label: "Non-repairable", to: "/models/life" }];

// Reopen a saved model by id and render its cached results in the model
// frame: the header (its name, the answer line, Use this model, Share and the
// ⋯ menu), then its tabs.
export default function ModelPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [model, setModel] = useState(null);
  const [error, setError] = useState(null);
  usePageGuide(model?.results ? lifeModelGuide(model.results) : null); // the top bar's "?"
  // Not on this list (404): ModelNotFound looks in the others.
  const [missing, setMissing] = useState(false);
  // Edit fit opens as a pane beside the model's tabs (a sheet on a phone), not a dialog.
  const [editing, setEditing] = useState(false);
  const phone = usePhone();
  const [editingParams, setEditingParams] = useState(false);
  const [adding, setAdding] = useState(false);
  const [tab, setTab] = useTabParam();
  // Adjust for conditions… opens in the page's body (?adjust=1, so a reload keeps it), not a modal.
  const [query, setQuery] = useSearchParams();
  const adjustOpen = query.get("adjust") === "1";
  const savedNote = useLocation().state?.note || null; // "Saved Pump (×1.5 hazard). Pump is unchanged."
  const setAdjust = (on) => setQuery((q) => { if (on) q.set("adjust", "1"); else q.delete("adjust"); return q; });
  const [loadError, setLoadError] = useState(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    setModel(null);
    setError(null);
    setLoadError(null);
    setMissing(false);
    setEditing(false);
    getModel(id)
      .then((m) => {
        // A condition and life model is stored with these: open its own page.
        const page = otherModelPage(m);
        if (page) return navigate(page.to, { replace: true });
        setModel(m);
        // The Strategy tools start on the model used last (#294).
        rememberModel(m.id);
      })
      .catch((err) => (err.status === 404 ? setMissing(true) : setLoadError(err)));
  }, [id, navigate, attempt]);

  const confirm = useConfirm();
  const askText = useAskText();
  const onRename = async () => {
    const name = changedText(await askText(renamePrompt({ kind: "model", name: model.name })), model.name);
    if (!name) return;
    try {
      const renamed = await renameModel(id, name);
      setModel((m) => ({ ...m, name: renamed?.name || name }));
    } catch (e) { setError(e.message); }
  };
  const onDelete = async () => {
    if (!(await confirm(deleteOrRemoveConfirm(model, "model", { name: itemName(model), also: keptInIssues("models", id) })))) return;
    await deleteModel(id);
    navigate("/models/life");
  };

  // A competing-risks fit (#177) is refitted from the wizard, not edited here.
  // One adjusted for conditions is another model's fit with a factor on it: refit the original instead.
  const canEdit = model && !model.read_only && model.dataset_id && model.kind !== "competing_risks" && !model.spec?.adjusted;
  const canAdjust = !!model && adjustableWhy(model) == null;
  const adjusted = adjustedLine(model?.results);
  // Any model can be added to a library of the user's (a copy of it now), whatever its kind: fitted,
  // from parameters, from a handbook or a prior. Never added automatically.
  const canAddToLibrary = !!model;
  // A model saved from parameters alone: its numbers can be changed in place (same id, so every
  // RBD block, position and library "Update from the original" takes them).
  const entered = enteredOfModel(model);
  const results = model?.results;
  const split = results?.split || null;
  const title = model ? itemName(model) : "Model";
  const badges = model?.is_sample && <Chip>Sample</Chip>;
  // A refit redraws the page with the updated model straight away (no reload); the pane stays open.
  const editPane = editing && canEdit && (
    <EditFitPane model={model} phone={phone} onClose={() => setEditing(false)} onUpdated={setModel} />
  );

  const tabs = results ? modelTabs(results) || [] : [];
  return (
    <ModelFrame
      className="model-page"
      crumbs={CRUMBS}
      title={title}
      badges={badges}
      answer={results ? answerParts(results, { split, saved: `saved ${relativeTime(model.created_at)}` }) : null}
      primary={model && <ModelNextSteps result={results} modelId={model.id} variant="primary" />}
      actions={model && (
        <ShareButton collection="models" artifactId={model.id} name={model.name} readOnly={model.read_only} />
      )}
      id={model?.id}
      menu={model && (
        <>
          <DownloadPythonItem download={() => downloadModelPython("life", model.id, askedTimes(model.id, results?.unit))} onError={setError} />
          {!model.read_only && <button className="ovm-item" onClick={onRename}>Rename…</button>}
          {canEdit && <button className="ovm-item" onClick={() => setEditing(true)}>Edit fit</button>}
          {canEdit && (
            <button className="ovm-item" title="A second model of the same data; this one stays as it is"
                    onClick={() => navigate(`/models/new?dataset=${encodeURIComponent(model.dataset_id)}`)}>Fit another model</button>
          )}
          {entered && <button className="ovm-item" onClick={() => setEditingParams(true)}>Edit parameters</button>}
          {canAdjust && <button className="ovm-item" onClick={() => setAdjust(true)}>Adjust for conditions…</button>}
          {canAddToLibrary && <button className="ovm-item" onClick={() => setAdding(true)}>Add to library… <ProTag /></button>}
          <button className="ovm-item danger" onClick={onDelete}>
            {model.read_only ? "Remove from my view" : "Delete"}
          </button>
        </>
      )}
      notice={(
        <>
          {model && <SameItemsNote datasetId={model.dataset_id} after />}
          {model && <ModelSetsInterval modelId={model.id} />}
          {model && <ModelUsedIn modelId={model.id} />}
          {model?.from_library && <FromLibrary from={model.from_library} className="mf-notice" />}
          {savedNote && <p className="mf-notice adj-from" role="status">{savedNote}</p>}
          {adjusted && (
            <p className="mf-notice adj-from">
              Adjusted for conditions from <Link to={`/models/m/${adjusted.from}`}>{adjusted.name}</Link>:
              {" "}{adjusted.how}, the same shape.{adjusted.reason ? ` ${adjusted.reason}.` : ""}
            </p>
          )}
          {error && <Callout tone="danger">{error}</Callout>}
        </>
      )}
    >
      {model && adjustOpen && canAdjust ? (
        <Card className="mf-card mf-body mf-single">
          <section className="adj-page" aria-labelledby="adj-title">
            <h2 id="adj-title" className="card-title">Adjust for conditions</h2>
            <AdjustModelPanel model={model} onCancel={() => setAdjust(false)}
                              onSaved={(doc, text) => navigate(`/models/m/${doc.id}`, { state: { note: text } })} />
          </section>
        </Card>
      ) : model ? (
        <div className={"mf-split" + (editPane && !phone ? " has-pane" : "")}>
          <div className="mf-split-main">
            {/* A model this page can't draw shows a card here, not the whole-app error page. */}
            <ErrorBoundary key={model.id} fallback={<ModelDrawFailed />}>
              <ResultView
                result={results}
                modelId={model.id}
                name={model.name}
                split={split}
                datasetId={model.dataset_id || null}
                compare={["distribution", "flexible"].includes(model.kind) && model.dataset_id ? () => compareModel(model.id) : null}
                tab={tab}
                onTab={(t) => setTab(t, tabs[0]?.id)}
              />
            </ErrorBoundary>
          </div>
          {editPane}
        </div>
      ) : missing ? <ModelNotFound id={id} kind="life" />
        : loadError ? <LoadFailed what="Couldn't open this model." error={loadError} to="/models" label="See all your models"
                                  onRetry={() => setAttempt((n) => n + 1)} />
        : !error && <div className="mf-body mf-single"><Loading /></div>}
      {editingParams && entered && (
        <ParamsModal
          link={{ model_id: model.id, model: { name: model.name, entered } }}
          onClose={() => setEditingParams(false)}
          onDone={async () => {
            setEditingParams(false);
            try { setModel(await getModel(model.id)); } catch (e) { setError(e.message); }
          }}
        />
      )}
      {adding && model && <AddToLibraryDialog modelId={model.id} modelName={itemName(model)} collection="models" onClose={() => setAdding(false)} />}
      <PageTitle name={model && itemName(model)} />
    </ModelFrame>
  );
}
