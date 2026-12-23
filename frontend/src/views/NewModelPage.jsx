import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import FitFlow from "../components/FitFlow.jsx";
import ParamsPanel from "../components/ParamsPanel.jsx";
import PerDemandPanel from "../components/PerDemandPanel.jsx";
import { listDatasets } from "../api.js";
import PageHeader from "../components/ui/PageHeader.jsx";
import ChoiceTile from "../components/ui/ChoiceTile.jsx";
import { formatCount } from "../format.js";
import Loading from "../components/ui/Loading.jsx";
import { NewCapNotice } from "../components/StorageCap.jsx";

import Card from "../components/ui/Card.jsx";
// Built-in sample datasets worth putting in front of a first-time visitor,
// in display order, with a one-line hook each. Anything else flagged
// ``is_sample`` fills in if one of these is missing.
const FEATURED_SAMPLES = [
  { id: "sample-ds-bearings", blurb: "30 bench-test failure times — the textbook Weibull case" },
  { id: "sample-ds-pumps", blurb: "Field returns with units still running (right-censored)" },
  { id: "sample-ds-insulating-fluid", blurb: "Breakdown times at four voltages — a covariate" },
];
const N_SAMPLES = 3;

// Dedicated page for building a new model. First question: where does the
// model come from — data (a saved dataset, values pasted in or a file: one
// choice, the fit flow's source step), known parameters, or one of the
// built-in sample datasets. Per-demand (Binomial) is reachable from the
// parameters panel and from the fit-to-data source step.
//
// ?mode=: saved (the fit flow on the saved-data list), paste, upload (also
// "data", the older name for it), params, perdemand.
const FIT_SOURCE = { saved: "saved", paste: "paste", upload: "upload", data: "upload" };
export default function NewModelPage() {
  const navigate = useNavigate();
  const query = new URLSearchParams(useLocation().search);
  const initialMode = query.get("mode");
  // Guided first-run deep link: ?dataset=<id>&auto=1 jumps straight into the
  // fit flow pre-loaded with a dataset (used by the activation panel).
  const queryDatasetId = query.get("dataset") || null;
  const autoFit = query.get("auto") === "1";
  const [mode, setMode] = useState(
    queryDatasetId ? "saved"
    : (FIT_SOURCE[initialMode] || ["params", "perdemand"].includes(initialMode)) ? initialMode : null
  ); // null | "saved" | "paste" | "upload" | "data" | "params" | "perdemand"
  // Dataset the fit flow should open on (a sample picked here, or the deep link).
  const [datasetId, setDatasetId] = useState(queryDatasetId);
  const [samples, setSamples] = useState(null); // null: not read yet; none in a team's workspace, or hidden
  // A later link to this page with another ?dataset= (a walkthrough's start)
  // doesn't remount it: open the fit flow on that dataset.
  useEffect(() => {
    if (queryDatasetId) {
      setDatasetId(queryDatasetId);
      setMode("saved");
    }
  }, [queryDatasetId]);

  useEffect(() => {
    listDatasets()
      .then(({ datasets }) => {
        const all = datasets.filter((d) => d.is_sample);
        const featured = FEATURED_SAMPLES
          .map((f) => {
            const d = all.find((x) => x.id === f.id);
            return d ? { ...d, blurb: f.blurb } : null;
          })
          .filter(Boolean);
        const rest = all.filter((d) => !featured.some((f) => f.id === d.id));
        setSamples([...featured, ...rest].slice(0, N_SAMPLES));
      })
      .catch(() => setSamples([]));
  }, []);

  // ?then=forecast&fleet=<name> (a new forecast's "Enter its parameters"): back to that forecast with the model chosen.
  // &life=rate (its "a failure rate"): a constant failure rate's box, not a Weibull's two.
  const forFleet = query.get("then") === "forecast" ? query.get("fleet") || "" : null;
  const openModel = (model) => navigate(forFleet === null ? `/models/m/${model.id}`
    : `/forecasts?${new URLSearchParams({ new: "1", model: model.id, ...(forFleet ? { name: forFleet } : {}) })}`);

  const start = (next, dsId = null) => {
    setDatasetId(dsId);
    setMode(next);
  };

  const fitting = !!FIT_SOURCE[mode];
  const heading =
    mode === "params" ? "From parameters"
    : mode === "perdemand" ? "Per-demand"
    : fitting ? "Fit to data"
    : "New model";
  const sub =
    mode === "params" ? "Enter known parameters to build the model."
    : mode === "perdemand" ? "Reliability per demand, from a demands/failures count."
    : fitting ? "Pick the data, choose a model and fit, then review and save."
    : "Where does the model come from?";

  const limitNote = <NewCapNotice kind="models" can="make one and see its results here" />;

  return (
    <div className="app">
      <PageHeader
        crumbs={[{ label: "Models", to: "/models" }, { label: "Non-repairable", to: "/models/life" }]}
        title={heading}
        meta={sub}
      />
      {!fitting && limitNote}

      {/* First question: choose how to build the model. Three equal entry
          points — none of them needs a file. */}
      {mode === null && (
        <Card>
          <ChoiceTile label="How do you want to build the model?" columns={2} moveOnly value={null}
                      onChange={(v) => start(v)}
                      options={[
                        { value: "saved", title: "Fit to data",
                          body: "Use one of your saved datasets, paste times to failure, or upload a CSV or Excel file. "
                            + "Then map the columns, fit a distribution or regression, and check the fit." },
                        { value: "params", title: "Enter parameters",
                          body: "Already know the shape and scale — a handbook or report value, or a fit done elsewhere? "
                            + "Enter them for the reliability functions and life metrics." },
                      ]} />
          {samples?.length !== 0 && <div className="new-model-sample">
            <h3 className="new-model-sample-h">Try a sample dataset</h3>
            <p className="new-model-sample-b text-muted sm">
              Just looking? Fit one of the built-in datasets to see what a
              finished model looks like.
            </p>
            <div className="sample-picks">
              {samples === null ? (
                <Loading inline label="Loading samples…" />
              ) : (
                samples.map((d) => (
                  <button
                    key={d.id}
                    type="button"
                    className="recent-row"
                    onClick={() => start("saved", d.id)}
                  >
                    <span className="recent-ic">
                      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
                        <path d="M14 3v5h5M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z" />
                      </svg>
                    </span>
                    <span className="sample-pick-text">
                      <span className="recent-name">{d.name.replace(/\s*\(sample\)\s*$/i, "")}</span>
                      {d.blurb && <span className="text-muted xs">{d.blurb}</span>}
                    </span>
                    <span className="recent-meta text-muted xs">{formatCount(d.n_rows)} rows</span>
                  </button>
                ))
              )}
            </div>
          </div>}
        </Card>
      )}

      {fitting && (
        <FitFlow
          key={`${mode}-${datasetId || ""}`}
          onSaved={openModel}
          onCancel={() => start(null)}
          onPerDemand={() => start("perdemand")}
          initialDatasetId={datasetId}
          autoFit={autoFit}
          initialSource={FIT_SOURCE[mode]}
          limitNote={limitNote}
        />
      )}

      {mode === "params" && (
        <ParamsPanel
          initialName={forFleet ? `${forFleet}: life` : query.get("name") || ""}
          asRate={query.get("life") === "rate"}
          onCreated={openModel}
          onCancel={() => start(null)}
          onPerDemand={() => start("perdemand")}
        />
      )}

      {mode === "perdemand" && (
        <PerDemandPanel onCreated={openModel} onBack={() => start(null)} />
      )}
    </div>
  );
}
