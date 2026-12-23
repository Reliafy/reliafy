import { useEffect, useMemo, useRef, useState } from "react";
import Panel from "./Panel.jsx";
import { panelMode } from "./panel.js";
import Button from "./ui/Button.jsx";
import { useSendOnce } from "./ui/useSendOnce.js";
import { formModalFooter } from "./ui/formModalFooter.js";
import { useConfirm } from "./ConfirmProvider.jsx";
import { usePaneGuard } from "../useLeaveGuard.js";
import { isCapRefusal } from "../plan.js";
import "./EditFitPane.css";
import ColumnMapper from "./ColumnMapper.jsx";
import Covariates from "./Covariates.jsx";
import PreviewTable from "./PreviewTable.jsx";
import XRangeWarning from "./XRangeWarning.jsx";
import DistributionStep from "./DistributionStep.jsx";
import CoxOptions from "./CoxOptions.jsx";
import { getDataReading, getDataset, getDistributions, updateModelFit } from "../api.js";
import { EMPTY_MAPPING, columnFacts, dataStepIssues, dataStepNotes, unitIssue } from "../lifeData.js";
import { valueKind } from "../datasetReading.js";
import { TvcToggle } from "./TvcColumns.jsx";
import { tvcMapping, tvcProblems } from "../tvcData.js";
import { frailtyFitOptions, groupProblem, withGroup } from "../moreModels.js";
import Loading from "./ui/Loading.jsx";
import Callout from "./ui/Callout.jsx";
import ProPrompt from "./ui/ProPrompt.jsx";

// Leaving with changes not refitted asks first (the shared confirm).
export const DISCARD_EDIT_FIT = {
  title: "Discard these changes?", body: "The columns and options you've changed in Edit fit aren't refitted.",
  confirmLabel: "Discard the changes", cancelLabel: "Keep editing",
};

