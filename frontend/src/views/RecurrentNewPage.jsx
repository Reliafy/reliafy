import { useEffect, useMemo, useRef, useState } from "react";
import { DataSourceStep } from "../components/DatasetPicker.jsx";
import { useNavigate, useSearchParams } from "react-router-dom";
import Select from "../components/Select.jsx";
import SegmentedControl from "../components/ui/SegmentedControl.jsx";
import ChoiceTile from "../components/ui/ChoiceTile.jsx";
import { ResultDetails } from "../components/ui/ResultSummary.jsx";
import Field from "../components/ui/Field.jsx";
import { Checkbox } from "../components/ui/Controls.jsx";
import RefLink from "../components/RefLink.jsx";
import NewDatasetModal from "../components/NewDatasetModal.jsx";
import ReadingSummary, { ReadingChange } from "../components/ReadingSummary.jsx";
import { useDatasetReading } from "../useDatasetReading.js";
import RecurrentMore from "../components/RecurrentMore.jsx";
import RecurrentRecord from "../components/RecurrentRecord.jsx";
import RecurrentParamsPanel from "../components/RecurrentParamsPanel.jsx";
import RecurrentReview from "../components/RecurrentReview.jsx";
import RecurrentTrialsPanel from "../components/RecurrentTrialsPanel.jsx";
import {
  eventFreeIssue, fromFirstFailure, looksLikeCounts, looksLikeGaps, madeGaps, ownRecordEnds, readingWithRecurrentMapping, recordEndIssue, recurrentIssues,
  recurrentMappingFromReading, recurrentWithCovariates, savedRecurrentMapping, summedGapsFile,
} from "../recurrentMapping.js";
import { readingPayload } from "../datasetReading.js";
import { codedStatusNote } from "../readingCodes.js";
import { fileStem } from "../datasetGuess.js";
import {
  getRecurrentOptions,
  listDatasets,
  getDataset,
  getDatasetRows,
  getRecurrentModel,
  fitRecurrent,
  saveRecurrentModel,
  uploadDataset,
  SPREADSHEET_ACCEPT,
} from "../api.js";
import { ErrorNotice, LastPlaceNote, NewCapNotice, usePlaces } from "../components/StorageCap.jsx";
import Button from "../components/ui/Button.jsx";
import { capReason } from "../plan.js";
import Chip from "../components/ui/Chip.jsx";
import { guessCostColumns, systemIds, toggleSystem } from "../recurrentSystems.js";
import { formatCount } from "../format.js";
import { formatDate } from "../dates.js";
import { countStart, dayOfTime } from "../recordDates.js";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import { useLeaveGuard } from "../useLeaveGuard.js";
import { FIT_LEAVE_CONFIRM, fitLeaveDirty } from "../fitLeave.js";
import Loading from "../components/ui/Loading.jsx";
import Callout, { InlineError } from "../components/ui/Callout.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";

import Card from "../components/ui/Card.jsx";
// The model families (#65): minimal repair (Poisson processes), covariates on
// the repair rate, and imperfect repair.
const FAMILIES = [
  { value: "nhpp", label: "Minimal repair" },
  { value: "regression", label: "Covariates" },
  { value: "renewal", label: "Imperfect repair" },
  { value: "best", label: "Fit best" },
];
const FAMILY_DESC = {
  nhpp: "Each repair puts the system back as it was just before the failure (as bad as old): the trend is in the failure rate over time.",
  regression: "The failure rate differs between systems by their covariates (site, duty, operating condition).",
  best: "Fits every repairable model to the data (minimal repair, imperfect repair and renewal) and keeps the one with the lowest AIC. Diagnostics shows the ranking, each model's number of parameters, and any that couldn't be fitted, with why.",
  renewal: "Each repair restores some or all of the system's age: the renewal model takes every repair as good as new; the others estimate how much it restores.",
};
const MEMORY = [
  { value: "1", label: "The last repair" },
  { value: "2", label: "The last 2 repairs" },
  { value: "3", label: "The last 3 repairs" },
  { value: "all", label: "Every repair" },
];

// Short blurbs under the model dropdown (keyed by recurrent model id).
const MODEL_DESC = {
  crow_amsaa: "NHPP power-law (Crow-AMSAA) — the standard reliability-growth model. β below 1: failures come slower over time; above 1, faster.",
  duane: "Duane growth model — cumulative MTBF against time as a power law. Fitted by maximum likelihood (not a straight line through the Duane plot), so its curve matches Crow-AMSAA's.",
  hpp: "Homogeneous Poisson — a constant failure rate with no trend; the null model.",
  cox_lewis: "Cox-Lewis log-linear NHPP — the rate changes by a fixed proportion per unit time. β above 0: failures come faster over time; below 0, slower.",
  goel_okumoto: "Goel-Okumoto software reliability growth — a finite number of faults, each found at the same rate as testing goes on. Gives the faults left and the testing to find 95% of them.",
  yamada_delayed_s: "Yamada delayed S-shaped software growth — faults are found slowly at first, then faster, then tail off. Gives the faults left.",
  inflection_s: "Inflection S-shaped software growth — between Goel-Okumoto and an S-shaped curve, with one more parameter. Gives the faults left; needs more failures found.",
  musa_okumoto: "Musa-Okumoto software growth — each failure fixed lowers the rate by the same proportion, and failures never quite stop. Gives the failure rate now, but no faults-left total.",
  jelinski_moranda: "Jelinski-Moranda fault count — a whole number of faults, each found at the same rate; the rate steps down at each fix. One test campaign. Gives the faults left, with likelihood-ratio bounds.",
  littlewood_verrall: "Littlewood-Verrall — each time between failures has its own uncertain rate, falling on average; a fix can leave the software better or worse. One test campaign. Gives the failure rate and the mean time to the next failure, no faults-left total.",
};
// How the failures are recorded: each failure's time, or counts found at inspections (panel counts).
const RECORDED = [
  { value: "times", label: "Each failure's time" },
  { value: "inspections", label: "Counts at inspections" },
];
const RECORDED_DESC = {
  times: "One row per failure (or end of record): the system and its age or test time at the failure.",
  inspections: "One row per inspection: the system, the time of the inspection (x) and how many failures it found since the one before (n, 0 counts too). Only minimal-repair models fit counts: the failure times themselves aren't known.",
};

