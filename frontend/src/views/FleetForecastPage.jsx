import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import LoadFailed from "../components/LoadFailed.jsx";
import Plot from "../components/Plot.jsx";
import { ACCENT, INK, REFERENCE, sentence } from "../plotTheme.js";
import Select from "../components/Select.jsx";
import FleetAlertsCard from "../components/FleetAlertsCard.jsx";
import { ShareButton } from "../components/ShareDialog.jsx";
import { useAskText, useConfirm } from "../components/ConfirmProvider.jsx";
import { afterRename, changedText, deleteOrRemoveConfirm, leaveConfirm, renamePrompt } from "../confirm.js";
import { useLeaveGuard } from "../useLeaveGuard.js";
import { deleteFleet, duplicateFleet, getFleet, putFleetItems, renameFleet } from "../api.js";
import { fleetForecastCsv } from "../fleetCsv.js";
import { saveBlob } from "../download.js";
import { workspaceCurrency } from "../money.js";
import { rangeLevelText } from "../levels.js";
import Chip from "../components/ui/Chip.jsx";
import Card, { CardHeader } from "../components/ui/Card.jsx";
import PageHeader from "../components/ui/PageHeader.jsx";
import ResultSummary, { ResultDetails } from "../components/ui/ResultSummary.jsx";
import { formatCount, formatFailureChance, formatNumber, formatPercent } from "../format.js";
import { PlusIcon, itemName } from "../components/LibRows.jsx";
import { unitInText } from "../components/unitText.js";
import { convertPeriod, horizonCheck, itemsWithoutUsage, periodDays, periodsText, periodWord as periodName, usageInputValue } from "../fleetUsage.js";
import ScrollCue from "../components/ui/ScrollCue.jsx";
import FleetSparesCard from "../components/FleetSparesCard.jsx";
import FleetModelModal from "../components/FleetModelModal.jsx";
import FleetStrategyCard, { FailureCostField, FleetStrategyFields } from "../components/FleetStrategy.jsx";
import FleetItemsImport, { runningUnitsLabel, useRunningUnits } from "../components/FleetItemsImport.jsx";
import { MAX_ITEMS, mergeItems, patchSelected, removeSelected, unitTotal } from "../fleetItemsImport.js";
import { PageTitle } from "../components/usePageTitle.js";
import Loading from "../components/ui/Loading.jsx";
import { Checkbox, TextInput } from "../components/ui/Controls.jsx";
import Field from "../components/ui/Field.jsx";
import QuantityInput from "../components/ui/QuantityInput.jsx";
import Callout, { InlineError } from "../components/ui/Callout.jsx";
import EmptyState from "../components/ui/EmptyState.jsx";
import Reason from "../components/ui/Reason.jsx";
import ColumnTip from "../components/ui/ColumnTip.jsx";
import { formatDate } from "../dates.js";
import { modelChangedText } from "../modelChanged.js";
import { capReason } from "../plan.js";
import { usePlaces } from "../components/StorageCap.jsx";
import { forecastAssumptions, itemChanceText, enteredUseText, equalUseText, carriedUseText, warrantyLeftOutText } from "../fleetAssumptions.js";
import { periodBands } from "../fleetStrategy.js";
import ForecastPeriods from "../components/ForecastPeriods.jsx";
import { workspaceToday } from "../workspaceDate.js";
import { laterStart } from "../fleetUsage.js";
import { periodAxis, periodLabelError, periodLabels as datedPeriodLabels } from "../fleetPeriods.js";

const METHOD_OPTIONS = [
  { value: "renewals", label: "Failures with replacement", hint: "Failed items are replaced and can fail again — spares demand." },
  { value: "single", label: "First failures only", hint: "Each item fails at most once — which items are at risk." },
];

const RATE_SOURCE_OPTIONS = [
  { value: "manual", label: "Manual", hint: "The usage per period typed here (and per-item overrides)." },
  { value: "estimated", label: "Estimated from API readings", hint: "Each item's rate learned from timestamped meter readings." },
];

// Period labels the server can turn into wall-clock time (mirrors
// backend/services/fleet.py PERIOD_DAYS) — others can't have rates estimated.
const CALENDAR_UNITS = ["day", "week", "month", "quarter", "year"];
const isCalendarUnit = (label) => {
  const key = String(label || "").trim().toLowerCase();
  return CALENDAR_UNITS.includes(key) || (key.endsWith("s") && CALENDAR_UNITS.includes(key.slice(0, -1)));
};

const blank = (v) => v === null || v === undefined || v === "";

// A covariate value as typed: numbers go to the server as numbers.
const coerce = (field, raw) =>
  field.type === "number" && raw !== "" && !Number.isNaN(Number(raw)) ? Number(raw) : raw;

// One covariate (regression) or stress (ALT) input (#234): a number box, or
// the model's levels for a categorical covariate. Blank = the default shown.
// ``compact`` (an item's cell) shows the inherited value alone, greyed.
function CovariateInput({ field, value, placeholder, disabled, onChange, className, compact = false, ariaLabel }) {
  const inherited = blank(placeholder) ? null : compact ? String(placeholder) : `default (${placeholder})`;
  if (field.type !== "number" && (field.options || []).length) {
    return (
      <Select
        value={blank(value) ? "" : String(value)}
        ariaLabel={ariaLabel}
        onChange={(v) => onChange(v)}
        disabled={disabled}
        placeholder={inherited || "choose…"}
        options={[
          { value: "", label: inherited || "—" },
          ...field.options.map((o) => ({ value: String(o), label: String(o) })),
        ]}
      />
    );
  }
  return (
    <TextInput className={className} type={field.type === "number" ? "number" : "text"} step="any"
               size={compact ? "compact" : undefined} aria-label={ariaLabel}
               value={blank(value) ? "" : value}
               placeholder={inherited || "required"}
               disabled={disabled}
               onChange={(e) => onChange(coerce(field, e.target.value))} />
  );
}