// Edit a saved model's fit spec and refit in place: same dataset, same id.
// Prefilled from the stored spec; anything referencing the model (RCM
// evidence, RBD blocks, fleets) sees the updated fit.
//
// A pane beside the model's page (the shared Panel, side; a sheet that takes
// the screen on a phone), never a dialog, so the plot and the numbers stay in
// view while the columns change. A refit hands the updated model to
// `onUpdated` (the page redraws with it, no reload) and the pane stays open
// to try another mapping; × or Esc closes it, asking first when there are
// changes not yet refitted.
export default function EditFitPane({ model, phone = false, onClose, onUpdated }) {
  const spec = model.spec || {};
  const headingRef = useRef(null);
  useEffect(() => { headingRef.current?.focus(); }, []);
  // Changed by hand since it opened (or since the last refit): closing asks first.
  const [dirty, setDirty] = useState(false);
  const [refitted, setRefitted] = useState(false);
  const touch = (fn) => (...args) => { setDirty(true); setRefitted(false); return fn(...args); };
  const [columns, setColumns] = useState(null);
  const [rows, setRows] = useState([]);
  // The censor inversion and status-word map are stored with the fit options
  // (spec.options) but edited alongside the column they apply to, so they
  // ride on the mapping here.
  // So does the column of per-row units (``u_col``).
  const { c_invert: savedInvert, c_map: savedMap, cox: savedCox, u_col: savedUnits, ...savedOptions } = spec.options || {};
  const [mapping, setMapping] = useState({
    ...EMPTY_MAPPING, ...(spec.mapping || {}), c_invert: !!savedInvert, c_map: savedMap || null, u: savedUnits || "",
  });
  const [facts, setFacts] = useState({});
  // Covariates that change over time (#60): the saved item column says so.
  const [tvc, setTvc] = useState(spec.mapping?.i ? (spec.mapping.xl ? "intervals" : "timeline") : null);
  const [nRows, setNRows] = useState(0);
  const [unit, setUnit] = useState(spec.unit || "");
  const [covariates, setCovariates] = useState(spec.covariates || []);
  const [covUnits, setCovUnits] = useState(spec.covariate_units || {}); // #265
  const [advanced, setAdvanced] = useState(!!spec.formula);
  const [formula, setFormula] = useState(spec.formula || "");
  const [distributions, setDistributions] = useState([]);
  const [distribution, setDistribution] = useState(spec.distribution_id || model.distribution_id || "weibull");
  const [fitOpts, setFitOpts] = useState(savedOptions);
  const [coxOpts, setCoxOpts] = useState(savedCox || {}); // Cox PH: ties, strata, cluster (#61)
  // The dataset couldn't be read (a refused refit shows in the dialog's one error place).
  const [loadError, setLoadError] = useState(null);

  useEffect(() => {
    getDistributions().then((d) => setDistributions(d.distributions)).catch(() => {});
    getDataset(model.dataset_id)
      .then((d) => {
        const cols = d.preview_columns || [];
        const f = columnFacts({
          columns: cols, preview: d.preview || [], n_unique: d.n_unique,
          dtypes: d.dtypes, blanks: d.blanks, values: d.values, whole: d.whole, years: d.years, nonpositive: d.nonpositive, low_rows: d.low_rows,
        });
        setColumns(cols);
        setRows((d.preview || []).slice(0, 5));
        setNRows((d.n_rows || 0) - (d.blank_rows || 0));
        setFacts(f);
      })
      .catch(() => setLoadError("Couldn't load the model's dataset. It may have been deleted: close this and refit from a dataset that exists."));
  }, [model.dataset_id]);

  const hasCovariates = advanced ? !!formula.trim() : covariates.length > 0;
  // Covariates over time (#60) take the regressions that can fit them.
  const options = distributions.filter((d) => !!d.covariates === hasCovariates && (!tvc || d.tvc !== false));
  // A shared-frailty model's Group by column (#179) is saved in the mapping.
  const selectedOpt = distributions.find((d) => d.id === distribution);
  const groupBlock = groupProblem(selectedOpt, mapping.group);
  // The Data step's checks, in plain words (#291), each row by the name of what the model's rows hold.
  const kind = valueKind({ ...mapping, unit }, facts, nRows);
  // A refit settles its unit too: said by the unit box (x's row) until it has one.
  const issues = !columns ? [] : [
    ...(tvc ? tvcProblems(mapping, facts, tvc, hasCovariates ? 1 : 0).map((text) => ({ col: null, text }))
      : dataStepIssues(mapping, facts, nRows, unit, { kind })),
    ...[unitIssue(unit)].filter(Boolean),
  ];
  const problems = issues.map((i) => i.text);
  // A range (xl to xr) is read row by row on the server, as the refit will read it.
  const [reading, setReading] = useState(null);
  const range = !!(columns && !tvc && ((mapping.xl && mapping.xr) || mapping.tr));
  useEffect(() => {
    setReading(null);
    if (!range || problems.length > 0) return undefined;
    let live = true;
    getDataReading(null, mapping, model.dataset_id).then(
      (r) => live && setReading(r),
      (err) => live && setReading({ error: err.message }),
    );
    return () => { live = false; };
  }, [range, problems.length, mapping, model.dataset_id]);
  const mappingValid = problems.length === 0 && !reading?.error && !reading?.tr_problem;
  const toggleCovariate = touch((col) =>
    setCovariates((prev) => (prev.includes(col) ? prev.filter((c) => c !== col) : [...prev, col])));

  // Keep the selection valid when toggling between plain/covariate modes.
  useEffect(() => {
    if (options.length && !options.some((o) => o.id === distribution)) {
      setDistribution(options[0].id);
    }
  }, [options, distribution]);

  // Columns mapped to a survival field can't also be covariates.
  const mappedColumns = useMemo(
    () => new Set(Object.values(mapping).filter((v) => typeof v === "string" && v)),
    [mapping]
  );
  useEffect(() => {
    setCovariates((prev) =>
      prev.some((c) => mappedColumns.has(c)) ? prev.filter((c) => !mappedColumns.has(c)) : prev
    );
  }, [mappedColumns]);

  const onRefit = async () => {
    const updated = await updateModelFit(model.id, {
        distribution,
        mapping: withGroup(mapping, selectedOpt, mapping.group),
        covariates: hasCovariates && !advanced ? covariates : [],
        covariateUnits: hasCovariates && !advanced ? covUnits : {},
        formula: hasCovariates && advanced ? formula : null,
        unit,
        fitOptions: hasCovariates
          ? (distribution === "cox_ph" ? { cox: coxOpts } : frailtyFitOptions(selectedOpt, fitOpts))
          : fitOpts,
    });
    setDirty(false);
    setRefitted(true);
    onUpdated(updated);
  };
  const canRefit = !!columns && mappingValid && !!distribution && !groupBlock;
  const why = loadError ? "The dataset couldn't be read." : !columns ? "Reading the dataset…"
    : groupBlock || (!mappingValid ? "Settle the notes beside the selectors first." : !distribution ? "Pick a distribution." : null);

  // The send: FormModal's (once while in flight, the refusal in one place), drawn in the panel.
  const { busy, error, failure, submit } = useSendOnce(onRefit, canRefit);
  const f = formModalFooter({ busy, canSubmit: canRefit, missing: canRefit ? null : why });
  const note = f.why || (refitted && !busy ? "✓ Refitted. The page shows the new fit." : null);
  const errorRef = useRef(null);
  useEffect(() => {
    if (error) errorRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [error]);
  const confirm = useConfirm();
  const close = async () => {
    if (busy) return;
    if (dirty && !(await confirm(DISCARD_EDIT_FIT))) return;
    onClose();
  };
  usePaneGuard({ isDirty: () => dirty, ask: () => confirm(DISCARD_EDIT_FIT), close, phone });

  return (
    <Panel
      mode={panelMode({ phone })}
      className="ef-pane"
      ariaLabel={`Edit fit · ${model.name}`}
      kind="Non-repairable model"
      title={`Edit fit · ${model.name}`}
      headingRef={headingRef}
      onClose={close}
      closeLabel="Close edit fit"
      locked={busy}
      busy={busy}
      footer={(
        <Panel.Footer status={note}>
          <Button variant="secondary" onClick={close} disabled={f.cancelDisabled}>
            {refitted && !dirty ? "Close" : "Cancel"}
          </Button>
          <Button variant="primary" onClick={submit} disabled={f.submitDisabled} aria-busy={busy || undefined}>{busy ? "Refitting…" : "Refit & update"}</Button>
        </Panel.Footer>
      )}
    >
      <div className="rcm-form">
        <p className="text-muted m-0">
          Refits from the model's saved dataset. The model keeps its id — every
          analysis that references it will use the updated fit.
        </p>
        {columns === null && !loadError && <Loading inline as="p" label="Loading the dataset…" />}
        {columns && (
          <>
            <PreviewTable columns={columns} rows={rows} />
            <ColumnMapper
              columns={columns}
              mapping={mapping}
              onChange={touch(setMapping)}
              unit={unit}
              onUnitChange={touch(setUnit)}
              facts={facts}
              kind={kind}
              timeVarying={tvc}
              issues={issues}
              notes={tvc ? [] : dataStepNotes(mapping, facts)}
              asides={{
                x: reading?.error ? [<p className="xcn-issue" role="status" key="r">{reading.error}</p>] : [],
                tr: reading?.tr_problem ? [<p className="xcn-issue" role="status" key="t">{reading.tr_problem.text}</p>] : [],
              }}
              warning={<XRangeWarning reading={reading} />}
            />
            {!mappingValid && (
              <p className="text-muted" role="status">Settle the notes beside the selectors to refit.</p>
            )}
            <TvcToggle
              layout={tvc}
              onChange={touch((layout) => {
                setTvc(layout);
                setMapping((m) => tvcMapping(m, layout, columns, facts, nRows));
              })}
            />
            <Covariates
              columns={columns}
              selected={covariates}
              onToggle={toggleCovariate}
              advanced={advanced}
              onSetAdvanced={touch(setAdvanced)}
              formula={formula}
              onSetFormula={touch(setFormula)}
              disabledColumns={mappedColumns}
              units={covUnits}
              onSetUnit={touch((col, u) => setCovUnits((prev) => ({ ...prev, [col]: u })))}
            />
            <div className="mt-3">
              <DistributionStep
                options={options}
                value={distribution}
                onChange={touch((id) => {
                  setDistribution(id);
                  setFitOpts({});
                })}
                fitOpts={fitOpts}
                onFitOpts={touch(setFitOpts)}
                columns={columns}
                usedColumns={new Set([...mappedColumns, ...covariates])}
                group={mapping.group || ""}
                onGroup={touch((g) => setMapping((m) => ({ ...m, group: g })))}
              />
              {hasCovariates && distribution === "cox_ph" && (
                <CoxOptions
                  value={coxOpts}
                  onChange={touch(setCoxOpts)}
                  columns={columns.filter((c) => !mappedColumns.has(c) && (advanced || !covariates.includes(c)))}
                />
              )}
            </div>
          </>
        )}
        {loadError && <Callout tone="danger" className="mb-0">{loadError}</Callout>}
      </div>
      {error && (isCapRefusal(failure) ? (
        <ProPrompt role="alert" className="mb-0" ref={errorRef}>{failure.message}</ProPrompt>
      ) : <Callout tone="danger" className="mb-0" ref={errorRef}>{error}</Callout>)}
    </Panel>
  );
}