const STEPS = ["Source", "Model", "Result"];
// What a repairable fit takes from a dataset's reading (the rest shown quieter).
const USES = ["x", "c", "n", "tl", "tr", "i", "e"];

// New recurrent-event (repairable-system) model, as a 3-step wizard that mirrors
// the life-data fit flow: (1) pick a saved dataset, or upload a file (saved as
// a dataset first, with how its columns are read), (2) choose a growth model
// and fit, the columns read as the dataset's reading says, (3) review the
// fit, name it, and save.
export default function RecurrentNewPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  // ?start=trials or ?start=params (Test planning's links) goes straight to that way of building one.
  const [mode, setMode] = useState(() => (["trials", "params"].includes(params.get("start")) ? params.get("start") : null)); // null | "data" | "trials" | "params"
  const [step, setStep] = useState(1);

  const [modelOpts, setModelOpts] = useState([]);
  const [datasets, setDatasets] = useState(null); // null while the list loads

  // An uploaded file, while it is saved as a dataset (NewDatasetModal).
  const [file, setFile] = useState(null);
  const [datasetId, setDatasetId] = useState(null);
  const [sourceName, setSourceName] = useState("");
  const [detail, setDetail] = useState(null); // the dataset (getDataset)
  const [model, setModel] = useState("crow_amsaa");
  const [baselines, setBaselines] = useState([]);
  const [renewalDists, setRenewalDists] = useState([]);
  const [options, setOptions] = useState({});
  // Observation gaps: window columns (ws, we) or windows typed in (#65).
  const [gaps, setGaps] = useState({ ws: "", we: "" });
  const [windows, setWindows] = useState("");
  // When the record ended (one number for every system with no end of record
  // of its own); blank: each system ends at its last failure.
  const [recordEnd, setRecordEnd] = useState("");
  // Or each system's own end ({ system: text }), where they ran to different times.
  const [ownOn, setOwnOn] = useState(false);
  const [ownEnds, setOwnEnds] = useState({});
  // Systems that never failed, so have no row in the log: how many.
  const [eventFree, setEventFree] = useState("");
  // Ids typed two ways ("412", "SN 00412") read as one system; the ones the last fit found.
  const [sameIds, setSameIds] = useState(false);
  const [twoWays, setTwoWays] = useState([]);
  // Which systems: every one (the fleet), or only some, fitted by themselves.
  const [someOnly, setSomeOnly] = useState(false);
  const [systems, setSystems] = useState([]);
  const [allSystems, setAllSystems] = useState(null); // the dataset's system ids, once read
  // Each failure's downtime (hours) and cost columns, for the per-system totals.
  const [costs, setCosts] = useState({ downtime: "", cost: "" });
  // Each failure's time, or counts found at inspections (panel counts).
  const [recorded, setRecorded] = useState("times");
  const panel = recorded === "inspections";

  const [error, setError] = useState(null);
  // The error a fit ended in, for ErrorNotice's Try again when it never got an answer ("Failed to
  // fetch") or failed on the server (SWR-J08): offered only while that error is the one on screen.
  const [retry, setRetry] = useState(null);
  const [loading, setLoading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef(null);

  const [result, setResult] = useState(null); // { dataset_id, results }
  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);
  const room = usePlaces("models"); // the Free plan's places

  useEffect(() => {
    getRecurrentOptions().then((o) => {
      setModelOpts(o.models || []);
      setBaselines(o.baselines || []);
      setRenewalDists(o.renewal_dists || []);
    }).catch(() => {});
    listDatasets().then((d) => setDatasets(d.datasets || [])).catch(() => setDatasets([]));
  }, []);

  // How the dataset's columns are read (kept with it): the fit's columns come
  // from there. A dataset saved before readings whose newest repairable model
  // read its columns starts from that model's columns.
  const rd = useDatasetReading(detail);
  const kept = useMemo(
    () => (detail && rd.source === "guessed" && !detail.reading_kept ? savedRecurrentMapping(detail.last_recurrent_mapping, rd.cols?.columns) : null),
    [detail, rd.source, rd.cols],
  );
  const reading = useMemo(
    () => (kept ? readingWithRecurrentMapping(rd.reading, kept, rd.facts, rd.nRows) : rd.reading),
    [kept, rd.reading, rd.facts, rd.nRows],
  );
  const derived = useMemo(
    () => recurrentMappingFromReading(reading, rd.facts, rd.nRows),
    [reading, rd.facts, rd.nRows],
  );
  // "Fit another model" reads the columns as the model it starts from did, so the two compare: for this fit
  // only, where the dataset's own reading is another.
  const [asFitted, setAsFitted] = useState(null);
  useEffect(() => {
    if (!asFitted || !rd.reading || rd.cols == null) return;
    setAsFitted(null);
    const as = readingWithRecurrentMapping(rd.reading, savedRecurrentMapping(asFitted, rd.cols.columns), rd.facts, rd.nRows);
    const read = (r) => JSON.stringify(recurrentMappingFromReading(r, rd.facts, rd.nRows));
    if (read(as) !== read(rd.reading)) rd.useOnce(as);
  }, [asFitted, rd]);
  const unit = derived?.unit || "";

  const modelEntry = modelOpts.find((m) => m.id === model);
  const modelName = model === "best" ? "best model" : modelEntry?.name || "model";
  const family = model === "best" ? "best" : modelEntry?.family || "nhpp";
  // Counts at inspections fit the minimal-repair models only, and not the one-campaign fault-count ones.
  const families = panel ? FAMILIES.filter((f) => f.value === "nhpp" || f.value === "best") : FAMILIES;
  const familyModels = modelOpts.filter((m) => (m.family || "nhpp") === family && !(panel && m.fault_count));
  const pickRecorded = (v) => {
    setRecorded(v);
    if (v !== "inspections") return;
    const entry = modelOpts.find((m) => m.id === model);
    if (model !== "best" && ((entry?.family || "nhpp") !== "nhpp" || entry?.fault_count)) setModel("crow_amsaa");
    setOptions({});
  };
  const pickFamily = (fam) => {
    if (fam === "best") { setModel("best"); setOptions({}); return; }
    const first = modelOpts.find((m) => (m.family || "nhpp") === fam);
    if (first) setModel(first.id);
    setOptions({});
  };
  // What's sent: the reading's columns; its covariates (Z) for the covariate
  // models only; the gaps, when given.
  const map = useMemo(() => {
    if (!derived) return { i: "", x: "" };
    const m = family === "regression" ? recurrentWithCovariates(derived.mapping, reading) : derived.mapping;
    if (panel) return { ...m, panel: true };
    return {
      ...m, ...(gaps.ws ? { ws: gaps.ws } : {}), ...(gaps.we ? { we: gaps.we } : {}),
      ...(costs.downtime ? { downtime: costs.downtime } : {}), ...(costs.cost ? { cost: costs.cost } : {}),
    };
  }, [derived, family, reading, gaps, costs, panel]);
  const chosen = useMemo(() => (someOnly ? systems : []), [someOnly, systems]);
  // Proportional intensity needs covariates; gaps only the Poisson processes.
  const hasWindows = !!(map.ws && map.we) || !!windows.trim();
  const modelBlock = family === "regression" && !(map.z || []).length
    ? "This dataset's reading has no covariates (Z) for the failure rate to depend on: Change the reading to add them."
    : family !== "nhpp" && family !== "best" && hasWindows
    ? "Observation windows work with the minimal-repair models only: clear them under Gaps in the records, or pick one of those."
    : null;

  // An uploaded file is saved as a dataset first, through the upload's own
  // screen (how its columns are read), then the fit goes on from it.
  const pickFile = (picked) => {
    if (!picked) return;
    setError(null);
    setFile(picked);
  };
  const onCreated = (ds) => {
    setFile(null);
    if (!ds?.id) return;
    setDatasets((cur) => [ds, ...(cur || []).filter((d) => d.id !== ds.id)]);
    pickDataset(ds);
  };

  const pickDataset = async (d) => {
    setDatasetId(d.id);
    setSourceName(d.name);
    setResult(null);
    setError(null);
    setLoading(true);
    try {
      const full = await getDataset(d.id);
      if (!d.name) setSourceName(full.name || "dataset");
      setDetail(full);
      setGaps({ ws: "", we: "" });
      setWindows("");
      setRecordEnd("");
      setOwnOn(false);
      setOwnEnds({});
      setEventFree("");
      setSameIds(false);
      setTwoWays([]);
      setSomeOnly(false);
      setSystems([]);
      setAllSystems(null);
      setCosts({ downtime: "", cost: "" });
      setRecorded("times");
      setStep(2);
      return full;
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  };

  // ?dataset=<id> (a dataset page's "Fit a repairable model") starts on that
  // dataset, at the Model step.
  const startDataset = params.get("dataset");
  // ?from=<model id> (a saved model's "Fit another model") starts on that
  // model's data and settings, its end of record included; &system=<id>…
  // ("Fit alone") with only those systems chosen.
  const startFrom = params.get("from");
  const started = useRef(false);
  useEffect(() => {
    if ((!startDataset && !startFrom) || started.current) return;
    started.current = true;
    setMode("data");
    if (!startFrom) {
      pickDataset({ id: startDataset, name: "" });
      return;
    }
    const wanted = params.getAll("system");
    getRecurrentModel(startFrom).then(async (src) => {
      if (!src?.dataset_id) throw new Error("That model has no data to fit again: it was made from parameters.");
      const full = await pickDataset({ id: src.dataset_id, name: "" });
      if (!full) return;
      const spec = src.spec || {};
      if (spec.model_id) setModel(spec.model_id);
      if (spec.options) setOptions(spec.options);
      if (spec.record_end && typeof spec.record_end === "object") {
        setOwnOn(true);
        setOwnEnds(Object.fromEntries(Object.entries(spec.record_end).map(([sid, v]) => [sid, String(v)])));
      } else if (spec.record_end != null) setRecordEnd(String(spec.record_end));
      if (spec.windows && typeof spec.windows === "object") {
        setWindows(Object.entries(spec.windows).flatMap(([sid, spans]) => (spans || []).map(([a, b]) => `${sid}, ${a}, ${b}`)).join("\n"));
      }
      const m = spec.mapping || {};
      if (m.event_free && !wanted.length) setEventFree(String(m.event_free));
      setSameIds(!!m.same_ids || params.get("same_ids") === "1");
      setTwoWays((src.results?.warnings || []).find((w) => w.systems && /^systems_/.test(w.id))?.systems || []);
      setAsFitted({ mapping: m, unit: spec.unit });
      setCosts({ downtime: m.downtime || "", cost: m.cost || "" });
      setRecorded(m.panel ? "inspections" : "times");
      // Without a system named ("Fit another model"), every system the model covers.
      const chosenThen = wanted.length ? wanted : spec.systems || [];
      setSomeOnly(chosenThen.length > 0);
      setSystems(chosenThen);
    }).catch((err) => setError(err));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [startDataset, startFrom]);

  // The dataset's system ids, read when "Only some" is chosen (every row, a
  // page at a time).
  useEffect(() => {
    if (!(someOnly || ownOn) || !datasetId || !map.i || allSystems) return;
    let gone = false;
    (async () => {
      const ids = new Set();
      for (let offset = 0, pages = 0; pages < 50; pages += 1) {
        const w = await getDatasetRows(datasetId, { offset, limit: 1000 });
        systemIds(w.columns, w.rows, map.i).forEach((sid) => ids.add(sid));
        offset += (w.rows || []).length;
        if (!(w.rows || []).length || offset >= (w.n_rows || 0)) break;
      }
      if (!gone) setAllSystems([...ids].sort((a, b) => a.localeCompare(b, undefined, { numeric: true })));
    })().catch((err) => { if (!gone) setError(err); });
    return () => { gone = true; };
  }, [someOnly, ownOn, datasetId, map.i, allSystems]);
  // Another item column: its ids are other systems.
  const readFrom = useRef(null);
  useEffect(() => {
    if (readFrom.current && readFrom.current !== map.i) setAllSystems(null);
    readFrom.current = map.i;
  }, [map.i]);

  // First guesses for the downtime and cost columns, once per dataset.
  const guessedFor = useRef(null);
  useEffect(() => {
    const cols = rd.cols?.columns;
    if (!datasetId || !cols || guessedFor.current === datasetId) return;
    guessedFor.current = datasetId;
    if (startFrom) return; // the model's own columns
    const used = ["i", "x", "c", "n", "tl", "tr", "mode", "ws", "we"].map((k) => map[k]).filter(Boolean);
    setCosts(guessCostColumns(cols, used));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [datasetId, rd.cols]);

  // Counts at inspections by default when the mapped data is counts (a count
  // column with 0 counts, or named like counts found per period, and no
  // status or end of record), once per dataset (SWR-J06, SWR-J07).
  const recordedFor = useRef(null);
  useEffect(() => {
    if (!datasetId || !derived || recordedFor.current === datasetId) return;
    recordedFor.current = datasetId;
    if (startFrom) return; // the model's own setting
    if (looksLikeCounts(derived.mapping, rd.facts)) pickRecorded("inspections");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [datasetId, derived]);

  // x named like gaps and falling within a system: probably the times between
  // failures (SWR-J04). Asked, never changed silently: "Sum the gaps" saves a
  // new dataset with the gaps summed within each system, and fits from it.
  const gapsLikely = !panel && !!detail && looksLikeGaps(map.x, map.i, detail.preview_columns, detail.preview, !!detail.same_items);
  const [summing, setSumming] = useState(false);
  const [sumError, setSumError] = useState(null);
  const [added, setAdded] = useState(""); // the dataset made here by adding the gaps up
  const sumGaps = async () => {
    setSumming(true);
    setSumError(null);
    try {
      const name = `${sourceName || "Dataset"} (gaps summed)`;
      // Added up before (this dataset opened here again): that one, not another copy.
      const before = (datasets || []).find((d) => d.name === name && d.n_rows === detail.n_rows);
      if (before) {
        setAdded(before.id);
        await pickDataset(before);
        return;
      }
      const all = [];
      let columns = [];
      for (let offset = 0, pages = 0; pages < 50; pages += 1) {
        const w = await getDatasetRows(datasetId, { offset, limit: 1000 });
        columns = w.columns || columns;
        all.push(...(w.rows || []));
        offset += (w.rows || []).length;
        if (!(w.rows || []).length || offset >= (w.n_rows || 0)) break;
      }
      const { file: summed, column } = summedGapsFile(columns, all, map.x, map.i, `${sourceName || "dataset"} gaps summed.csv`);
      const next = { ...readingPayload(reading), x: column };
      const ds = await uploadDataset(summed, name, false, null, next);
      setAdded(ds.id);
      onCreated(ds);
    } catch (err) {
      setSumError(err);
    } finally {
      setSumming(false);
    }
  };

  // Gaps the app itself made from the file's dates: added up without asking, while the plan has room to spare for
  // the dataset that makes. For its last place, or with none, the question below is asked.
  const setsRoom = usePlaces("datasets");
  const addedFor = useRef(null);
  const addUp = step === 2 && gapsLikely && madeGaps(map.x) && !rd.editing && !rd.readOnly && setsRoom.known && !setsRoom.hit && !setsRoom.last && datasets != null
    // Not while the dataset this makes is loading: the columns still read are the old one's, and it would be done twice.
    && !loading && detail?.id === datasetId && added !== datasetId;
  useEffect(() => {
    if (!addUp || addedFor.current === datasetId) return;
    addedFor.current = datasetId;
    sumGaps();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [addUp, datasetId]);

  const onDrop = (e) => {
    e.preventDefault();
    setDragging(false);
    pickFile(e.dataTransfer.files?.[0]);
  };

  // What the reading lacks for this model (no i), else the fit's own checks
  // on its columns; the missing end of record is said without stopping it.
  const missing = derived?.missing || null;
  // A typed end of test stands in for an end-of-record column, so it's
  // offered only when none is mapped.
  const askEnd = !map.tr && !panel;
  const systemCount = map.i ? rd.facts?.[map.i]?.nUnique ?? 0 : 0;
  const ownSystems = useMemo(
    () => (allSystems ? allSystems.filter((sid) => !chosen.length || chosen.includes(sid)) : null), [allSystems, chosen]);
  const own = askEnd && ownOn && map.i ? ownRecordEnds(ownEnds, ownSystems) : null;
  const endTyped = !askEnd ? "" : own ? own.ends || "" : recordEnd;
  // A number of systems with no failures: only where each was watched from the start to the one end.
  const canAddFree = askEnd && !!map.i && !own && !someOnly && !hasWindows && !map.tl && family !== "regression";
  const freeIssue = canAddFree ? eventFreeIssue(eventFree) : null;
  const fitMap = useMemo(() => ({
    ...map, ...(sameIds && map.i ? { same_ids: true } : {}), ...(canAddFree && Number(eventFree) > 0 ? { event_free: Number(eventFree) } : {}),
  }), [map, sameIds, canAddFree, eventFree]);
  // The day the times count from, where the data's dates run beside them: the end as a date.
  const countsFrom = askEnd && detail ? countStart(detail.preview_columns || detail.columns, detail.preview, map.x, unit) : null;
  const endIssue = own ? null : recordEndIssue(endTyped);
  // The dataset's own end of record (its reading) is the fit's end of test when none is typed here.
  const datasetEnd = askEnd && reading?.record_end > 0 ? reading.record_end : null;
  const mapIssues = missing ? [] : recurrentIssues(map, panel ? "" : windows, own ? "each its own" : endTyped, datasetEnd);
  const blocking = mapIssues.filter((i) => !i.note);
  const readingValid = !!derived && !missing && blocking.length === 0;
  const fitBlock = !readingValid
    ? "First fix how the columns are read: Change the reading."
    : rd.editing ? "First save or cancel the change to the reading."
    : endIssue ? "First fix when the record ended, or leave it empty."
    : own && ownSystems == null ? "Reading the systems…"
    : own?.issue ? own.issue
    : freeIssue ? "First fix how many systems had no failures, or leave it empty."
    : Number(fitMap.event_free) > 0 && !String(endTyped).trim() && !datasetEnd && !map.c ? "Say when the record ended: the systems with no failures ran to it."
    : someOnly && !systems.length ? "Pick the systems to fit, or choose Every system."
    : modelBlock;

  // ``same``: the answer to "one system typed two ways?" given beside the result, which fits again with it.
  const onFit = async (same = null) => {
    if (!datasetId || fitBlock) return;
    const mapping = typeof same === "boolean" ? { ...fitMap, same_ids: same } : fitMap;
    if (typeof same === "boolean") setSameIds(same);
    setLoading(true);
    setError(null);
    try {
      const res = await fitRecurrent(null, { datasetId, mapping, model, unit, options, windows: panel ? "" : windows, recordEnd: endTyped, systems: chosen });
      setResult(res);
      setTwoWays((res.results?.warnings || []).find((w) => w.systems && /^systems_/.test(w.id))?.systems || []);
      const src = (sourceName || "dataset").replace(/\.csv$/i, "");
      const only = chosen.length ? ` (${chosen.length === 1 ? chosen[0] : `${chosen.length} systems`})` : "";
      setName(`${res.results?.model?.name || modelName} — ${src}${only}`);
      setStep(3);
    } catch (err) {
      setError(err);
      setRetry({ error: err });
    } finally {
      setLoading(false);
    }
  };

  // ``view`` (Plan ahead's "Save to plan ahead", SWR-J03): the saved model opens at that Plan ahead view.
  const onSave = async (view = null) => {
    if (saving) return;
    if (!name.trim()) {
      setError("Give the model a name to save it.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const saved = await saveRecurrentModel(name.trim(), null, {
        datasetId: result.dataset_id || datasetId, mapping: fitMap, model, unit, options, windows: panel ? "" : windows,
        recordEnd: endTyped,
        systems: chosen,
      });
      leave.current.kept = result;
      navigate(`/models/recurrent/${saved.id}${typeof view === "string" ? `?tab=${encodeURIComponent(view)}` : ""}`);
    } catch (err) {
      setError(err);
      setSaving(false);
    }
  };

  // Leaving for another page with a fit not saved, or options chosen, asks first, as the life fit does.
  const confirmLeave = useConfirm();
  const leave = useRef({ kept: null });
  leave.current = { ...leave.current, step: step + 1, result, fitOpts: options };
  useLeaveGuard(() => fitLeaveDirty(leave.current), () => confirmLeave(FIT_LEAVE_CONFIRM));

  // Back from step 1 returns to the build-mode choice; from Result to Model.
  const goBack = () => {
    setError(null);
    if (step === 1) return setMode(null);
    setStep((s) => s - 1);
  };

  // One machine's record: nothing to choose between systems, and the usual model is a line to open, not a form to
  // read first. Anything but the usual one is in view.
  const oneSystem = !!map.i && rd.facts?.[map.i]?.nUnique === 1;
  const usual = model === "crow_amsaa" && recorded === "times";
  const foldModel = (choices) => (!oneSystem ? choices : (
    <ResultDetails open={!usual} summary={usual ? "How it's modelled: a repair puts it back as it was just before (Crow-AMSAA)" : "How it's modelled"}>
      <div className="stack gap-3">{choices}</div>
    </ResultDetails>
  ));

  const stepper = (
    <div className="steps">
      {STEPS.map((label, i) => {
        const n = i + 1;
        return (
          <span className="step-wrap" key={label}>
            {i > 0 && <span className="sep" />}
            <span className={`step${step === n ? " active" : ""}`}>
              <span className="dot">{n}</span>
              {label}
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
        <span className="text-muted m-0">Pick a saved dataset, or upload a CSV or Excel file, to continue</span>
      </>
    );
  } else if (step === 2) {
    nav = (
      <>
        <button className="secondary" onClick={goBack} disabled={loading}>Back</button>
        <button onClick={() => onFit()} disabled={loading || !!fitBlock}>{loading ? "Fitting…" : `Fit ${modelEntry?.short || modelName}`}</button>
        {fitBlock && !loading && <InlineError as="span" warning className="ds-next-why">{fitBlock}</InlineError>}
        {loading && model !== "crow_amsaa" && (
          <span className="text-muted m-0" role="status">
            The fit check refits this model up to 200 times: allow 10–30 seconds.
          </span>
        )}
      </>
    );
  } else {
    nav = (
      <>
        <button className="secondary" onClick={goBack} disabled={saving}>Back</button>
        <Button onClick={onSave} disabled={!!room.hit || !name.trim() || saving} reason={capReason("models", room.hit) || null}>{saving ? "Saving…" : "Save model"}</Button>
      </>
    );
  }

  return (
    <div className="app">
      <PageHeader
        crumbs={[{ label: "Models", to: "/models" }, { label: "Repairable", to: "/models/recurrent" }]}
        title={mode === "data" ? "Fit to event data"
          : mode === "trials" ? "Success or failure trials"
          : mode === "params" ? "From parameters"
          : "New repairable model"}
        meta={mode === "data" ? "Pick the failure log of one machine or a fleet, fit how its failures come over time, then save it."
          : mode === "trials" ? "How a design's reliability grows from one version to the next, and what the next ones would be."
          : mode === "params" ? "A model with no data, for reliability-growth planning and repair-vs-replace decisions."
          : "How do you want to build the model?"}
      />
      <NewCapNotice kind="models" can="make one and see its results here" />

      {mode === null && (
        <Card>
          <ChoiceTile label="How do you want to build the model?" columns={3} moveOnly value={null} onChange={setMode}
                      options={[
                        { value: "data", title: "Fit to event data",
                          body: "Get the MTBF of equipment that is repaired and runs again, and whether its failures are coming "
                            + "faster or slower; or, from the defects found in software testing, how many are left and when "
                            + "to release. Upload the log or pick a saved dataset: it fits an MCF and a growth "
                            + "model, with confidence bounds, trend tests and a goodness-of-fit test." },
                        { value: "trials", title: "Success or failure trials",
                          body: "A design tried and changed, tried and changed: firings, launches or starts that work or don't. "
                            + "Type or paste each version's trials and failures. It fits a growth model and gives each "
                            + "version's reliability, now and for the next ones." },
                        { value: "params", title: "From parameters",
                          body: "No data. Enter a growth model's α and β, or a growth plan's starting MTBF and growth rate. "
                            + "For reliability-growth planning and repair-vs-replace decisions." },
                      ]} />
        </Card>
      )}

      {mode === "trials" && (
        <RecurrentTrialsPanel
          onCreated={(m, view) => navigate(`/models/recurrent/${m.id}${view ? `?tab=${encodeURIComponent(view)}` : ""}`)}
          onBack={() => setMode(null)}
        />
      )}

      {mode === "params" && (
        <RecurrentParamsPanel
          onCreated={(m) => navigate(`/models/recurrent/${m.id}`)}
          onBack={() => setMode(null)}
        />
      )}

      {mode === "data" && (
      <Card className="fit-flow">
        <div className="fit-flow-head">{stepper}</div>
        {step === 1 && (
          <>
            <DataSourceStep
              kind="repairable"
              datasets={datasets}
              onUse={pickDataset}
              busy={loading}
              upload={(
                <>
            <div
              className={`dropzone${dragging ? " dragging" : ""}`}
              onClick={() => inputRef.current?.click()}
              onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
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
                <span className="dz-big">Reading the dataset…</span>
              ) : file ? (
                <span className="dz-big filename">{file.name}</span>
              ) : (
                <span className="dz-big">Drop a CSV or Excel file here or <strong>click to browse</strong></span>
              )}
              <span className="dz-hint">one row per failure (or fault found): system · its age or test time at the failure · optional end of record; or one row per inspection: system · inspection time · failures found; or one row per block of trials: trials so far · failures in the block</span>
              <input ref={inputRef} type="file" accept={`.csv,text/csv,${SPREADSHEET_ACCEPT}`} hidden
                     onChange={(e) => { pickFile(e.target.files?.[0]); e.target.value = ""; }} />
            </div>
                </>
              )}
            />
          </>
        )}

        {file && (
          <NewDatasetModal title="Save the file as a dataset" initialFile={file} initialName={fileStem(file.name)}
                           withMeasurements={false} repairable onCreated={onCreated} onClose={() => setFile(null)} />
        )}

        {step === 2 && detail && reading && (
          <div className="fit-step">
            <ReadingSummary name={sourceName} reading={reading} source={rd.source} kind="events"
                            use={family === "regression" ? [...USES, "z"] : USES}
                            note={codedStatusNote(derived?.status)}
                            onChange={rd.editing ? null : () => rd.setDraft(reading)}
                            onConfirm={() => rd.keep(reading)} confirming={rd.saving} readOnly={rd.readOnly} />
            <ReadingChange name={sourceName} rd={rd} need={["i"]} events />
            {!rd.editing && <ErrorNotice error={rd.error} />}
            {missing ? (
              <div className="xcn-below" role="status">
                <p className="xcn-issue m-0">{missing}</p>
                {!rd.editing && (
                  <button type="button" className="secondary" style={{ alignSelf: "flex-start" }}
                          onClick={() => rd.setDraft(reading)}>Change the reading</button>
                )}
              </div>
            ) : mapIssues.length > 0 && (
              <div className="xcn-below">
                {mapIssues.map((i) => (
                  <p key={i.text} className={"xcn-issue" + (i.note ? " xcn-note" : "")} role="status">
                    {i.text}{!i.note && " Change the reading to fix it."}
                  </p>
                ))}
              </div>
            )}
            {addUp && !sumError && <Loading inline as="p" label="Adding up the days from each failure to the next…" />}
            {added && added === datasetId && (
              <p className="text-muted m-0" role="status">
                The times between failures were added up. That&rsquo;s this dataset; the one it came from is as it was.
              </p>
            )}
            {!missing && !rd.editing && fromFirstFailure(map.x) && (
              <p className="m-0">
                <b>Counted from:</b> {oneSystem || !map.i ? `${countsFrom != null ? `${formatDate(dayOfTime(0, countsFrom))}, ` : ""}the first failure` : "each system's first failure"},
                {" "}which is day 0. The {formatCount(detail.n_rows)} failures after {oneSystem || !map.i ? "it" : "them"} are fitted.
              </p>
            )}
            {!missing && !rd.editing && gapsLikely && (!addUp || sumError) && (
              <Callout tone="warning" role={null} title={`Does x (“${map.x}”) hold the times between failures?`}
                       actions={<button type="button" className="secondary" onClick={sumGaps} disabled={summing}>
                         {summing ? "Summing…" : "Sum the gaps"}</button>}>
                Its values go up and down within a system. A repairable fit reads x as
                each failure&rsquo;s time, counted from the start. If the column holds gaps, Sum the gaps saves a new
                dataset with them added up within each system, and fits from it; this dataset stays as it is.
                {sumError && <ErrorNotice error={sumError} inline />}
              </Callout>
            )}
            {!missing && !rd.editing && (
              <>
            {askEnd && (
              <RecurrentRecord unit={unit}
                               end={{ value: recordEnd, set: setRecordEnd, issue: endIssue, dataset: datasetEnd, countsFrom, countsSaid: fromFirstFailure(map.x) }}
                               own={{ on: ownOn, set: setOwnOn, values: ownEnds, setValues: setOwnEnds, systems: ownSystems, count: systemCount }}
                               free={canAddFree ? { value: eventFree, set: setEventFree } : null} />
            )}
            {(sameIds || twoWays.length > 0) && map.i && (
              <Checkbox checked={sameIds} onChange={(e) => setSameIds(e.target.checked)}
                        label={<>Read ids typed two ways as one system{twoWays.length > 0 && <span className="text-muted">: {twoWays.map((g) => g.map((id) => `“${id}”`).join(" and ")).join("; ")}</span>}</>} />
            )}
            {/* One stream of events, or one system in the data: nothing to choose between. */}
            {!map.one_stream && (!oneSystem || someOnly) && <Field label="Which systems" as="fieldset"
                   help="Every system fits one model to the whole fleet. Only some fits the chosen systems by themselves, for example one that fails more than the rest.">
              <SegmentedControl label="Which systems" value={someOnly ? "some" : "all"}
                                onChange={(v) => setSomeOnly(v === "some")}
                                options={[{ value: "all", label: "Every system" }, { value: "some", label: "Only some" }]}
                                style={{ alignSelf: "flex-start", maxWidth: "100%" }} />
              {someOnly && (
                allSystems == null ? <Loading inline as="p" label="Reading the systems…" /> : (
                  <span className="chip-row" role="group" aria-label="Systems to fit">
                    {allSystems.map((sid) => (
                      <Chip key={sid} tone={systems.includes(sid) ? "accent" : "neutral"}
                            onClick={() => setSystems((cur) => toggleSystem(cur, sid))} aria-pressed={systems.includes(sid)}
                            title={systems.includes(sid) ? `Leave ${sid} out` : `Fit ${sid}`}>
                        {systems.includes(sid) ? "✓ " : "+ "}{sid}
                      </Chip>
                    ))}
                  </span>
                )
              )}
              {someOnly && allSystems != null && (
                <p className="text-muted m-0">
                  {systems.length ? `${systems.length} of ${allSystems.length} systems chosen.` : "None chosen yet."}
                </p>
              )}
            </Field>}
            {foldModel(<>
            <Field label="How the failures are recorded" as="fieldset" help={RECORDED_DESC[recorded]}>
              <SegmentedControl label="How the failures are recorded" value={recorded} onChange={pickRecorded}
                                options={RECORDED} style={{ alignSelf: "flex-start", maxWidth: "100%" }} />
            </Field>
            <p className="text-muted">Choose how repairs work, then the model to fit to the fleet's event history.</p>
            <SegmentedControl options={families} value={family} onChange={pickFamily} label="Kind of model"
                              style={{ alignSelf: "flex-start", maxWidth: "100%" }} />
            <p className="text-muted m-0">{FAMILY_DESC[family]}</p>
            {family !== "best" && (
            <div style={{ width: 320, maxWidth: "100%" }}>
              <Field label="Model">
                <Select value={model} onChange={(v) => { setModel(v); setOptions({}); }}
                        options={familyModels.map((m) => ({ value: m.id, label: m.name }))} />
              </Field>
            </div>
            )}
            {(MODEL_DESC[model] || modelEntry?.desc) && (
              <p className="text-muted m-0">
                {MODEL_DESC[model] || modelEntry.desc}
                {MODEL_DESC[model] && <RefLink entryId={model} label="What is this growth model?" />}
              </p>
            )}
            {model === "renewal" && renewalDists.length > 0 && (
              <div style={{ width: 320, maxWidth: "100%" }}>
                <Field label="Time between failures">
                  <Select value={options.dist || "weibull"} ariaLabel="Distribution of the time between failures"
                          onChange={(v) => setOptions((o) => ({ ...o, dist: v }))}
                          options={renewalDists.map((d) => ({ value: d.id, label: d.name }))} />
                </Field>
              </div>
            )}
            {(model === "ara" || model === "ari") && (
              <p className="text-muted m-0">
                Each repair acts on{" "}
                <b>{(MEMORY.find((m) => m.value === String(options.m ?? (model === "ara" ? "2" : "1")))?.label || "").toLowerCase()}</b>
                {options.m == null ? " (the default)" : ""}: change it under Advanced.
              </p>
            )}
            {(model === "pi_nhpp" || model === "ari" || model === "ara") && (
              <ResultDetails summary="Advanced">
                <div className="row" style={{ gap: 12, flexWrap: "wrap", margin: 0 }}>
                  {(model === "pi_nhpp" || model === "ari") && (
                    <div style={{ width: 220 }}>
                      <Field label="Baseline failure rate">
                        <Select value={options.baseline || "crow_amsaa"}
                                onChange={(v) => setOptions((o) => ({ ...o, baseline: v }))}
                                options={baselines.map((b) => ({ value: b.id, label: b.name }))} />
                      </Field>
                    </div>
                  )}
                  {(model === "ara" || model === "ari") && (
                    <div style={{ width: 220 }}>
                      <Field label="Each repair acts on">
                        <Select value={String(options.m ?? (model === "ara" ? "2" : "1"))}
                                onChange={(v) => setOptions((o) => ({ ...o, m: v }))} options={MEMORY} />
                      </Field>
                    </div>
                  )}
                </div>
              </ResultDetails>
            )}
            </>)}
            {!panel && (
            <>
            <ResultDetails summary="Downtime and cost (optional)" open={!!(costs.downtime || costs.cost)}>
              <p className="text-muted m-0">
                Columns with each failure's hours stopped and its cost: the Data tab then totals them for each system.
              </p>
              <div className="row" style={{ gap: 12, flexWrap: "wrap", margin: 0 }}>
                <div style={{ width: 220, maxWidth: "100%" }}>
                  <Field label="Downtime (hours)">
                    <Select value={costs.downtime} onChange={(v) => setCosts((c) => ({ ...c, downtime: v }))}
                            ariaLabel="Downtime column"
                            options={[{ value: "", label: "None" }, ...(rd.cols?.columns || [])]} />
                  </Field>
                </div>
                <div style={{ width: 220, maxWidth: "100%" }}>
                  <Field label="Cost">
                    <Select value={costs.cost} onChange={(v) => setCosts((c) => ({ ...c, cost: v }))}
                            ariaLabel="Cost column"
                            options={[{ value: "", label: "None" }, ...(rd.cols?.columns || [])]} />
                  </Field>
                </div>
              </div>
            </ResultDetails>
            <ResultDetails summary="Gaps in the records (optional)" open={!!(gaps.ws || gaps.we) || !!windows.trim()}>
              <RecurrentMore columns={rd.cols?.columns || []} mapping={{ ...map, ...gaps }} covariates={false}
                             onChange={(m) => setGaps({ ws: m.ws || "", we: m.we || "" })}
                             windows={windows} onWindowsChange={setWindows} />
            </ResultDetails>
            </>
            )}
            {modelBlock && <p className="text-muted m-0">{modelBlock}</p>}
              </>
            )}
          </div>
        )}

        {step === 3 && result && (
          <RecurrentReview results={result.results} name={name} onName={setName} onSaveToPlan={onSave} afterFirst={fromFirstFailure(map.x)}
                           onSameIds={loading ? null : onFit} />
        )}

        <ErrorNotice error={error} onRetry={retry?.error === error ? () => onFit() : null} busy={loading} />

        {step === 3 && <LastPlaceNote last={room.last} />}
        <div className="fit-flow-foot">
          <div className="row m-0">{nav}</div>
        </div>
      </Card>
      )}
    </div>
  );
}