// One fleet forecast: settings + items in local state; Save PUTs the whole
// set and returns a freshly computed forecast (never stored server-side).
export default function FleetForecastPage() {
  const { id } = useParams();
  const [fleet, setFleet] = useState(null);
  const confirm = useConfirm(); // before the early returns below: hooks run in the same order every render
  const [settings, setSettings] = useState(null);
  const [items, setItems] = useState([]);
  // What's typed now, for a save still being calculated: anything changed meanwhile is kept.
  const typed = useRef(null);
  typed.current = { items, settings };
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [conflict, setConflict] = useState(false);
  // Items and settings live only on this page until Save & forecast: a link, Back, and closing or
  // reloading the tab with them unsaved ask first.
  useLeaveGuard(() => dirty, () => confirm(leaveConfirm("forecast")));
  const askText = useAskText();
  const full = usePlaces("fleets").hit; // the Free plan's places: a duplicate needs one
  // The assumptions line opens into its form (#311); a new forecast starts open.
  const [editing, setEditing] = useState(false);
  const [pickingModel, setPickingModel] = useState(false);
  // Adding items in bulk: "paste", "file" or "model" (the model's running units).
  const [importMode, setImportMode] = useState(null);
  // Rows ticked for a change to many at once (indexes into items).
  const [selected, setSelected] = useState(() => new Set());
  const [bulk, setBulk] = useState({ current_use: "", rate: "" });
  // The last calendar period the numbers are in (months, quarters…): a change
  // of period converts the usage and counts from it, and says so.
  const [periodBasis, setPeriodBasis] = useState(null);
  const [periodNote, setPeriodNote] = useState(null);
  // What's typed in Period while it can't be taken (the horizon isn't a whole
  // number of it): shown until the box loses focus, never saved.
  const [periodDraft, setPeriodDraft] = useState(null);
  const [periodError, setPeriodError] = useState(null);
  const navigate = useNavigate();
  const runningUnits = useRunningUnits(id, !!fleet && !fleet.read_only && fleet.model_kind !== "alt", fleet?.model_id);

  const load = () => {
    getFleet(id)
      .then((f) => {
        if (!f?.id) throw new Error("Unexpected response from the server.");
        setFleet(f);
        setSettings(f.settings || {});
        setItems(f.items || []);
        setPeriodBasis(periodDays(f.settings?.period_label ?? "months") ? (f.settings?.period_label ?? "months") : null);
        setPeriodNote(null);
        setDirty(false);
        setConflict(false);
        setError(null);
        setSelected(new Set());
        setEditing((open) => open || (!f.read_only && !(f.items || []).length));
      })
      .catch((e) => setError(e.message));
  };
  useEffect(load, [id]);

  if (error && !fleet) return <div className="app"><LoadFailed header onRetry={() => { setError(null); load(); }} error={error} notFound="Forecast not found." to="/forecasts" label="See all forecasts" /></div>;
  if (!fleet || !settings) return <div className="app"><Loading card /></div>;

  const readOnly = fleet.read_only;
  // A fleet on a recurrent model: repairable items, every failure counted (#235).
  const repairable = fleet.model_kind === "recurrent";
  const forecast = fleet.forecast || {};
  const perItem = Object.fromEntries((forecast.per_item || []).map((r) => [r.id, r]));
  const unit = forecast.unit || "";
  // A regression or ALT model (#234): each item at its own covariates/stress.
  const fields = forecast.covariate_fields || [];
  const byConditions = fields.length > 0 || ["regression", "alt"].includes(fleet.model_kind);
  const fleetCovariates = settings.covariates || {};
  const fieldLabel = (f) => f.label || f.name;
  const fleetDefault = (f) => (blank(fleetCovariates[f.name]) ? f.default : fleetCovariates[f.name]);
  const modelUrl = forecast.model_url
    || (fleet.model_kind === "alt" ? `/models/alt/${fleet.model_id}`
      : repairable ? `/models/recurrent/${fleet.model_id}` : `/models/m/${fleet.model_id}`);
  const single = (settings.method || "renewals") === "single";
  // A warranty limit counts failures up to each item's warranty end: first
  // failures, or with replacements (a replacement covered for the rest of the
  // original term) when run to failure from today. Planned replacement and a
  // later start simulate on their own clock, so the limit is greyed there.
  const warrantyBlocked = repairable || single ? null
    : settings.strategy === "age" ? "Not with planned replacement: switch the strategy to run to failure"
    : laterStart(settings.start_date, workspaceToday()) ? "Not with a later start date: the horizon must start today"
    : null;
  const warrantyOn = !repairable && !warrantyBlocked && (!blank(settings.warranty_use) || !blank(settings.warranty_periods));
  const showService = warrantyOn && !blank(settings.warranty_periods);
  const nameById = Object.fromEntries(items.map((it) => [it.id, it.name]));
  // An item can stand for many identical units (a batch: 830 drives aged 12
  // months): the Units column is always there to type a count, and the card
  // counts units as well once any row stands for more than one.
  const hasCounts = items.some((it) => Number(it.count) > 1);
  const units = unitTotal(items);
  // Items with no usage never age, so the forecast would read "≈ 0": ask for
  // the usage per period instead (unsaved), or caveat a saved forecast.
  const noUsage = itemsWithoutUsage(settings, items);
  const savedNoUsage = itemsWithoutUsage(fleet.settings, fleet.items);
  // "Which items are at risk": the five most likely to fail (first failures).
  const atRisk = forecast.status === "ok" && forecast.method === "single" && !dirty
    ? [...(forecast.per_item || [])].filter((r) => r.prob_any > 0)
        .sort((a, b) => b.prob_any - a.prob_any).slice(0, 5)
    : [];

  const setSetting = (key, value) => { setSettings((s) => ({ ...s, [key]: value })); setDirty(true); };
  // A new period converts what was typed per period (usage up, counts down) so
  // the forecast covers the same span at the same usage; a label with no
  // calendar length ("cycles") is just renamed, and typing passes through
  // partial words ("quar…") without converting.
  const setPeriod = (label) => {
    // A date or a number typed here isn't a period: kept in the box with the reason, never saved.
    const bad = periodLabelError(label);
    if (bad) {
      setPeriodDraft(label);
      setPeriodError(bad);
      return;
    }
    setPeriodError(null);
    const converted = periodBasis ? convertPeriod({ ...settings, period_label: label }, items, periodBasis, label) : null;
    if (converted?.blocked) {
      // The typed horizon can't be said in the new period: keep the one typed.
      setSetting("period_label", periodBasis);
      setPeriodDraft(label);
      setPeriodNote(converted.blocked);
      return;
    }
    setPeriodDraft(null);
    if (converted) {
      const word = (l) => periodName(1, l);
      const rate = converted.settings.default_rate;
      const u = unit ? ` ${unitInText(unit)}` : "";
      setSettings(converted.settings);
      setItems(converted.items);
      setPeriodNote(Number(settings.default_rate) > 0
        ? `Converted from ${periodName(2, periodBasis)}: ${formatNumber(settings.default_rate, { sig: 6 })}${u} a ${word(periodBasis)} is ${formatNumber(rate, { sig: 6 })}${u} a ${word(label)}, over ${periodsText(converted.settings.periods, label)}. Item rates, lead time and review interval are converted too.`
        : `Converted from ${periodName(2, periodBasis)}: horizon ${periodsText(converted.settings.periods, label)}; item rates, lead time and review interval are converted too.`);
      setDirty(true);
    } else {
      setSetting("period_label", label);
    }
    if (periodDays(label)) setPeriodBasis(label);
  };
  const setItem = (idx, key, value) => {
    setItems((xs) => xs.map((it, i) => (i === idx ? { ...it, [key]: value } : it)));
    setDirty(true);
  };
  const withValue = (values, name, value) => {
    const next = { ...(values || {}) };
    if (blank(value)) delete next[name];
    else next[name] = value;
    return next;
  };
  const setFleetCovariate = (name, value) => {
    setSettings((s) => ({ ...s, covariates: withValue(s.covariates, name, value) }));
    setDirty(true);
  };
  const setItemCovariate = (idx, name, value) => {
    setItems((xs) => xs.map((it, i) => (i === idx ? { ...it, covariates: withValue(it.covariates, name, value) } : it)));
    setDirty(true);
  };
  const addItem = () => {
    setItems((xs) => [...xs, { name: "", current_use: 0, rate: null, ...(repairable ? { next_service_at: null } : {}) }]);
    setDirty(true);
  };
  const removeItem = (idx) => { setItems((xs) => xs.filter((_, i) => i !== idx)); setSelected(new Set()); setDirty(true); };
  const replaceItems = (next) => { setItems(next); setSelected(new Set()); setDirty(true); };
  // The model's running units: straight in when the forecast has none yet,
  // else (or when close ages share a row) a preview to add them or replace the items.
  const takeModelUnits = () => {
    // Units grouped at their average age go through the preview, which says so.
    if (items.length === 0 && runningUnits?.items?.length && !runningUnits.grouped) {
      replaceItems(mergeItems([], runningUnits.items));
    } else {
      setImportMode("model");
    }
  };
  const toggle = (idx) => setSelected((sel) => {
    const next = new Set(sel);
    if (next.has(idx)) next.delete(idx); else next.add(idx);
    return next;
  });
  const allSelected = items.length > 0 && selected.size === items.length;
  const setForSelected = (key) => {
    const raw = bulk[key];
    if (key === "current_use" && raw === "") return;
    replaceItems(patchSelected(items, selected, { [key]: raw === "" ? null : raw }));
    setSelected(new Set(selected));
  };

  const onSave = async () => {
    setSaving(true);
    setError(null);
    try {
      // A blank usage per period (no item relies on it) is sent as 0.
      const sent = settings.default_rate === "" ? { ...settings, default_rate: 0 } : settings;
      const fresh = await putFleetItems(id, sent, items, fleet.updated_at);
      // Renamed while it calculated: the new name stays (it's already saved).
      setFleet((cur) => (cur && cur.name !== fleet.name
        ? { ...fresh, name: cur.name, updated_at: [cur.updated_at, fresh.updated_at].sort().pop() } : fresh));
      if (typed.current.items === items && typed.current.settings === settings) {
        setSettings(fresh.settings || {});
        setItems(fresh.items || []);
        setPeriodNote(null);
        setDirty(false);
      }
    } catch (err) {
      if (err.code === "conflict") { setError(err.message); setConflict(true); }
      else setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const onDuplicate = async () => {
    try {
      const copy = await duplicateFleet(id);
      navigate(`/forecasts/${copy.id}`);
    } catch (err) {
      setError(err.message);
    }
  };

  // Delete (or, for a sample or a shared forecast, remove from the list), then back to Forecasts.
  const onDelete = async () => {
    if (!(await confirm(deleteOrRemoveConfirm(fleet, "forecast", { name: itemName(fleet) })))) return;
    try {
      await deleteFleet(id);
      navigate("/forecasts");
    } catch (err) {
      setError(err.message);
    }
  };

  const onRename = async () => {
    const name = changedText(await askText(renamePrompt({ kind: "forecast", name: fleet.name })), fleet.name);
    if (!name) return;
    try {
      const updated = await renameFleet(id, name);
      setFleet((f) => afterRename(f, updated));
    } catch (err) {
      setError(err.message);
    }
  };

  const exportCsv = () => {
    const text = fleetForecastCsv({ items, perItem, fields, defaultRate: settings.default_rate,
                                    covariateDefault: fleetDefault, forecast, repairable, name: fleet.name,
                                    unit, currency: workspaceCurrency(),
                                    warranty: warrantyOn ? { periods: settings.warranty_periods, use: settings.warranty_use, unit } : null });
    // The byte-order mark, as downloadCsv: Excel reads "—" and "°C" right with it.
    const blob = new Blob(["\ufeff" + text], { type: "text/csv;charset=utf-8" });
    saveBlob(blob, `${fleet.name.replace(/[^\w\- ]+/g, "").trim() || "fleet-forecast"}.csv`, { append: false, revokeAfterMs: null });
  };

  // Each period by its dates from the forecast's start ("Jul 2027"), or 1, 2, 3 … when the
  // period has no calendar length.
  const dated = datedPeriodLabels(forecast.start_date, forecast.period_label, forecast.periods || 0);
  const periodLabels = dated || Array.from({ length: forecast.periods || 0 }, (_, i) => i + 1);
  const periodBand = periodBands(forecast);
  // With a warranty limit applied, the failures counted are the returns under warranty.
  const returns = forecast.out_of_warranty != null;
  const periodWord = String(forecast.period_label || "period").replace(/s$/, "");
  const settingsPeriod = String(settings.period_label || "periods");
  const settingsWord = settingsPeriod.replace(/s$/i, "");
  const horizon = `${forecast.periods} ${Number(forecast.periods) === 1 ? periodWord : forecast.period_label}`;
  // The day the horizon starts: today unless one is set (a calendar-year budget from 1 Jan).
  const today = workspaceToday();
  const startsLater = laterStart(forecast.start_date, today);
  // A later one: the ages in the table are today's, carried on to it.
  const carried = carriedUseText({ start: settings.start_date, today });
  // A start day already gone: the forecast starts today, said beside the box.
  const startPassed = !blank(settings.start_date) && settings.start_date < today;
  const windowText = startsLater ? `${horizon} from ${formatDate(forecast.start_date)}` : `next ${horizon}`;

  // Settings, items, then the answer (#311). The answer, Export CSV and the
  // alerts wait for the first computed save: until then the page asks for
  // items and usage.
  const computed = (fleet.items || []).length > 0;
  const showAnswer = computed && forecast.status === "ok" && savedNoUsage === 0;
  const [lo, hi] = forecast.interval || [];
  const range = lo != null && hi != null ? `${formatNumber(lo, { sig: 3 })}–${formatNumber(hi, { sig: 3 })}` : null;
  const counted = repairable
    ? ", including repeat failures after repair"
    : forecast.strategy?.kind === "age" ? ", with planned replacement as well"
    : forecast.method === "renewals" ? ", including replacements failing again" : "";
  const rangeHint = forecast.fit_uncertainty ? "Chance and the fit's uncertainty"
    : forecast.interval_method === "exact"
    ? "Exact. Chance only: takes the model as right"
    : repairable && forecast.interval_method === "simulated" ? "Chance and the fit's uncertainty"
    : repairable ? "Poisson. Chance only: takes the model as right" : "Simulated. Chance only: takes the model as right";
  // P(failure) says nothing when every item is near-certain to fail.
  const hideProb = showAnswer && !dirty && (forecast.per_item || []).length > 0
    && (forecast.per_item || []).every((r) => r.prob_any > 0.95);

  // One line of assumptions under the header; "Change settings" opens the form (#311).
  // Missing usage keeps the form open: it's the next step.
  const formOpen = !readOnly && (editing || noUsage > 0);
  const assumptions = forecastAssumptions({ settings, items, repairable, unit, today });
  // The per-item figures are blank while they're out of date: unsaved edits,
  // or a forecast saved without usage (every item at 0).
  const itemFiguresStale = dirty || savedNoUsage > 0;
  // How each item's expected failures were worked out: exact (first failures,
  // or the renewal expectation run to failure), else simulated with its runs.
  const itemSims = forecast.per_item_sims;
  const itemExact = forecast.method === "single" || forecast.per_item_method === "exact";
  const itemExpectedTip = itemExact
    ? (forecast.method === "single"
      ? "Exact, given the model: each item's chance of failing within the horizon (it fails at most once)."
      : "Exact, given the model: the expected failures of the item and its replacements over its use in the horizon.")
    : `Simulated${itemSims ? ` (${formatCount(itemSims)} runs)` : ""}, to 2 significant figures: items with the same inputs can still differ slightly. Never shown below the item's P(failure).`;
  const itemChanceTip = itemChanceText(forecast, today);
  // Figures the user typed, shown as text on a read-only forecast: exact, with separators.
  const asText = (v) => (blank(v) ? "—" : formatNumber(v, { sig: 6 }));

  return (
    <div className="app">
      <PageTitle name={fleet && itemName(fleet)} />
      <PageHeader
        crumbs={[{ label: "Forecasts", to: "/forecasts" }]}
        title={itemName(fleet)}
        badges={
          <>
            {fleet.is_sample && <Chip>Sample</Chip>}
            {fleet.shared_by && <Chip title={`Shared by ${fleet.shared_by}`}>Shared</Chip>}
            {dirty && <Chip tone="warning">Unsaved</Chip>}
          </>
        }
        meta={
          <span data-wt="fleet-model">
            Against{" "}
            <Link to={modelUrl} className="link">
              {forecast.model_name || "the linked model"}
            </Link>
            {forecast.model_kind === "alt" ? " (ALT)" : forecast.model_kind === "regression" ? " (regression)" : ""}
            {unit ? ` · time in ${unitInText(unit)}` : ""}
            {fleet.updated_by ? ` · last edited by ${fleet.updated_by}` : ""}
          </span>
        }
        actions={
          <>
            <ShareButton collection="fleets" artifactId={fleet.id} name={fleet.name} readOnly={readOnly} />
            {/* Greyed until the figures are the settings' own (it gave the last forecast's under the new name). */}
            {computed && savedNoUsage === 0 && (
              <button className="secondary" disabled={saving || dirty} onClick={exportCsv}>Export CSV</button>
            )}
          </>
        }
        // With no items yet, "Add item" is the next step, not saving.
        primary={!readOnly && (items.length > 0 || dirty) && (
          <>
            {noUsage > 0 && <Reason>Set the usage per {settingsWord} first</Reason>}
            <button onClick={onSave} disabled={saving || !dirty || noUsage > 0}>
              {saving ? "Calculating…" : dirty ? "Save & forecast" : "Saved"}
            </button>
          </>
        )}
        id={fleet.id}
        menu={
          <>
            {!readOnly && <button className="ovm-item" onClick={onRename}>Rename…</button>}
            {!readOnly && fleet.model_kind === "life" && (
              <button className="ovm-item" onClick={() => setPickingModel(true)} disabled={dirty}>
                Change model…
                {dirty && <span className="ovm-why">Save first: it works out the saved forecast again</span>}
              </button>
            )}
            {(!readOnly || fleet.is_sample) && (
              <button className="ovm-item" onClick={onDuplicate} disabled={dirty || !!full}
                      title={dirty || full ? undefined : "A copy to change for another scenario"}>
                Duplicate
                {(dirty || full) && <span className="ovm-why">{full ? capReason("fleets", full) : "Save first: the copy is of the saved forecast"}</span>}
              </button>
            )}
            <button className="ovm-item danger" onClick={onDelete}>
              {fleet.is_sample ? "Remove sample" : readOnly ? "Remove from view" : "Delete"}
            </button>
          </>
        }
      >
        <div className="fleet-assume-line" data-wt="fleet-assume">
          <span><span className="text-muted">Assumes</span> {assumptions.join(" · ")}</span>
          {!readOnly && noUsage === 0 && (
            <button className="secondary sm" onClick={() => setEditing((v) => !v)} aria-expanded={editing}>
              {editing ? "Hide settings" : "Change settings"}
            </button>
          )}
        </div>
      </PageHeader>

      {pickingModel && (
        <FleetModelModal fleet={fleet} unit={unit} onClose={() => setPickingModel(false)}
                         onDone={(fresh) => { setPickingModel(false); setFleet(fresh); setSettings(fresh.settings || {}); setItems(fresh.items || []); }} />
      )}

      {error && (
        <Callout tone="danger">
          {error}
          {conflict && (
            <div className="mt-2">
              <button className="secondary" onClick={load}>Reload latest version</button>
            </div>
          )}
        </Callout>
      )}

      {forecast.status === "stale" && (
        <Callout tone="warning">{forecast.reason || "The linked non-repairable model is unavailable."}</Callout>
      )}

      {/* The model changed since this forecast was last worked out: from what to what, and its last figure. */}
      {forecast.status === "ok" && forecast.model_changed && (
        <Callout tone="warning" role={null}>{modelChangedText(forecast.model_changed, forecast.expected)}</Callout>
      )}

      {forecast.status === "ok" && (forecast.warnings || []).map((w) => (
        <Callout key={w} tone="warning" role={null}>{w}</Callout>
      ))}

      {formOpen && (
        <Card>
          <div className="row" style={{ gap: "0.8rem", alignItems: "flex-end", flexWrap: "wrap", marginTop: 0 }}>
            <Field label={`Usage per ${settingsWord}`}>
              <QuantityInput label={`Usage per ${settingsWord}${unit ? ` (${unit})` : ""}`} suffix={unit || null} min="0" chars={8}
                             value={usageInputValue(settings.default_rate)}
                             placeholder="required" required invalid={noUsage > 0}
                             aria-describedby={noUsage > 0 ? "fleet-usage-missing" : undefined}
                             onChange={(text) => setSetting("default_rate", text)} />
            </Field>
            <Field label="Horizon">
              <QuantityInput label="Horizon" suffix={settings.period_label || "months"} chars={4} min="1" max="120" step="1"
                             value={settings.periods ?? 12} validate={horizonCheck}
                             onChange={(text) => setSetting("periods", text)} />
            </Field>
            <Field label="Starts" title="The day the horizon starts: 1 Jan for a calendar-year budget. Items keep running, failing and being replaced from today until then.">
              <TextInput type="date" value={settings.start_date || today}
                         aria-describedby={startPassed ? "fleet-start-passed" : undefined}
                         onChange={(e) => setSetting("start_date", e.target.value && e.target.value !== today ? e.target.value : null)} />
            </Field>
            <Field label="Period" className="fleet-fld-period">
              <TextInput value={periodDraft ?? settings.period_label ?? "months"} list="fleet-period-options"
                         aria-invalid={periodError ? true : undefined}
                         onChange={(e) => setPeriod(e.target.value)} onBlur={() => { setPeriodDraft(null); setPeriodError(null); }} />
              {periodError && <InlineError>{periodError}</InlineError>}
              <datalist id="fleet-period-options">
                {["days", "weeks", "months", "quarters", "years"].map((p) => <option key={p} value={p} />)}
              </datalist>
            </Field>
          </div>
          {startPassed && (
            <p className="text-muted mb-0" id="fleet-start-passed">
              {formatDate(settings.start_date)} has passed: the forecast starts today, with each item’s use carried on to today.
            </p>
          )}
          {carried && <p className="text-muted mb-0">{carried}</p>}
          {periodNote && <p className="text-muted mb-0" data-testid="fleet-period-note">{periodNote}</p>}
          {noUsage > 0 && (
            <Callout tone="warning" id="fleet-usage-missing" role={null} className="mb-0">
              Set the usage per {settingsWord}: {noUsage === items.length ? "the items have" : `${noUsage} item${noUsage === 1 ? " has" : "s have"}`} no
              own rate, so without it they don’t age and the forecast can’t count any failures.
            </Callout>
          )}

          {/* A warranty count is first failures up to a limit: both are asked here, not under Advanced. */}
          {!repairable && (
            <>
              <CardHeader level={3} spaced title="What’s counted" />
              <div className="row fleet-warranty">
                <Field label="Counting method" className="fleet-fld-select">
                  <Select value={settings.method || "renewals"} onChange={(v) => setSetting("method", v)}
                          options={byConditions
                            ? METHOD_OPTIONS.map((o) => (o.value === "renewals"
                              ? { ...o, disabled: true, hint: "Each item is forecast at its own conditions: first failures only." }
                              : o))
                            : METHOD_OPTIONS} />
                </Field>
                <Field label="Warranty: time in service">
                  <QuantityInput label={`Warranty: ${settings.period_label || "periods"} in service`} suffix={settings.period_label || "periods"}
                                 min="0" value={settings.warranty_periods ?? ""} placeholder="no limit" disabled={!!warrantyBlocked}
                                 onChange={(text) => setSetting("warranty_periods", text === "" ? null : text)} />
                </Field>
                <Field label="Warranty: use">
                  <QuantityInput label={`Warranty: use${unit ? ` (${unit})` : ""}`} suffix={unit || null} min="0"
                                 value={settings.warranty_use ?? ""} placeholder="no limit" disabled={!!warrantyBlocked}
                                 onChange={(text) => setSetting("warranty_use", text === "" ? null : text)} />
                </Field>
              </div>
              {warrantyBlocked ? <Reason>{warrantyBlocked}</Reason> : (
                <p className="text-muted mt-1 mb-0">
                  {single
                    ? "Failures after an item's warranty ends (whichever limit comes first) aren't counted."
                    : "Failures after an item's warranty ends (whichever limit comes first) aren't counted; a replacement is covered for the rest of the original item's term."}
                </p>
              )}
            </>
          )}

          {!repairable && !byConditions && !single && (
            <FleetStrategyFields settings={settings} unit={unit} readOnly={readOnly} onSetting={setSetting} />
          )}
          {(repairable || byConditions || single) && (
            <div className="row" style={{ gap: "0.8rem", alignItems: "flex-end", flexWrap: "wrap" }}>
              <FailureCostField settings={settings} readOnly={readOnly} onSetting={setSetting} />
              <p className="text-muted" style={{ margin: 0, flex: "1 1 220px" }}>
                With the cost of a failure, the forecast adds what failures cost each year.
              </p>
            </div>
          )}

          {fields.length > 0 && (
            <>
              <CardHeader level={3} spaced title={forecast.model_kind === "alt" ? "Operating stress" : "Operating conditions"} />
              <p className="text-muted mt-0">
                {forecast.model_kind === "alt"
                  ? "The stress every item runs at, unless an item sets its own."
                  : "The covariate values every item runs at, unless an item sets its own. Blank uses the model's default (the training-data mean, or its most common level)."}
              </p>
              <div className="row" style={{ gap: "0.8rem", alignItems: "flex-end", flexWrap: "wrap" }}>
                {fields.map((f) => (
                  <Field key={f.name} label={fieldLabel(f)} className="fleet-fld-cov">
                    <CovariateInput field={f} value={fleetCovariates[f.name]} placeholder={f.default}
                                    onChange={(v) => setFleetCovariate(f.name, v)} />
                  </Field>
                ))}
              </div>
            </>
          )}

          <ResultDetails summary="Advanced">
            <div className="row" style={{ gap: "0.8rem", alignItems: "flex-end", flexWrap: "wrap" }}>
              <Field label="Usage rate" className="fleet-fld-select">
                <Select value={settings.rate_source || "manual"} onChange={(v) => setSetting("rate_source", v)}
                        options={RATE_SOURCE_OPTIONS} />
              </Field>
            </div>
            {repairable && (
              <p className="text-muted sm mt-1 mb-0">
                Repairable items: each failure is repaired and the item runs on, so every repeat failure is counted
                from the item’s age (time since new) under the repairable model. An item named as one of the model’s
                systems uses that system’s own history.
              </p>
            )}
            <p className="text-muted sm mt-1 mb-0">
              {settings.rate_source === "estimated"
                ? "Each item uses the rate estimated from meter readings sent through the API with a read_at time; items without one fall back to their own rate, then the usage per period."
                : "Rates come from the usage per period and each item's own rate. Switch to “Estimated” to use rates learned from timestamped API meter readings."}
            </p>
            {settings.rate_source === "estimated" && !isCalendarUnit(settings.period_label) && (
              <Callout tone="warning" className="mb-0">
                “{settings.period_label}” isn’t a calendar unit (days, weeks, months, quarters or years), so usage
                rates can’t be estimated from API readings — items use their manual rates.
              </Callout>
            )}
          </ResultDetails>
        </Card>
      )}

      {/* The answer and its months come first; the items behind it follow. */}
      {!readOnly && (!computed || (forecast.status === "ok" && savedNoUsage > 0)) && (
        computed
          ? <InlineError warning className="fleet-gate">{`Set the usage per ${settingsWord}, then Save & forecast.`}</InlineError>
          : <p className="fleet-gate text-muted">{`Add items and set the usage per ${settingsWord}, then Save & forecast.`}</p>
      )}

      {showAnswer && (
        <Card className="mt-4">
          <ResultSummary
            wt="fleet-answer"
            stats={[
              { label: returns ? `Expected warranty returns, ${windowText}`
                : single && !repairable ? `Expected items failing, ${windowText}` : `Expected failures, ${windowText}`,
                value: `≈ ${formatNumber(forecast.expected)}`, hint: counted ? sentence(counted.replace(/^, /, "")) : undefined },
              range && { label: `Likely range (${rangeLevelText(forecast.interval_level)} two-sided)`, value: range, hint: rangeHint },
              forecast.periods > 1 && {
                label: `Average a ${periodWord}`,
                value: `≈ ${formatNumber(forecast.expected / forecast.periods)}`,
              },
            ]}
          >
            {dirty ? "Unsaved changes — Save & forecast to keep them and update." : repairable ? forecast.units?.text : warrantyLeftOutText(forecast)}
          </ResultSummary>
          {(forecast.per_period || []).some((v) => v > 0) && (
            <>
              <Plot
                data={[{
                  type: "bar",
                  x: periodLabels,
                  y: forecast.per_period,
                  marker: { color: ACCENT },
                  ...(periodBand ? {
                    error_y: {
                      type: "data",
                      symmetric: false,
                      array: forecast.per_period.map((v, i) => Math.max(0, (periodBand[i]?.[1] ?? v) - v)),
                      arrayminus: forecast.per_period.map((v, i) => Math.max(0, v - (periodBand[i]?.[0] ?? v))),
                      color: forecast.per_period.length > 24 ? REFERENCE : INK,
                      thickness: 1,
                      // Past two years of months they run into each other (a black wall on a phone): no caps, and lighter.
                      width: forecast.per_period.length > 24 ? 0 : 3,
                    },
                    customdata: periodBand,
                    hovertemplate: "%{y:.2f} expected (likely %{customdata[0]}–%{customdata[1]})<extra></extra>",
                  } : { hovertemplate: "%{y:.2f} expected<extra></extra>" }),
                }]}
                layout={{
                  height: 260,
                  bargap: 0.35,
                  // Whole periods, at most about a dozen labels.
                  xaxis: dated
                    ? periodAxis(periodLabels, sentence(forecast.period_label || "period"))
                    : { title: { text: sentence(forecast.period_label || "period") }, tick0: 1, dtick: Math.max(1, Math.ceil(periodLabels.length / 12)) },
                  yaxis: { title: { text: `Expected ${returns ? "returns" : "failures"} a ${periodWord}` }, rangemode: "tozero" },
                }}
              />
              {periodBand && (
                <p className="text-muted sm mt-1 mb-0">Whiskers: each {periodWord}’s likely range ({rangeLevelText(forecast.interval_level)}).</p>
              )}
              {dated && equalUseText(forecast.period_label) && <p className="text-muted sm mt-1 mb-0" data-testid="fleet-equal-use">{equalUseText(forecast.period_label)}</p>}
              <ForecastPeriods forecast={forecast} returns={returns} />
            </>
          )}
        </Card>
      )}

      {/* The strategy's failures, planned replacements, parts and cost, by year. */}
      {showAnswer && !dirty && <FleetStrategyCard forecast={forecast} />}

      {/* #297: the spares answer, from the same forecast (lead time + service level → hold N). */}
      {showAnswer && (
        <FleetSparesCard fleet={fleet} settings={settings} forecast={forecast} readOnly={readOnly} dirty={dirty}
                         onChange={(v) => setSetting("spares", v)} />
      )}

      <Card className="mt-4">
        <CardHeader
          title="Items"
          subtitle={items.length > 0
            ? `${formatCount(items.length)} item${items.length === 1 ? "" : "s"}${hasCounts ? ` · ${formatCount(units)} units` : ""}`
            : undefined}
          actions={!readOnly && items.length > 0 && (
            <div className="fleet-items-tools cluster justify-end">
              {!importMode && runningUnits?.running > 0 && (
                <button className="secondary sm" onClick={takeModelUnits}>{runningUnitsLabel(runningUnits)}</button>
              )}
              {!importMode && <button className="secondary sm" onClick={() => setImportMode("paste")}>Paste or upload</button>}
              <button className="secondary sm" onClick={addItem}><PlusIcon /> Add item</button>
            </div>
          )}
        />
        {!readOnly && (
          <FleetItemsImport mode={importMode} onMode={setImportMode} existing={items} onApply={replaceItems}
                            unit={unit} fields={fields} repairable={repairable} warranty={showService}
                            defaultRate={settings.default_rate} periodLabel={settings.period_label || "months"}
                            runningUnits={runningUnits} useNote={enteredUseText({ start: settings.start_date, today })} />
        )}
        {items.length > 0 && !importMode && carried && <p className="text-muted mt-0" data-testid="fleet-use-carried">{carried}</p>}
        {items.length === 0 ? (
          !importMode && (
            <EmptyState card={false} title="No items yet"
                        body={`Paste a list from Excel, upload a file${runningUnits?.running ? ", use the units in the model's data" : ""}, or add each in-service unit with its accumulated use. A forecast holds ${MAX_ITEMS} rows, and one row can be a batch of identical units.`}
                        action={!readOnly && <>
                          {runningUnits?.running > 0 && <button onClick={takeModelUnits}>{runningUnitsLabel(runningUnits)}</button>}
                          <button className={runningUnits?.running ? "secondary" : undefined} onClick={() => setImportMode("paste")}>
                            Paste from Excel
                          </button>
                          <button className="secondary" onClick={() => setImportMode("file")}>Upload file</button>
                          <button className="secondary" onClick={addItem}><PlusIcon /> Add item</button>
                        </>} />
          )
        ) : (
          <>
          {!readOnly && selected.size > 0 && (
            <div className="fleet-bulk-bar" role="group" aria-label="Change the selected items" data-testid="fleet-bulk-bar">
              <b>{selected.size} selected</b>
              <Field label="Current use" size="compact">
                <QuantityInput label={`Current use${unit ? ` (${unit})` : ""}`} suffix={unit || null} min="0" value={bulk.current_use}
                               onChange={(text) => setBulk((b) => ({ ...b, current_use: text }))}
                               onKeyDown={(e) => e.key === "Enter" && setForSelected("current_use")} />
              </Field>
              <button className="secondary sm" onClick={() => setForSelected("current_use")} disabled={bulk.current_use === ""}>
                Set
              </button>
              <Field label={`Own rate a ${settingsWord}`} size="compact">
                <QuantityInput label={`Own rate a ${settingsWord}`} suffix={unit || null} min="0" value={bulk.rate} placeholder="blank: fleet's"
                               chars={9} onChange={(text) => setBulk((b) => ({ ...b, rate: text }))}
                               onKeyDown={(e) => e.key === "Enter" && setForSelected("rate")} />
              </Field>
              <button className="secondary sm" onClick={() => setForSelected("rate")}>Set</button>
              <button className="secondary sm danger" onClick={() => replaceItems(removeSelected(items, selected))}>
                Remove {selected.size}
              </button>
              <button className="secondary sm" onClick={() => setSelected(new Set())}>Clear</button>
            </div>
          )}
          <ScrollCue className={"fleet-items-scroll" + (repairable ? " repairable" : "")} data-wt="fleet-items">
            <table className="table">
              <thead>
                <tr>
                  {!readOnly && (
                    <th className="fleet-items-sel">
                      <Checkbox aria-label="Select all items" checked={allSelected}
                             ref={(el) => { if (el) el.indeterminate = selected.size > 0 && !allSelected; }}
                             onChange={() => setSelected(allSelected ? new Set() : new Set(items.map((_, i) => i)))} />
                    </th>
                  )}
                  <th>Item</th>
                  {(hasCounts || !readOnly) && (
                    <th className="num" style={{ width: 90 }}>
                      Units
                    <ColumnTip about="Units">Identical units the row stands for (a batch of the same age and use): each is forecast on its own</ColumnTip></th>
                  )}
                  <th className="num" style={{ width: 90 }}>
                    Expected failures
                  <ColumnTip about="Expected failures">{itemExpectedTip}</ColumnTip></th>
                  {!hideProb && (
                    <th className="num" style={{ width: 100 }}>
                      {repairable ? "P(≥1 failure)" : "P(failure)"}
                    <ColumnTip about="P(failure)">{itemChanceTip}</ColumnTip></th>
                  )}
                  <th className="num" style={{ width: 130 }}>
                    Current use{unit ? ` (${unit})` : ""}
                    {/* Entered for a start date that has passed: the day it's as at (the forecast carries it to today). */}
                    {!dirty && forecast.use_as_at && <div className="text-muted sm">as at {formatDate(forecast.use_as_at)}</div>}
                  </th>
                  <th className="num" style={{ width: 120 }}>
                    Own rate
                  <ColumnTip about="Own rate">{`Usage per ${settingsWord}; blank uses the fleet's ${asText(settings.default_rate || 0)}`}</ColumnTip></th>
                  {fields.map((f) => <th key={f.name} style={{ minWidth: 130 }}>{fieldLabel(f)}</th>)}
                  {showService && <th className="num" style={{ width: 130 }}>In service ({settings.period_label || "periods"})</th>}
                  {repairable && <th className="num" style={{ width: 140 }}>Next service at</th>}
                  {repairable && <th className="num" style={{ width: 140 }}>P(fail before service)</th>}
                  {!readOnly && <th className="fleet-items-act" aria-label="Actions" />}
                </tr>
              </thead>
              <tbody>
                {items.map((it, idx) => {
                  const r = perItem[it.id] || {};
                  return (
                    <tr key={it.id || idx} className={selected.has(idx) ? "is-selected" : undefined}>
                      {!readOnly && (
                        <td className="fleet-items-sel">
                          <Checkbox checked={selected.has(idx)} onChange={() => toggle(idx)}
                                 aria-label={`Select ${it.name || "item"}`} />
                        </td>
                      )}
                      <td>
                        {readOnly ? (
                          <span className="fleet-item-name">{it.name}</span>
                        ) : (
                          <TextInput size="compact" className="cell-input fleet-item-name" type="text" value={it.name}
                                 placeholder="e.g. Truck 07" aria-label="Item name"
                                 onChange={(e) => setItem(idx, "name", e.target.value)} />
                        )}
                      </td>
                      {(hasCounts || !readOnly) && (
                        <td className="num">
                          {readOnly ? asText(it.count ?? 1) : (
                            <TextInput size="compact" className="cell-input" type="number" inputMode="numeric" min="1" step="1"
                                   value={it.count ?? 1} aria-label={`Units of ${it.name || "item"}`}
                                   onChange={(e) => setItem(idx, "count", e.target.value === "" ? null : e.target.value)} />
                          )}
                        </td>
                      )}
                      <td className="num fleet-expected"
                          title={r.history && r.rate_factor != null && !itemFiguresStale
                            ? `${r.history.system}: ${formatNumber(r.history.failures)} failures where the fleet model expects ${formatNumber(r.history.expected, { sig: 3 })}, so ×${formatNumber(r.rate_factor, { sig: 2 })} the fleet rate`
                            : r.from_new && !itemFiguresStale ? "Not in the model's data: taken as run since new with no failure yet" : undefined}>
                        {r.expected === undefined || itemFiguresStale ? "—" : formatNumber(r.expected, { sig: 3 })}
                        {!itemFiguresStale && r.rate_factor != null && Math.abs(r.rate_factor - 1) >= 0.1 && (
                          <div className="text-muted">×{formatNumber(r.rate_factor, { sig: 2 })} fleet rate</div>
                        )}
                      </td>
                      {!hideProb && (
                        <td className="num">
                          {r.prob_any === undefined || itemFiguresStale ? "—" : formatFailureChance(r.prob_any)}
                          {Number(it.count) > 1 && r.prob_any !== undefined && !itemFiguresStale && <div className="text-muted">each unit</div>}
                        </td>
                      )}
                      <td className="num">
                        {readOnly ? asText(it.current_use) : (
                          <TextInput size="compact" className="cell-input" type="number" inputMode="decimal" min="0" step="any" value={it.current_use}
                                 aria-label={`Current use of ${it.name || "item"}`}
                                 onChange={(e) => setItem(idx, "current_use", e.target.value)} />
                        )}
                        {!dirty && r.use_now != null && (
                          <div className="text-muted sm">
                            {forecast.use_as_at ? "" : `as at ${formatDate(r.use_as_at)} · `}{formatNumber(r.use_now)} today
                          </div>
                        )}
                      </td>
                      <td className="num">
                        {readOnly ? asText(it.rate) : (
                          <TextInput size="compact" className="cell-input" type="number" inputMode="decimal" min="0" step="any"
                                 value={it.rate ?? ""} placeholder="—"
                                 aria-label={`Own usage rate of ${it.name || "item"}`}
                                 title={`Blank uses the fleet's ${asText(settings.default_rate || 0)} per ${settingsWord}`}
                                 onChange={(e) => setItem(idx, "rate", e.target.value === "" ? null : e.target.value)} />
                        )}
                        {it.estimated_rate_n >= 1 && (
                          <div className="text-muted sm fleet-rate-est"
                               title={`Estimated from ${it.estimated_rate_n} interval(s) between API meter readings`}>
                            est. {formatNumber(it.estimated_rate)} / {settingsWord}
                            {!dirty && r.rate_basis === "estimated" ? " · in use" : ` · n=${it.estimated_rate_n}`}
                          </div>
                        )}
                      </td>
                      {fields.map((f) => (
                        <td key={f.name}>
                          <CovariateInput field={f} className="cell-input" value={it.covariates?.[f.name]}
                                          ariaLabel={`${fieldLabel(f)} of ${it.name || "item"}`}
                                          placeholder={fleetDefault(f)} disabled={readOnly} compact
                                          onChange={(v) => setItemCovariate(idx, f.name, v)} />
                        </td>
                      ))}
                      {showService && (
                        <td className="num">
                          {readOnly ? asText(it.service_periods) : (
                            <TextInput size="compact" className="cell-input" type="number" inputMode="decimal" min="0" step="any"
                                   value={it.service_periods ?? ""} placeholder="from use ÷ rate"
                                   aria-label={`Time in service of ${it.name || "item"}`}
                                   title="How long the item has been in service; blank estimates it from its use at its rate."
                                   onChange={(e) => setItem(idx, "service_periods", e.target.value === "" ? null : e.target.value)} />
                          )}
                        </td>
                      )}
                      {repairable && (
                        <td className="num">
                          {readOnly ? asText(it.next_service_at) : (
                            <TextInput size="compact" className="cell-input" type="number" inputMode="decimal" min="0" step="any"
                                   value={it.next_service_at ?? ""} placeholder="—"
                                   aria-label={`Next service of ${it.name || "item"}`}
                                   title={`The use${unit ? ` (${unit})` : ""} the item is next serviced at`}
                                   onChange={(e) => setItem(idx, "next_service_at", e.target.value === "" ? null : e.target.value)} />
                          )}
                        </td>
                      )}
                      {repairable && (
                        <td className="num">
                          {itemFiguresStale || it.next_service_at == null || it.next_service_at === ""
                            ? "—"
                            : r.service_overdue
                            ? <span className="fleet-alert-warn" title="The item's use is past its next service">overdue</span>
                            : r.prob_before_service == null
                            ? "—"
                            : formatPercent(r.prob_before_service)}
                        </td>
                      )}
                      {!readOnly && (
                        <td className="lib-actions">
                          {/* A line of the form being edited: its one action is to go, so it keeps its ✕. */}
                          <button type="button" className="ghost sm" title="Remove" aria-label={`Remove ${it.name || `item ${idx + 1}`}`}
                                  onClick={() => removeItem(idx)}>×</button>
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </ScrollCue>
          </>
        )}
        {showAnswer && !itemFiguresStale && !repairable && forecast.per_item_method === "simulated" && items.length > 0 && (
          <p className="text-muted sm mt-1 mb-0" data-testid="fleet-items-simulated">
            {forecast.prob_any_method === "simulated" ? "Each item’s chance of failing and expected failures" : "Expected failures per item"}: simulated{itemSims ? `, ${formatCount(itemSims)} runs` : ""}.
          </p>
        )}
        {hideProb && (
          <p className="text-muted sm mt-1 mb-0">Every item is more than 95% likely to fail within the horizon.</p>
        )}
      </Card>

      {atRisk.length > 0 && (
        <Card className="mt-4">
          <CardHeader
            title="Most at risk"
            subtitle={`The items most likely to fail within ${forecast.periods} ${forecast.period_label}${byConditions ? ", each at its own conditions" : ""}.`}
          />
          <ol className="fleet-risk-list">
            {atRisk.map((r) => (
              <li key={r.id}>
                <span className="fleet-risk-name">{nameById[r.id] || r.id}</span>
                <span className="fleet-risk-p">{formatFailureChance(r.prob_any)}</span>
                {r.covariates && Object.keys(r.covariates).length > 0 && (
                  <span className="text-muted fleet-risk-cond">
                    {fields.map((f) => `${fieldLabel(f)} ${r.covariates[f.name]}`).join(" · ")}
                  </span>
                )}
              </li>
            ))}
          </ol>
        </Card>
      )}

      {!readOnly && computed && <FleetAlertsCard fleetId={fleet.id} version={fleet.updated_at} />}
    </div>
  );
}
