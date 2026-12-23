import { useEffect, useMemo, useRef, useState } from "react";
import ZeroFailureBound from "./ZeroFailureBound.jsx";
import { Link } from "react-router-dom";
import { ErrorNotice, LastPlaceNote, UploadCapNotice, usePlaces } from "./StorageCap.jsx";
import Button from "./ui/Button.jsx";
import { capReason, isCapRefusal } from "../plan.js";
import {
  getDistributions,
  fitModel,
  saveModel,
  listDatasets,
  getDataset,
  SPREADSHEET_ACCEPT,
} from "../api.js";
import { useUnsavedFitScope } from "./UnsavedFitReminder.jsx";
import { useAskText, useConfirm } from "./ConfirmProvider.jsx";
import { useLeaveGuard } from "../useLeaveGuard.js";
import { FIT_KEPT, fitLeaveConfirm, fitLeaveDirty } from "../fitLeave.js";
import { askedText, fitAddress, forgetFitSetup, isSetupKept, keepFitSetup, keptFitSetup, sameSetup, setupReading } from "../fitMemory.js";
import { PASTED_FILE, dataName, defaultFitName } from "../fitName.js";
import { keepHeld } from "../calcMemory.js";
import { forgetUnsavedFit, rememberUnsavedFit, unsavedFitRecord } from "../unsavedFit.js";
import CoxOptions from "./CoxOptions.jsx";
import DistributionStep from "./DistributionStep.jsx";
import CompetingRisksStep, { CR_OPTIONS } from "./CompetingRisksStep.jsx";
import { frailtyFitOptions, groupProblem, withGroup } from "../moreModels.js";
import { CORRELATED_ID, correlatedOption, correlatedProblem } from "../correlatedLives.js";
import DatasetPicker, { DatasetGlance } from "./DatasetPicker.jsx";
import ResultView from "./ResultView.jsx";
import ModelFrame, { AnswerLine } from "./model/ModelFrame.jsx";
import ModelNextSteps from "./ModelNextSteps.jsx";
import { answerParts } from "../modelFrame.js";
import { tvcProblems } from "../tvcData.js";
import { isNumeric } from "../datasetGuess.js";
import Covariates from "./Covariates.jsx";
import {
  EMPTY_MAPPING, columnFacts, rowsTotal, statusSummary, summaryParts, flagNameContradicts,
  dataStepIssues, dataSplit, parsePastedValues, pasteLeftOut, addMissingFlags, dropThousands, mappingColumns, unitSettled, UNIT_MISSING,
} from "../lifeData.js";
import Units from "./Units.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import { Select, TextArea, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import LibraryRecordPicker from "./LibraryRecordPicker.jsx";
import { useRecordCovariates } from "./LibraryParts.jsx";
import { FitOutcome, PriorFields } from "./PriorFit.jsx";
import { fitAsks } from "../fitMethods.js";
import { priorNames } from "../bayesUpdate.js";
import { METHOD_CHOICES, METHOD_LINE, initialFit, refusalWords, showsTrust } from "../fitDialog.js";
import {
  DATASET_PRIOR_CHOICES, priorAsksDistribution, priorBlocked, priorProblem, priorRequest,
} from "../priorFit.js";
import { fitDatasetWithPrior, getDataReading, getLibraryRecord, getLibrarySources, listModels, renameDataset, uploadDataset } from "../api.js";
import { pastedAsCsv } from "../readingChecks.js";
import { rowFromDetail } from "../libraryPicker.js";
import NewDatasetModal from "./NewDatasetModal.jsx";
import ReadingSummary, { ReadingChange } from "./ReadingSummary.jsx";
import OnePeriod, { PeriodNote } from "./OnePeriod.jsx";
import { couldBeOnePeriod, periodState } from "../onePeriod.js";
import { useDatasetReading } from "../useDatasetReading.js";
import { datasetReading, detailColumns, fitFromReading, knownUnit, otherLives, pastedReading, readingIssues, valueKind } from "../datasetReading.js";

import { formatDecimals, formatNumber } from "../format.js";
import { InlineError } from "./ui/Callout.jsx";
import FewFailures from "./FewFailures.jsx";
import SameItemsNote from "./SameItemsNote.jsx";
import Reason from "./ui/Reason.jsx";
import Card from "./ui/Card.jsx";
// The steps shown (``n``: the flow's own step; 2, the old column step, is gone:
// a dataset's reading says which column is which).
const STEPS = [{ n: 1, label: "Source" }, { n: 3, label: "Model" }, { n: 4, label: "Result" }];
// Where the data comes from: a saved dataset first (most users have one), then typed or pasted values, then a file.
const SOURCES = [
  { value: "saved", label: "Saved data" },
  { value: "paste", label: "Paste or type" },
  { value: "upload", label: "Upload a file" },
];
const PASTED = PASTED_FILE;

// A saved dataset's detail in the shape /api/columns gives.
const datasetColumns = detailColumns;

// The paste parser lives in lifeData.js (unit-tested there).
export { parsePastedValues };

// Fit flow rendered as a page panel: (1) pick a data source, (2) map columns
// (+ unit, covariates), (3) pick a model and fit, (4) review the fit, then
// name it beside Save and save — with Back to change anything and re-fit before saving. Calls
// ``onSaved`` with the saved model; ``onCancel`` backs out to the list.
// ``limitNote``: the page's note that a new model can't be saved, shown above while it's the limit in the way.
// ``initialSource`` opens the source step on "saved" (default: the user's
// datasets and the samples), "paste" or "upload".
// Non-parametric estimators that need exact failure times: inspection data
// (failed between two times) takes Turnbull instead.
const EXACT_TIMES_ONLY = ["kaplan_meier", "nelson_aalen", "fleming_harrington"];

// The covariates a picked dataset carries, in words: "4 covariates (site,
// load_kN, belt_speed_mps, dusty)". Said before Next, where the choice to use
// them is made on the Model step.
function zWords(z) {
  const list = (z || []).slice(0, 4).join(", ") + ((z || []).length > 4 ? ", …" : "");
  return `It has ${z.length} covariate${z.length === 1 ? "" : "s"} (${list})`;
}

export default function FitFlow({ onSaved, onCancel, onPerDemand, initialDatasetId, autoFit, initialSource, limitNote = null }) {
  const [step, setStep] = useState(1);
  // Source step: "saved" (a saved dataset), "paste" (values typed / pasted in) or "upload" (a file).
  const [source, setSource] = useState(SOURCES.some((o) => o.value === initialSource) ? initialSource : "saved");
  // The saved dataset picked on the source step, before Next: { summary, detail, error }.
  const [picked, setPicked] = useState(null);
  const [pasted, setPasted] = useState("");
  // A paste mixing bare times with "time flag" lines: the lines to offer
  // "Add 0 (failed)" for, shown with the error and applied only on a click.
  const [pasteFix, setPasteFix] = useState(null);
  const [pasteNote, setPasteNote] = useState(null); // { id, text }: what the paste's other lines were
  const pastedId = useRef(null); // the dataset made from the paste, until its model is named
  const [file, setFile] = useState(null);
  // A CSV whose first row is all numbers has no header (#434): it's read as
  // data (col 1, col 2, …) and said so, with Undo. { original, kept }:
  // the file as uploaded, and whether its first row was kept as the names.
  const [datasetId, setDatasetId] = useState(null);
  // The saved dataset being fitted (its detail): its reading says which column is which.
  const [detail, setDetail] = useState(null);
  // A file just saved as a new dataset whose exact rows the user already has
  // under another name or reading ({ id, name }): said once on the Model step.
  const [sameRows, setSameRows] = useState(null);
  const rd = useDatasetReading(detail);
  // A file or pasted values: saved as a dataset first, through New dataset's reading screen.
  const [toSave, setToSave] = useState(null); // { file, name }
  // With covariates (a regression on the reading's Z) or a plain life model.
  const [useZ, setUseZ] = useState(false);
  const [sourceName, setSourceName] = useState("");
  const [csv, setCsv] = useState(null); // { columns, preview, n_rows, dtypes, blanks, values }
  const [mapping, setMapping] = useState(EMPTY_MAPPING);
  const [unit, setUnit] = useState("");
  // A paste of one or two plain columns skips the mapping: only the unit is
  // asked for, with "Change columns" to see the full mapping (#291).
  const [covariates, setCovariates] = useState([]);
  // Covariates that change over time (#60): null, "intervals" or "timeline".
  const [tvc, setTvc] = useState(null);
  const [covUnits, setCovUnits] = useState({}); // optional unit per covariate (#265)
  const [advanced, setAdvanced] = useState(false);
  const [formula, setFormula] = useState("");
  const [distributions, setDistributions] = useState([]);
  // The model whose column reading a dataset's fit started from, or null.
  // ?dist= and ?how= (fitMethods.js): the same data fitted another way, from a saved model's panel.
  const [asks] = useState(() => fitAsks(window.location.search));
  const [distribution, setDistribution] = useState(asks.distribution || "weibull");
  const [fitOpts, setFitOpts] = useState(asks.options || {});
  // The set-up is kept for this tab, by dataset (fitMemory.js): what the Model step starts on, to know a
  // choice from a default, and whether this one was brought back.
  const startsOn = useRef({ distribution, fitOpts });
  const [broughtBack, setBroughtBack] = useState(false);
  const [coxOpts, setCoxOpts] = useState({}); // Cox PH: ties, strata, cluster (#61)
  // A shared-frailty model's Group by column (#179), sent with the mapping.
  const [group, setGroup] = useState("");
  const [datasets, setDatasets] = useState(null); // null while the list loads
  const [error, setError] = useState(null);
  // The error a fit ended in, for ErrorNotice's Try again when it never got an answer ("Failed to
  // fetch") or failed on the server (SWR-J08): offered only while that error is the one on screen.
  const [retry, setRetry] = useState(null);
  const [loading, setLoading] = useState(false);
  const [dragging, setDragging] = useState(false);
  // An Excel workbook becomes a CSV of the chosen sheet before anything else.
  // Part of the source step, not a modal over it.
  const inputRef = useRef(null);

  // Step 4 (Result): the fit, a name, and the save action.
  const [result, setResult] = useState(null);
  const [split, setSplit] = useState(null);
  const [name, setNameRaw] = useState("");
  // Whether the user has typed a name: until they have, Save asks for one,
  // starting from the default (the distribution and the data's name).
  const [nameTyped, setNameTyped] = useState(false);
  const setName = (value) => { setNameRaw(value); setNameTyped(false); };
  const typeName = (value) => { setNameRaw(value); setNameTyped(true); };
  const askText = useAskText();
  const [saving, setSaving] = useState(false);
  const room = usePlaces("models"); // the Free plan's places
  const dataFull = usePlaces("datasets").hit; // a file or pasted values are saved as a dataset first
  const [fitMethods, setFitMethods] = useState([]);
  const [mppChoices, setMppChoices] = useState({ positions: [], directions: [] });

  // "With a prior" (the Model step's Method): the prior asked for the way the Explorer's "Fit a life
  // model…" asks (PriorFit.jsx, fitDialog.js), fitted through the same prior path on the server
  // (/api/models/fit-with-prior). ``priorResult`` is its answer on the Result step.
  const [method, setMethod] = useState("mle");
  const [prior, setPrior] = useState(() => initialFit({ method: "bayes", priorKind: "model" }));
  const setP = (k, v) => setPrior((s) => ({ ...s, [k]: v }));
  const [priorModels, setPriorModels] = useState(null);
  const [record, setRecord] = useState(null);
  const [pickingRecord, setPickingRecord] = useState(false);
  const pickArea = useRef(null);
  const [priorResult, setPriorResult] = useState(null);
  const [chart, setChart] = useState(null);
  const libCov = useRecordCovariates(method === "bayes" ? prior.recordId : null);
  const libSig = JSON.stringify([libCov.toSave, libCov.missing.map((i) => i.label)]);
  useEffect(() => {
    setPrior((s) => ({ ...s, libCov: libCov.toSave, libMissing: libCov.missing.map((i) => i.label) }));
  }, [libSig]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (method !== "bayes" || priorModels !== null) return undefined;
    let live = true;
    listModels().then((out) => live && setPriorModels((out.models || []).filter((m) => m.kind === "distribution"
      && /weibull|exponential|lognormal/i.test(m.distribution || ""))), () => live && setPriorModels([]));
    return () => { live = false; };
  }, [method, priorModels]);
  // A library record named by id (picked, or the picker's row): read for the words beside it.
  useEffect(() => {
    if (!prior.recordId || record?.id === prior.recordId) return undefined;
    let live = true;
    Promise.all([getLibraryRecord(prior.recordId), getLibrarySources().catch(() => ({ sources: [] }))])
      .then(([d, src]) => live && setRecord(rowFromDetail(d, src.sources)), () => {});
    return () => { live = false; };
  }, [prior.recordId]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    getDistributions()
      .then((d) => {
        setDistributions(d.distributions);
        setFitMethods(d.fit_methods || []);
        setMppChoices({ positions: d.mpp_positions || [], directions: d.mpp_directions || [] });
      })
      .catch(() =>
        setDistributions([{ id: "weibull", name: "Weibull", covariates: false }])
      );
    listDatasets()
      .then((d) => setDatasets(d.datasets || []))
      .catch(() => setDatasets([]));
  }, []);

  // Whether the data implies a proportional-hazards model.
  const hasCovariates = advanced ? formula.trim() !== "" : covariates.length > 0;

  // Model options filtered by the data that was entered. A failure-mode
  // column (#177) fits the modes as competing risks.
  const byMode = !!mapping.e;
  // Covariates over time (#60) take the regressions that can fit them.
  // Inspection data (an earliest and a latest time) takes Turnbull, not the
  // estimators that need exact failure times: those aren't offered.
  const intervalTimes = !!(mapping.xl || mapping.xr);
  // A second clock column (x2: starts, cycles, landings...) takes only the models on two clocks, and they need it.
  const twoClocks = !!mapping.x2;
  const options = useMemo(
    () => (byMode ? CR_OPTIONS : distributions)
      .filter((d) => !!d.two_clock === twoClocks
        && (twoClocks || (!!d.covariates === hasCovariates && (!tvc || d.tvc !== false)
          && !(intervalTimes && EXACT_TIMES_ONLY.includes(d.id))
          // Correlated lives take a time per life, not inspection ranges.
          && !(intervalTimes && d.correlated)))),
    [distributions, hasCovariates, byMode, tvc, intervalTimes, twoClocks]
  );

  // Keep the selected model valid for the current filtered list.
  useEffect(() => {
    if (options.length && !options.some((o) => o.id === distribution)) {
      startsOn.current.distribution = options[0].id;
      setDistribution(options[0].id);
    }
  }, [options, distribution]);

  const selectedOpt = distributions.find((d) => d.id === distribution);
  const fitMapping = withGroup(mapping, selectedOpt, group);
  // Correlated lives: the other lives, their distributions and the copula, in the server's shape.
  const plainFitOpts = selectedOpt?.correlated ? { correlated: correlatedOption(fitOpts.correlated) } : fitOpts;
  const modelProblem = selectedOpt?.correlated ? correlatedProblem(fitOpts.correlated, mapping)
    : groupProblem(selectedOpt, group);
  const distName =
    distribution === "best" || distribution === "best_discrete"
      ? "best model"
      : mapping.e
      ? "by failure mode"
      : [...distributions, ...CR_OPTIONS].find((d) => d.id === distribution)?.name || "model";

  // A saved dataset's reading into the flow (fitFromReading): no column
  // questions — the Model step shows the reading in one line, with Change.
  const fromReading = useMemo(
    () => (detail && rd.reading ? fitFromReading(rd.reading, rd.facts, rd.nRows) : null),
    [detail, rd.reading, rd.facts, rd.nRows],
  );
  const madeOn = { reading: setupReading(fromReading), asked: askedText(asks) };
  const beginStep = (kept) => {
    setCsv(rd.cols);
    setMapping(fromReading.mapping);
    setUnit(fromReading.unit || knownUnit(detail));
    setTvc(null);
    setCovariates([]);
    setUseZ(false);
    setGroup("");
    // Two lives on one unit (MNE-COP-01): Correlated lives is the suggested fit, its second life filled in.
    const lives = otherLives(rd.reading);
    if (lives.length && distributions.some((d) => d.id === CORRELATED_ID)) {
      startsOn.current = { distribution: CORRELATED_ID, fitOpts: { correlated: { lives: lives.slice(0, 1).map((x) => ({ x })) } } };
      setDistribution(CORRELATED_ID);
      setFitOpts(startsOn.current.fitOpts);
    }
    setBroughtBack(!!kept);
    if (!kept) return;
    // As it was left: put on top of the start above.
    setDistribution(kept.distribution);
    setFitOpts(kept.fitOpts);
    setCoxOpts(kept.coxOpts);
    setGroup(kept.group);
    if (kept.unit) setUnit(kept.unit);
    setUseZ(kept.useZ);
    setCovariates(kept.covariates);
    setCovUnits(kept.covUnits);
    setAdvanced(kept.advanced);
    setFormula(kept.formula);
    setTvc(kept.tvc);
    setMethod(kept.method);
    if (kept.prior) setPrior({ ...initialFit({ method: "bayes", priorKind: "model" }), ...kept.prior });
  };
  useEffect(() => {
    if (!fromReading || rd.editing) return;
    beginStep(keptFitSetup(datasetId, madeOn));
    setStep((s) => (s < 3 ? 3 : s));
  }, [fromReading]); // eslint-disable-line react-hooks/exhaustive-deps
  const startAgain = () => {
    forgetFitSetup(datasetId);
    startsOn.current = { distribution: "weibull", fitOpts: {} };
    setDistribution("weibull");
    setFitOpts({});
    setCoxOpts({});
    setFormula("");
    setMethod("mle");
    setPrior(initialFit({ method: "bayes", priorKind: "model" }));
    beginStep(null);
  };
  // Covariates: a plain life model uses none; a regression starts with all of
  // Z (the user unticks any). Rows that follow items over time fit their
  // covariates over time, or read one life per item without them.
  const itemTimeline = !!fromReading?.itemTimeline;
  const itemLives = itemTimeline && !useZ;
  const chooseZ = (on) => {
    setUseZ(on);
    setAdvanced(false);
    setCovariates(on ? [...(fromReading?.z || [])] : []);
    setCovUnits(on ? { ...(rd.reading?.z_units || {}) } : {});
    setTvc(on && itemTimeline ? (mapping.xl && mapping.xr ? "intervals" : "timeline") : null);
  };

  // A file or pasted values: saved as a dataset first through New dataset's
  // reading screen (which asks the sheet, the header row and the reading),
  // then fitted as a saved dataset.
  const pickFile = (picked) => {
    if (!picked) return;
    // Server enforces the same ceiling; fail fast before uploading.
    if (picked.size > 5 * 1024 * 1024) {
      setError(`That file is ${formatDecimals(picked.size / (1024 * 1024), { min: 1, max: 1 })} MB — the limit is 5 MB. Try trimming unused columns or rows.`);
      return;
    }
    setError(null);
    setToSave({ file: picked, name: picked.name === PASTED ? dataName({ fileName: PASTED }) : "" });
  };
  const onDatasetSaved = (ds) => {
    setToSave(null);
    setFile(null);
    setDatasetId(ds.id);
    setSourceName(ds.name);
    setDetail(ds);
    setSameRows(ds.same_rows_as || null);
    listDatasets().then((d) => setDatasets(d.datasets || []), () => {});
  };

  // A saved dataset picked in the list: read its detail for the pane beside
  // the list (its first rows and how its columns are read). Nothing in the
  // flow changes until Next.
  const pickSaved = (d) => {
    setError(null);
    setPicked({ summary: d, detail: null, error: null });
    getDataset(d.id).then(
      (full) => setPicked((p) => (p?.summary.id === d.id ? { ...p, detail: full } : p)),
      (err) => setPicked((p) => (p?.summary.id === d.id ? { ...p, error: err.message } : p)),
    );
  };
  // The picked dataset's reading, for the pane (the Model step starts from it).
  const pickedGuess = useMemo(() => {
    if (!picked?.detail) return null;
    const cols = datasetColumns(picked.detail);
    const facts = columnFacts(cols);
    const r = datasetReading(picked.detail, { ...cols, facts });
    const f = fitFromReading(r.reading, facts, cols.n_rows);
    const status = f.itemTimeline ? null : statusSummary(f.mapping, facts, cols.n_rows);
    return {
      reading: r.reading,
      source: r.source,
      kind: valueKind(r.reading, facts, cols.n_rows),
      problems: readingIssues(r.reading, facts, cols.n_rows).map((i) => i.text),
      summary: status ? summaryParts(status) : [],
    };
  }, [picked?.detail]);
  // Next on a picked dataset: straight to the Model step with its reading.
  const useSaved = () => {
    const full = picked?.detail;
    if (!full) return;
    setFile(null);
    setDatasetId(full.id);
    setSourceName(full.name);
    setSameRows(null);
    setError(null);
    setDetail(full);
  };

  // Guided first-run: when handed a dataset id (e.g. the bearings sample), skip
  // the source step. With autoFit, fit a Weibull straight away from its reading
  // and land on the Result so a new user sees a finished model — β verdict,
  // curve, calculator — one save away from activation.
  const booted = useRef(false);
  useEffect(() => {
    if (!initialDatasetId || booted.current) return;
    booted.current = true;
    (async () => {
      setLoading(true);
      setError(null);
      try {
        const full = await getDataset(initialDatasetId);
        setFile(null);
        setDatasetId(initialDatasetId);
        setSourceName(full.name || "dataset");
        if (autoFit) {
          const cols = datasetColumns(full);
          const facts = columnFacts(cols);
          const read = fitFromReading(datasetReading(full, { ...cols, facts }).reading, facts, cols.n_rows);
          const { mapping: map, unit: guessedUnit } = read;
          // No failures at all: nothing to fit, so the Model step opens on the zero-failure bound.
          const st = map.x ? statusSummary(map, facts, cols.n_rows) : null;
          const noFailures = !!st && st.failed === 0 && st.running > 0 && st.left === 0 && st.interval === 0;
          // Only with its unit known: otherwise the Model step asks for it first. A set-up kept for it opens there too.
          const kept = keptFitSetup(initialDatasetId, { reading: setupReading(read), asked: askedText(asks) });
          if (map.x && unitSettled(guessedUnit) && !noFailures && !kept) {
            try {
              const res = await fitModel("weibull", null, map, { datasetId: initialDatasetId, unit: guessedUnit });
              setDetail(full);
              setSplit(null);
              setResult(res);
              setName(defaultFitName(res.distribution, { sourceName: full.name }));
              setStep(4);
              return;
            } catch (err) {
              // The dataset is fine; the quick fit isn't: the Model step says why, with the data kept.
              setError(err.message);
            }
          }
        }
        setDetail(full);
      } catch (err) {
        setError(err.message);
        setStep(1);
      } finally {
        setLoading(false);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialDatasetId, autoFit]);

  const onDrop = (e) => {
    e.preventDefault();
    setDragging(false);
    pickFile(e.dataTransfer.files?.[0]);
  };

  // Pasted values become a small CSV file, saved as a dataset straight away:
  // the paste already says which column is which (a time, and a 0/1 flag if
  // given), so there is nothing to ask before the Model step, which asks the
  // unit. The dataset's reading can still be changed there.
  const readPasted = async (text = pasted) => {
    let parsed;
    setPasteFix(null);
    try {
      parsed = parsePastedValues(text);
    } catch (err) {
      setError(err.message);
      if (err.fix === "add-flags") {
        setPasteFix({ apply: addMissingFlags, label: `Add 0 (failed) to the ${err.lines.length} line${err.lines.length === 1 ? "" : "s"} without a flag` });
      } else if (err.fix === "thousands") {
        setPasteFix({ apply: dropThousands, label: `Read “${err.example}” as ${dropThousands(err.example)}` });
      } else if (err.fix === "dates") {
        setPasteFix({ open: true, label: "Get the days from the dates" });
      }
      return;
    }
    setError(null);
    setLoading(true);
    try {
      const file = new File([parsed.csv], PASTED, { type: "text/csv" });
      const ds = await uploadDataset(file, dataName({ fileName: PASTED }), null, null, pastedReading(parsed));
      pastedId.current = ds.id;
      setPasteNote({ id: ds.id, name: ds.name, text: pasteLeftOut(text) });
      onDatasetSaved(ds);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  };

  const toggleCovariate = (col) =>
    setCovariates((prev) =>
      prev.includes(col) ? prev.filter((c) => c !== col) : [...prev, col]
    );

  // Columns given a role in the mapping (x/xl/xr/c/n/tl/tr/i/e) can't also be covariates.
  const mappedColumns = useMemo(
    () => new Set(mappingColumns(mapping)),
    [mapping]
  );

  // What stops the fit, from the reading: said under its summary, with Change.
  const facts = useMemo(() => (csv ? columnFacts(csv) : {}), [csv]);
  const splitCol = datasetId && !itemTimeline
    ? (fromReading?.z || []).find((c) => facts[c] && !isNumeric(facts[c].dtype) && facts[c].nUnique >= 2 && facts[c].nUnique <= 8) : null;
  const issues = useMemo(
    () => (!csv ? [] : tvc ? tvcProblems(mapping, facts, tvc, hasCovariates ? 1 : 0).map((text) => ({ col: null, text }))
      : itemLives ? [] : dataStepIssues(mapping, facts, csv.n_rows, unit)),
    [csv, mapping, facts, tvc, hasCovariates, unit, itemLives]
  );
  const problems = useMemo(() => issues.map((i) => i.text), [issues]);
  // A range (xl to xr, with or without x) is read row by row, so its count
  // comes from the server, as the fit will read it: { failed, running, left,
  // interval, notes, x_and_range_rows } or { error }.
  const [reading, setReading] = useState(null);
  const inspection = !!(csv && !tvc && !itemLives && mapping.xl && mapping.xr);
  // A tr column is checked row by row on the server too (a value above it).
  const readRows = inspection || !!(csv && !tvc && !itemLives && mapping.tr);
  useEffect(() => {
    setReading(null);
    if (!readRows || problems.length > 0 || (!file && !datasetId)) return undefined;
    let live = true;
    getDataReading(file, mapping, datasetId).then(
      (r) => live && setReading(r),
      (err) => live && setReading({ error: err.message }),
    );
    return () => { live = false; };
  }, [readRows, problems.length, file, datasetId, mapping]);
  const readingProblems = [...problems, ...(reading?.error ? [reading.error] : []),
    ...(reading?.tr_problem ? [reading.tr_problem.text] : [])];
  // A reading the app guessed (a dataset saved before readings) is checked once before it's fitted.
  // (A sample or a view-only share can't keep one: its guess is shown, not asked about.)
  const unconfirmed = !!detail && rd.source === "guessed" && !autoFit && !rd.readOnly;
  // Every fit settles its unit (a unit, or "No unit" ticked): asked beside the
  // reading when the dataset's reading has none, with no default.
  const askUnit = !!fromReading && !unitSettled(fromReading.unit);
  const unitWanted = !!csv && !unitSettled(unit);
  const mappingValid = readingProblems.length === 0 && !unconfirmed && !unitWanted;
  const summary = !csv || tvc || itemLives ? null
    : inspection ? (reading && !reading.error ? reading : null)
    : statusSummary(mapping, facts, csv.n_rows);
  // What every row's time adds up to, where a row is one unit from new: said beside the counts.
  const timeTotal = summary && !inspection && !hasCovariates ? rowsTotal(mapping, facts) : null;
  // Rows that may be one period's failures and what was in service at its end: asked before the fit, and said beside
  // the life until it's answered. Kept for the dataset it was answered for.
  const [periodSaid, setPeriodSaid] = useState({ id: null });
  const period = periodSaid.id === datasetId ? periodSaid : { said: "", run: "" };
  const periodAsked = !inspection && !hasCovariates && couldBeOnePeriod(mapping, summary);
  const periodNow = periodAsked || timeTotal != null ? periodState(periodAsked, period, timeTotal) : null;
  // A status column named "failed" read as 0 = failed (a column of zeros then counts every unit as
  // failed): said beside the count, with the flip one click away. The data itself is never changed.
  const flagClash = detail && csv && !tvc && !itemLives && !inspection
    ? flagNameContradicts(mapping, facts, csv.n_rows) : null;
  const waitingFor = unconfirmed ? "First check how the columns are read: Looks right, or Change."
    : readingProblems.length ? "First change the reading: see the note under it."
    : unitWanted ? UNIT_MISSING
    : null;

  // Cox PH's own options travel with a Cox fit only.
  const familyOpts = frailtyFitOptions(options.find((d) => d.id === distribution), fitOpts);
  const coxFit = distribution === "cox_ph" ? { fitOptions: { cox: coxOpts } }
    : familyOpts ? { fitOptions: familyOpts } : {};
  const coxColumns = (csv?.columns || []).filter(
    (c) => !mappedColumns.has(c) && !(advanced ? false : covariates.includes(c)));

  // Whether this data can take a prior, and what the prior still needs.
  const priorBlock = !csv ? null
    : itemLives ? "A fit with a prior takes one row per unit; these rows follow items over time."
    : priorBlocked(mapping, { hasCovariates, tvc });
  const bayes = method === "bayes" && !priorBlock;
  const priorWanting = bayes ? priorProblem(prior, unit) : null;
  useEffect(() => {
    if (priorBlock && method === "bayes") setMethod("mle");
  }, [priorBlock, method]);
  // The other method is a new question: a refusal of the last one doesn't stay under it. A prior starts on the
  // distribution chosen for the plain fit, when one can be typed for it.
  const pickMethod = (m) => {
    if (m === "bayes" && method !== "bayes" && priorNames(distribution).length) setP("distribution", distribution);
    setMethod(m);
    setError(null);
  };
  const priorSource = async () => (datasetId ? { datasetId } : { content: await file.text() });
  const askPrior = async (extra = {}) =>
    fitDatasetWithPrior(priorRequest(prior, mapping, unit, await priorSource(), extra));
  const onFitPrior = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await askPrior();
      if (res.refused) {
        setError(refusalWords(res.refused));
        return;
      }
      setPriorResult(res);
      setResult(null);
      setName(defaultFitName(res.distribution_label || res.distribution,
                             { fileName: file?.name, sourceName }, { prior: true }));
      setStep(4);
    } catch (err) {
      setError(err);
      setRetry({ error: err });
    } finally {
      setLoading(false);
    }
  };
  // The age asked about on the Result step: asked again a moment after it's typed.
  const priorAge = prior.age;
  const priorNeed = prior.need;
  // The refit takes a few seconds, so the boxes say they're working (and why one didn't answer).
  const [priorAsk, setPriorAsk] = useState({ busy: false, refused: null });
  useEffect(() => {
    if (step !== 4 || !priorResult) return undefined;
    let live = true;
    setPriorAsk({ busy: true, refused: null });
    const t = setTimeout(() => {
      askPrior().then((res) => {
        if (!live) return;
        if (res.refused) setPriorAsk({ busy: false, refused: refusalWords(res.refused) });
        else { setPriorResult(res); setPriorAsk({ busy: false, refused: null }); }
      }, (err) => live && setPriorAsk({ busy: false, refused: err.message }));
    }, 400);
    return () => { live = false; clearTimeout(t); };
  }, [priorAge, priorNeed]); // eslint-disable-line react-hooks/exhaustive-deps

  const onFit = async () => {
    if (!file && !datasetId) return;
    if (bayes) return onFitPrior();
    setLoading(true);
    setError(null);
    try {
      const opts = {
        unit,
        ...(datasetId ? { datasetId } : {}),
        ...(hasCovariates ? (advanced ? { formula } : { covariates, covariateUnits: covUnits }) : {}),
        ...(hasCovariates ? coxFit : byMode ? {} : { fitOptions: plainFitOpts }),
        ...(itemLives ? { itemLives: true } : {}),
      };
      const res = await fitModel(distribution, file, fitMapping, opts);
      setSplit((await dataSplit(file, mapping).catch(() => null)) || res.split || null);
      setResult(res);
      setName(defaultFitName(res.distribution, { fileName: file?.name, sourceName }));
      setStep(4);
    } catch (err) {
      setError(err);
      setRetry({ error: err });
    } finally {
      setLoading(false);
    }
  };

  // The fit-statistics dialog's comparison (#293): Best fit's ranking on the
  // same data and options, and a refit with the distribution picked from it.
  const compareFit = () =>
    fitModel("best", file, mapping, {
      unit, ...(datasetId ? { datasetId } : {}), ...(itemLives ? { itemLives: true } : {}),
      fitOptions: { offset: fitOpts.offset, zi: fitOpts.zi, lfp: fitOpts.lfp },
    }).then((res) => res.selection);
  // A fit with options of its own (a fixed β, say) isn't swapped for a plain one.
  const ownOptions = Object.values(fitOpts || {}).some(
    (v) => v && (typeof v !== "object" || Object.keys(v).length > 0));
  const pickFit = async (id) => {
    setLoading(true);
    setError(null);
    try {
      const res = await fitModel(id, file, mapping, { unit, ...(datasetId ? { datasetId } : {}), ...(itemLives ? { itemLives: true } : {}) });
      setDistribution(id);
      setFitOpts({});
      setResult(res);
      setName(defaultFitName(res.distribution, { fileName: file?.name, sourceName }));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  // A fit on the Result step is kept in this browser until it's saved, so the
  // next visit to Models can offer to save it (#434).
  const fitScope = useUnsavedFitScope();
  const remembered = useRef(0);

  // What a save sends besides the data: also kept with an unsaved fit.
  const saveOpts = {
    unit,
    ...(itemLives ? { itemLives: true } : {}),
    // Read another way for this fit only: the dataset doesn't take it from the saved model.
    ...(datasetId && rd.source === "once" ? { readingOnce: true } : {}),
    ...(periodNow ? { onePeriod: periodNow } : {}),
    ...(hasCovariates
      ? { ...(advanced ? { formula } : { covariates, covariateUnits: covUnits }), ...coxFit }
      : byMode ? {} : { fitOptions: plainFitOpts }),
  };
  const persist = async (as = name) => {
    // Pasted values are saved as a dataset named for them and the day, not "pasted-values".
    const upload = file?.name === PASTED
      ? new File([file], `${dataName({ fileName: PASTED })}.csv`, { type: file.type || "text/csv" })
      : file;
    const model = await saveModel(as.trim(), distribution, upload, fitMapping, {
      ...saveOpts, datasetId: datasetId || undefined,
    });
    forgetUnsavedFit(fitScope);
    forgetFitSetup(datasetId);
    leave.current.kept = result;
    // The paste's dataset was named for the day: now it has a model's name to go by. The model is saved
    // whatever comes of it.
    if (datasetId && datasetId === pastedId.current) {
      pastedId.current = null;
      renameDataset(datasetId, `${as.trim()}, pasted values`).catch(() => {});
    }
    return model;
  };

  // Leaving for another page (the menu, a link, closing the tab) with a fit not saved, or fit options
  // chosen before fitting, asks first (persona runs, Dec 2026: typed input was lost with no warning).
  const confirmLeave = useConfirm();
  const leave = useRef({ kept: null });
  const typedUnit = askUnit && unit !== knownUnit(detail) ? unit : "";
  leave.current = { ...leave.current, step, result: priorResult || result,
    fitOpts: sameSetup(fitOpts, startsOn.current.fitOpts) ? null : fitOpts, pasted: source === "paste" ? pasted : "",
    unit: typedUnit };
  // The Model step's choices, kept for this tab until the model is saved (fitMemory.js).
  const { exclude, modes, libCov: _cov, libMissing, ...priorKept } = prior;
  const setup = { distribution, fitOpts, coxOpts, group, unit: typedUnit, useZ, covariates, covUnits, advanced, formula, tvc,
    method, prior: method === "bayes" ? priorKept : null };
  useEffect(() => {
    if (step !== 3 || !fromReading || rd.editing || rd.source === "once") return;
    keepFitSetup(datasetId, setup, { ...startsOn.current, method: "mle" }, madeOn);
  }, [step, datasetId, JSON.stringify(setup)]); // eslint-disable-line react-hooks/exhaustive-deps
  const [keptFit, setKeptFit] = useState(null); // the result last remembered for the Models page
  const fitKept = !!result && !priorResult && keptFit === result;
  useLeaveGuard(() => fitLeaveDirty(leave.current),
                () => confirmLeave(fitLeaveConfirm({ ...leave.current, fitKept, setupKept: isSetupKept(datasetId, setup, madeOn) })));
  // The address names the dataset while it's being fitted, so Back and a reload open on it (fitAddress).
  const cameTo = useRef(null);
  useEffect(() => {
    const here = window.location;
    if (cameTo.current === null) cameTo.current = here.pathname + here.search;
    const to = step > 1 && datasetId ? fitAddress(here, datasetId) : cameTo.current;
    if (to !== here.pathname + here.search) window.history.replaceState(window.history.state, "", to);
  }, [step, datasetId]);

  useEffect(() => {
    if (step !== 4 || !result || priorResult || !name.trim()) return;
    const turn = ++remembered.current;
    const record = (csv) => unsavedFitRecord({
      name: name.trim(), distribution, mapping: fitMapping, opts: saveOpts,
      datasetId, csv, fileName: file?.name,
    });
    (file && !datasetId ? file.text() : Promise.resolve(null))
      .catch(() => null)
      .then((csv) => turn === remembered.current && setKeptFit(rememberUnsavedFit(fitScope, record(csv)) ? result : null));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step, result, name]);

  // No finite maximum (ANA-DAT-01): the numbers aren't estimates, so the fit can't be saved or used.
  const noEstimate = !priorResult && !!result?.no_finite_maximum;
  const onSave = async () => {
    if (!name.trim() || noEstimate) return;
    // Not named yet: ask, starting from the default, so a model never ends up
    // called "pasted-values" by accident (it's what goes in a report).
    let as = name.trim();
    if (!nameTyped) {
      const answer = await askText({
        title: "Name this model",
        body: "Give it a name you'll recognise later, in lists and reports. You can rename it any time.",
        label: "Model name",
        value: as,
        confirmLabel: file ? "Save model and data" : "Save model",
      });
      if (answer == null || !String(answer).trim()) return;
      as = String(answer).trim();
      typeName(as);
    }
    remembered.current += 1; // a remember still reading the file is stale now
    setSaving(true);
    setError(null);
    try {
      if (priorResult) {
        // Saved as a Bayesian model: its prior (what it was, how far it was trusted) kept with it.
        const saved = await askPrior({ save: true, name: as, ...(periodNow ? { one_period: periodNow } : {}) });
        if (saved.refused) throw new Error(refusalWords(saved.refused));
        leave.current.kept = priorResult;
        forgetFitSetup(datasetId);
        keepHeld(saved.id);
        onSaved?.(saved);
        return;
      }
      const saved = await persist(as);
      keepHeld(saved.id); // the time asked in the Calculator goes with it
      onSaved?.(saved);
    } catch (err) {
      setError(err);
      setSaving(false);
    }
  };

  // "Use this model" on a fit not saved yet (#294): save it under the name
  // beside Save, then the tool opens with it (the caller navigates).
  const saveForUse = async () => {
    if (!name.trim()) throw new Error("Name the model beside Save first.");
    remembered.current += 1;
    setSaving(true);
    try {
      return (await persist()).id;
    } finally {
      setSaving(false);
    }
  };

  // Back from step 1 leaves the flow entirely; from Result it returns to Model.
  const goBack = () => {
    setError(null);
    if (step === 1) return onCancel?.();
    if (step === 4) setPriorResult(null);
    if (step === 3) {
      // No column step: back to the source, the dataset let go (picked again, it's read afresh).
      setDetail(null);
      setStep(1);
      return;
    }
    setStep((s) => s - 1);
  };

  const stepper = (
    <div className="steps">
      {STEPS.map(({ n, label }, i) => {
        return (
          <span className="step-wrap" key={label}>
            {i > 0 && <span className="sep" />}
            <span className={`step${step === n ? " active" : ""}`} aria-current={step === n ? "step" : undefined}>
              <span className="dot">{i + 1}</span>
              <span className="step-label">{label}</span>
            </span>
          </span>
        );
      })}
    </div>
  );

  let nav;
  if (step === 1) {
    nav = (
      <>
        <button className="secondary" onClick={goBack} disabled={loading}>Cancel</button>
        {source === "saved" ? (
          <>
            {!picked && !loading && <InlineError as="span" warning className="ds-next-why">Pick a dataset first.</InlineError>}
            <button data-wt="fit-source-next" onClick={useSaved} disabled={!picked?.detail || loading}>
              Next
            </button>
          </>
        ) : (
          <span className="text-muted m-0">
            {dataFull ? "Choose Saved data to continue" : source === "paste" ? (pasted.trim() ? "Use these values, above, to continue" : "Paste your values to continue") : "Upload a CSV or Excel file to continue"}
          </span>
        )}
      </>
    );
  } else if (step === 3) {
    // Every reason Fit is unavailable is said beside it, not only in a tooltip.
    const fitWhy = waitingFor || (bayes ? priorWanting : modelProblem)
      || (!bayes && !distribution ? "Choose a model to fit first." : null);
    nav = (
      <>
        <button className="secondary" onClick={goBack} disabled={loading || rd.saving}>Back</button>
        {!rd.editing && fitWhy && <InlineError as="span" warning className="ds-next-why">{fitWhy}</InlineError>}
        {rd.editing ? null : bayes ? (
          <button data-wt="fit-run" onClick={onFit} disabled={loading || !!priorWanting || !mappingValid}>
            {loading ? "Fitting: about 10 seconds…" : "Fit with the prior"}
          </button>
        ) : (
          <button data-wt="fit-run" onClick={onFit} disabled={!distribution || loading || !mappingValid || !!modelProblem}>
            {loading ? "Fitting…" : `Fit ${distName}`}
          </button>
        )}
      </>
    );
  } else {
    // The name and Save sit in the "isn't saved yet" banner above (#311).
    nav = <button className="secondary" data-wt="fit-back" onClick={goBack} disabled={saving}>Back</button>;
  }

  return (
    <>
    {/* One limit at a time: with no room for new data there's nothing to fit, and that note is below. */}
    {!(step === 1 && source !== "saved" && dataFull) && limitNote}
    <Card className="fit-flow">
      <div className="fit-flow-head">{stepper}</div>
      {step === 1 && (
        <>
          <SegmentedControl className="source-toggle" label="Where the data comes from" options={SOURCES}
                            value={source} onChange={(v) => { setSource(v); setError(null); }} />

          {source === "saved" && (
            <DatasetPicker kind="life" datasets={datasets} value={picked?.summary.id} onPick={pickSaved} disabled={loading}>
              {picked && (
                <DatasetGlance summary={picked.summary} detail={picked.detail} error={picked.error}>
                  {pickedGuess && (
                    <>
                      <ReadingSummary reading={pickedGuess.reading} source={pickedGuess.source} kind={pickedGuess.kind} />
                      {pickedGuess.problems.length > 0 ? (
                        <ul className="ds-problems" role="status">
                          {pickedGuess.problems.map((p) => <li key={p}>{p}</li>)}
                        </ul>
                      ) : pickedGuess.summary.length > 0 ? (
                        <p className="ds-summary" role="status">
                          {pickedGuess.summary.map((part, i) => {
                            const [num, ...rest] = part.split(" ");
                            return <span key={part}>{i > 0 && ", "}<b>{num}</b> {rest.join(" ")}</span>;
                          })}
                        </p>
                      ) : null}
                      {otherLives(pickedGuess.reading).length > 0 && pickedGuess.problems.length === 0 && (
                        <p className="text-muted m-0" role="status">
                          Another life of each unit ({otherLives(pickedGuess.reading).join(", ")}) beside {pickedGuess.reading.x}:
                          the next step starts on <b>Correlated lives</b>, which fits them together.
                        </p>
                      )}
                      {pickedGuess.reading.z?.length > 0 && pickedGuess.problems.length === 0 && (
                        <p className="text-muted m-0" role="status">
                          {zWords(pickedGuess.reading.z)}: choose <b>Regression on Z</b> on the next step to
                          see their effects. Without it, the model ignores them.
                        </p>
                      )}
                    </>
                  )}
                </DatasetGlance>
              )}
            </DatasetPicker>
          )}

          {source !== "saved" && <UploadCapNotice fit />}

          {source === "paste" && (
            <div className="paste-source stack gap-3">
              <Field label="Data">
                <TextArea
                  className="paste-area"
                  value={pasted}
                  spellCheck={false}
                  autoFocus
                  disabled={loading}
                  placeholder={"One value per line, e.g.\n312\n420\n506\n\nor with whether it failed:\n120 failed\n340 failed\n500 running"}
                  onChange={(e) => { setPasted(e.target.value); setPasteFix(null); setError(null); }}
                />
              </Field>
              <p className="text-muted m-0">
                Times to failure, one per line, or copied from a spreadsheet.
                If some haven't failed, give every line a second value: <b>failed</b> or{" "}
                <b>running</b>, or 0 and 1 (<b>0 = failed</b>, <b>1 = still running</b>). Or mark only those times:{" "}
                <b>1000+</b> still running at 1000, <b>&lt;50</b> failed before 50, <b>3*200</b> three units.
              </p>
              <div className="row m-0">
                <Button onClick={() => readPasted()} disabled={!!dataFull || loading || !pasted.trim()}
                        reason={capReason("datasets", dataFull) || null}>
                  {loading ? "Reading values…" : "Use these values"}
                </Button>
              </div>
              {/* Beside the button, not at the foot of the page, where it was below the fold. */}
              <ErrorNotice error={error} />
              {pasteFix && (
                <div className="row m-0">
                  <button type="button" className="secondary"
                          onClick={() => {
                            if (pasteFix.open) pickFile(new File([pastedAsCsv(pasted)], PASTED, { type: "text/csv" }));
                            else {
                              // The fix, then on with the values, as pressing the button again did.
                              const fixed = pasteFix.apply(pasted);
                              setPasted(fixed);
                              readPasted(fixed);
                              return;
                            }
                            setPasteFix(null); setError(null);
                          }}>
                    {pasteFix.label}
                  </button>
                </div>
              )}
            </div>
          )}

          {source === "upload" && !dataFull && (
          <div
            className={`dropzone${dragging ? " dragging" : ""}`}
            onClick={() => inputRef.current?.click()}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
          >
            <span className="dz-ic">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M12 16V4m0 0 4 4m-4-4-4 4" />
                <path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" />
              </svg>
            </span>
            {loading ? (
              <span className="dz-big">Reading file…</span>
            ) : file ? (
              <span className="dz-big filename">{file.name}</span>
            ) : (
              <span className="dz-big">
                Drop a CSV or Excel file here or <strong>click to browse</strong>
              </span>
            )}
            <span className="dz-hint">columns: time · censored · covariates</span>
            <input
              ref={inputRef}
              type="file"
              accept={`.csv,text/csv,${SPREADSHEET_ACCEPT}`}
              hidden
              onChange={(e) => { pickFile(e.target.files?.[0]); e.target.value = ""; }}
            />
          </div>
          )}
          {toSave && (
            <NewDatasetModal initialFile={toSave.file} initialName={toSave.name} withMeasurements={false}
                             title="Save the data as a dataset" onClose={() => setToSave(null)} onCreated={onDatasetSaved} />
          )}

          {onPerDemand && (
            <div className="perdemand-cta">
              <span className="text-muted m-0">
                Counts, not times (3 leaks in 150 inspections, 2 jams in 400 openings)?
              </span>
              <button type="button" className="secondary" onClick={() => onPerDemand()}>
                Per check or demand
              </button>
            </div>
          )}
          {onPerDemand && (
            <p className="text-muted" style={{ margin: "var(--space-2) 0 0" }}>
              Condition readings (vibration, oil analysis) on the same units as well as their failures?{" "}
              <Link to="/models/joint/new">Fit a condition and life model</Link>: it takes the lives and the readings
              together, and adds the readings to the dataset there.
            </p>
          )}
        </>
      )}

      {/* data-wt: the guided walkthrough's anchors (walkthroughs.js). */}
      {step === 3 && detail && rd.reading && (
        <div className="fit-step fit-reading" data-wt="fit-data">
          {broughtBack && !rd.editing && (
            <p className="ds-header-note" role="status">
              <span>What you set for this dataset earlier is back.</span>
              <button type="button" className="link" onClick={startAgain}>Start again</button>
            </p>
          )}
          <ReadingSummary
            name={sourceName}
            reading={rd.reading}
            kind={rd.kind}
            source={rd.source}
            use={["x", "c", "n", "tl", "tr", "u", ...(itemTimeline ? ["i"] : []), ...(useZ ? ["z"] : []), ...(mapping.e ? ["e"] : [])]}
            note={itemLives
              ? `Each item in “${rd.reading.i}” has several rows: a life model reads one life per item, its last time and its status then.`
              : null}
            onChange={rd.editing ? null : rd.startChange}
            onConfirm={rd.confirm}
            confirming={rd.saving}
            readOnly={rd.readOnly}
          />
          <ReadingChange name={sourceName} rd={rd} />
          {!rd.editing && pasteNote && pasteNote.id === datasetId && (
            <p className="text-muted sm" role="status">
              {pasteNote.text && `${pasteNote.text} `}Your values are kept under Data as “{pasteNote.name}”.
            </p>
          )}
          {!rd.editing && !itemLives && <SameItemsNote dataset={detail} />}
          {!rd.editing && sameRows && (
            <p className="text-muted fit-same-rows" role="status">
              You already have these rows as <a href={`/data/${sameRows.id}`} target="_blank" rel="noreferrer">“{sameRows.name}”</a>.
              This is a new dataset, saved with the name and reading you just chose.
            </p>
          )}
          {!rd.editing && askUnit && (
            <Units value={unit} onChange={setUnit} listId="fit-units" className="fit-unit" />
          )}
          {!rd.editing && readingProblems.length > 0 && (
            <ul className="ds-problems" role="status">{readingProblems.map((p) => <li key={p}>{p}</li>)}</ul>
          )}
          {!rd.editing && summary && (
            <p className="ds-summary" role="status">
              {summaryParts(summary, { inspection }).map((part, i) => {
                const [num, ...rest] = part.split(" ");
                return <span key={part}>{i > 0 && ", "}<b>{num}</b> {rest.join(" ")}</span>;
              })}
              {timeTotal != null && <>: <b>{formatNumber(timeTotal, { sig: 6 })}</b> {unit ? `${String(unit).trim().toLowerCase()} ` : ""}in all</>}
            </p>
          )}
          {!rd.editing && (periodAsked || (timeTotal != null && summary?.running > 0)) && (
            <OnePeriod key={datasetId} open={periodAsked} total={timeTotal} unit={unit} onChange={rd.startChange}
                       value={period} onValue={(v) => setPeriodSaid({ ...v, id: datasetId })} />
          )}
          {!rd.editing && flagClash && (
            <div className="fit-flag-warn" role="status">
              <span><span aria-hidden="true">! </span>{flagClash.text}</span>
              <button type="button" className="secondary sm" disabled={rd.saving}
                      onClick={() => rd.keep({ ...rd.reading, c_invert: flagClash.invert, c_map: null })}>
                {flagClash.action}
              </button>
            </div>
          )}
          {!rd.editing && (fromReading?.z.length > 0 || itemTimeline) && (
            <div className="fit-z" role="group" aria-label="Covariates">
              <ChoiceChips
                label="Covariates"
                className="sm"
                value={useZ ? "z" : "none"}
                onChange={(v) => v && chooseZ(v === "z")}
                options={[
                  { value: "none", label: "Life model, no covariates" },
                  { value: "z", label: `Regression on Z (${fromReading.z.length})`, disabled: !fromReading.z.length,
                    title: fromReading.z.length ? undefined : "This dataset's reading has no covariates (Z)." },
                ]}
              />
              {useZ && (
                <Covariates
                  columns={fromReading.z}
                  selected={covariates}
                  onToggle={toggleCovariate}
                  advanced={advanced}
                  onSetAdvanced={setAdvanced}
                  formula={formula}
                  onSetFormula={setFormula}
                  disabledColumns={new Set()}
                  folded
                  isText={(col) => !!facts[col] && !isNumeric(facts[col].dtype)}
                  units={covUnits}
                  onSetUnit={(col, u) => setCovUnits((prev) => ({ ...prev, [col]: u }))}
                />
              )}
              {/* A supplier, a site: a life for each, side by side, is Compare groups on the dataset's page. */}
              {splitCol && (
                <p className="text-muted m-0">
                  A life for each {splitCol}, side by side:{" "}
                  <Link to={`/data/${encodeURIComponent(datasetId)}?compare=${encodeURIComponent(splitCol)}&run=1`}>compare the groups ›</Link>
                </p>
              )}
              {useZ && itemTimeline && (
                <p className="text-muted m-0">Each item's covariates follow its rows over time.</p>
              )}
            </div>
          )}
        </div>
      )}

      {step === 3 && !rd.editing && (
        <div className="fit-step">
          {/* No failures at all: nothing to fit, so the zero-failure bound is offered instead. */}
          {summary && summary.failed === 0 && summary.running > 0 && summary.left === 0 && summary.interval === 0 && (
            <ZeroFailureBound file={file} datasetId={datasetId} mapping={fitMapping} unit={unit} />
          )}
          {!bayes && !hasCovariates && !byMode && (
            <FewFailures split={summary} onPrior={priorBlock ? null : () => pickMethod("bayes")} onPerDemand={onPerDemand || null} />
          )}
          <div className="fit-method cluster gap-3" role="group" aria-label="Method">
            <span className="fit-method-l">Method</span>
            <ChoiceChips
              label="Method"
              className="sm"
              value={bayes ? "bayes" : "mle"}
              onChange={(v) => v && !(v === "bayes" && priorBlock) && pickMethod(v)}
              options={METHOD_CHOICES.map((o) => (o.value === "bayes" && priorBlock
                ? { ...o, disabled: true, title: priorBlock } : o))}
            />
            <span className="fit-method-note text-muted sm">{priorBlock && method !== "bayes" ? priorBlock : METHOD_LINE[bayes ? "bayes" : fitOpts.how] || METHOD_LINE.mle}</span>
          </div>
          {bayes ? (
            <div className="fit-prior rw-sg rw-steps-first fit2-grid">
              <div className="rw-sl">Prior</div>
              <div className="rw-sc">
                <PriorFields
                  state={prior}
                  set={setP}
                  kind={prior.priorKind}
                  kinds={DATASET_PRIOR_CHOICES}
                  onKind={(k) => {
                    setP("priorKind", k);
                    if (k === "library" && !prior.recordId) setPickingRecord(true);
                  }}
                  trust={showsTrust(prior.priorKind)}
                  models={priorModels}
                  record={record}
                  libCov={libCov}
                  onPickRecord={() => setPickingRecord(true)}
                  pickArea={pickArea}
                  unit={unit ? unit.toLowerCase() : null}
                />
              </div>
              {priorAsksDistribution(prior.priorKind) && (
                <>
                  <div className="rw-sl">Distribution</div>
                  <div className="rw-sc">
                    <Select aria-label="Distribution" value={prior.distribution === "best" ? "weibull" : prior.distribution}
                            onChange={(e) => setP("distribution", e.target.value)}>
                      <option value="weibull">Weibull</option><option value="exponential">Exponential</option><option value="lognormal">Lognormal</option>
                    </Select>
                  </div>
                </>
              )}
              {priorWanting && <p className="text-muted fit-prior-wanting" role="status">{priorWanting}</p>}
            </div>
          ) : (
          <>
          <p className="text-muted">
            {byMode
              ? hasCovariates
                ? `Failure modes from “${mapping.e}”, with covariates — choose a regression by mode.`
                : `Failure modes from “${mapping.e}” — they are fitted as competing risks. To fit every failure as one, Change the reading, set the failure mode to none and use it for this fit only: the dataset keeps its failure modes.`
              : twoClocks
              ? `Two clocks: “${mapping.x}” and “${mapping.x2}”, so the models below use both. To fit on “${mapping.x}” alone, Change the reading, set the second clock to none and use it for this fit only: the dataset keeps both clocks.`
              : tvc
              ? "Covariates change over time — choose a covariate model. Each item's covariates follow its rows."
              : hasCovariates
              ? "Covariates detected — choose a regression model (proportional-hazards or accelerated-failure-time)."
              : "Choose the model to fit. Weibull is the most common; Best fit tries them all."}
          </p>
          {byMode ? (
            <CompetingRisksStep
              options={options}
              value={distribution}
              onChange={setDistribution}
              columns={csv?.columns || []}
              mapping={mapping}
              onMapping={setMapping}
            />
          ) : (
          <DistributionStep
            options={options}
            value={distribution}
            onChange={(id) => {
              setDistribution(id);
              setFitOpts({}); // options are per-distribution (params differ)
            }}
            fitOpts={fitOpts}
            onFitOpts={setFitOpts}
            fitMethods={fitMethods}
            mppChoices={mppChoices}
            mapping={mapping}
            columns={csv?.columns || []}
            usedColumns={new Set([...mappedColumns, ...covariates])}
            group={group}
            onGroup={setGroup}
          />
          )}
          {hasCovariates && distribution === "cox_ph" && (
            <CoxOptions value={coxOpts} onChange={setCoxOpts} columns={coxColumns} />
          )}
          </>
          )}
          {pickingRecord && (
            <LibraryRecordPicker use="prior" selectedId={prior.recordId}
                                 onClose={() => setPickingRecord(false)}
                                 onPick={(r) => { setP("recordId", r.id); setRecord(r); setPickingRecord(false); }} />
          )}
        </div>
      )}

      {step === 4 && (result || priorResult) && (
        <div className="fit-step" data-wt="fit-result">
          {/* Nothing is kept until it's saved: say so, with the one-click save (#434). */}
          <div className="fit-save-cta">
            <div className="fit-save-cta-text">
              <b>This fit isn't saved yet.</b>
              <span className="text-muted sm">
                {room.hit
                  ? `${room.hit.viewOnly ? "It can't be saved here." : "There's no place left to save it."}${fitKept ? ` ${FIT_KEPT}` : ""}`
                  : file
                    ? "Save the model and the data it was fitted to, to come back to them."
                    : "Save the model to come back to it."}
              </span>
            </div>
            {/* The one primary action on the Result step: name it, save it. */}
            <div className="fit-save-cta-actions">
              {/* Beside Save, named by aria-label: the placeholder shows the words. */}
              <TextInput
                className="fit-save-name"
                aria-label="Model name"
                title="Model name"
                value={name}
                placeholder="Model name"
                onChange={(e) => typeName(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && !room.hit && onSave()}
              />
              <Button onClick={onSave} disabled={!!room.hit || !name.trim() || saving || noEstimate} reason={capReason("models", room.hit) || null}>
                {saving ? "Saving…" : file ? "Save this model and its data" : "Save this model"}
              </Button>
              {room.hit ? null : noEstimate
                ? <Reason>No finite estimate to save: fit by MPS, or without the offset, first</Reason>
                : !name.trim() && <Reason>Name the model beside Save first</Reason>}
            </div>
          </div>
          <LastPlaceNote last={room.last} />
          {/* A save past the plan's limit is refused here, beside Save: under the plot it was off the screen. */}
          {isCapRefusal(error) && <ErrorNotice error={error} />}
          {detail && !itemLives && <SameItemsNote dataset={detail} after />}
          {priorResult ? (
            // A fit with a prior: the prior's curve dashed under the fitted one with its credible
            // band, as the Explorer shows it (PriorFit.jsx).
            <div className="fit2-out fit-prior-out">
              <PeriodNote state={periodNow} onAnswer={goBack} />
              <FitOutcome d={priorResult} priorKind={prior.priorKind} unit={(priorResult.unit || "").toLowerCase()}
                          chart={chart} onChart={setChart} download={name || "Life model"}
                          age={prior.age} onAge={(v) => setP("age", v)}
                          need={prior.need} onNeed={(v) => setP("need", v)}
                          asking={priorAsk.busy} askRefused={priorAsk.refused}
                          dataWords={file?.name === PASTED ? "the pasted values" : `“${(file?.name || sourceName || "the data").replace(/\.csv$/i, "")}”`} />
            </div>
          ) : (
          <>
          {/* The model page's frame, inside the wizard: the answer line and
              "Use this model" (which saves the fit first) over the tabs. */}
          <ModelFrame
            embedded
            notice={(
              <div className="mf-wizard-head">
                <AnswerLine parts={answerParts(result, { split })} />
                {!noEstimate && <ModelNextSteps result={result} onUse={saveForUse} />}
              </div>
            )}
          >
            <ResultView
              result={result}
              split={split}
              compare={result.kind === "distribution" && !hasCovariates ? compareFit : null}
              onPick={ownOptions ? null : pickFit}
              onUse={saveForUse}
              onPrior={priorBlock ? null : () => { pickMethod("bayes"); setStep(3); }}
              onPerDemand={onPerDemand || null}
              onePeriod={periodNow}
              onAnswerPeriod={goBack}
            />
          </ModelFrame>
          </>
          )}
        </div>
      )}

      {!(step === 1 && source === "paste") && !(step === 4 && isCapRefusal(error)) && <ErrorNotice error={error} onRetry={retry?.error === error ? onFit : null} busy={loading} />}

      <div className="fit-flow-foot">
        <div className="row m-0">{nav}</div>
      </div>
    </Card>
    </>
  );
}
