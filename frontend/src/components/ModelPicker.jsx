import Select from "./Select.jsx";
import { useEffect, useMemo, useRef, useState } from "react";
import { getDistributions, listModels, getModel, getDegradationModel, listDegradationModels, getRecurrentModel, listRecurrentModels, modelAtRate, rbdBlockModel, rbdMeanForms } from "../api.js";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import JointBlockSource from "./JointBlockSource.jsx";
import OneShotFields from "./OneShotFields.jsx";
import WearFields from "./WearFields.jsx";
import { PARAMS, paramLabel } from "../paramLabels.js";
import { unitInText } from "./unitText.js";
import { blockConversion } from "../unitConvert.js";
import { formatNumber, formatPlain, roundSig } from "../format.js";
import Button from "./ui/Button.jsx";
import { rateLooksLikeMean } from "../rateCheck.js";
import { exponentialMean, logMeanOf, meanLooksLikeRate, medianOf, numberEntryError, pickerStartSource, readEntry, smallRateText, stillToEnter, typedModel } from "../modelPickerSource.js";
import ExponentialLifeField from "./ExponentialLifeField.jsx";
import { exponentialRate } from "../explorerModels.js";
import { DEG, degradationLifeRef, latestOnly, savedModelRef, twoClockAt } from "../modelNext.js";
import { clockWords, parseRate, rateHint, rateLabel, rateText } from "../twoClocks.js";
import { InlineError } from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";

// The shape or spread a mean leaves open, in the words the Mean entry uses
// (#299): a lognormal "takes mean + spread".
const GIVEN_LABEL = {
  lognormal: { sigma: "Spread σ (log-std)" },
};

// Inline life-model picker: choose a saved (plain-distribution) model or enter
// parameters. Emits the model object (same shape used on RBD nodes) via
// onChange, or null when the selection is incomplete. `rbdBlock` leaves out
// non-parametric (KM/NA) saved models: an RBD block needs a distribution
// (RePyability 0.12 refuses an empirical one).
//
// ``meanEntry`` (the RBD block dialogs, #299) adds "Mean": the model entered
// as its mean — "Mean life (MTBF)" or "Mean repair time (MTTR)", the label
// given — plus the shape or spread it leaves open; the server turns it into
// SurPyval's parameters. ``unit`` (the diagram's) puts the unit on the labels.
//
// ``preferSaved`` (the Strategy tools, #294) opens on "Saved model": with
// ``wanted`` (a link's ?model=, "Use this model") chosen, else none chosen
// ("— choose —"), so Compute never runs on a model nobody picked; with no
// saved models it falls back to Type parameters. ``autoPick`` false never picks,
// even ``wanted``. ``onSource`` hears which source is showing ("saved",
// "params", ...), so a tool can say what's missing in the right words.
// ``initialSavedId`` opens on that saved model and emits it (a link's preset).
// ``initialSource`` opens on that source: a dialog that hides the picker and shows it again
// (an RBD block's Two failure modes ticked and unticked) keeps the tab the user chose (NET-J04).
// ``wt`` is a guided walkthrough's anchor (walkthroughs.js).
// ``typeEntry`` (the quick forecast tool, forecast plan 5.5): no Saved model / Type parameters switch. The
// saved-model list carries "Type parameters…" as its first entry, which opens the distribution and its
// parameters, with "Pick a saved model" to go back.
// ``layout="grid"`` (the quick forecast tool): one grid of the shared fields (Field, Select, TextInput) at
// one width: the source switch, then the distribution and its parameters (or the saved model), then
// ``children`` (the unit). The source switch is always "Saved model | Type parameters" (then "Mean"
// where ``meanEntry`` asks for it), in that order (ToolPage.md).
// ``joint`` (an RBD block's non-repairable model: ``{repairable}``) adds "Condition-based":
// one unit of a condition and life model, given its readings.
// ``repairableModels`` (a block in a repairable diagram, #367) adds a "Repairable models" group to
// the saved models: a model fitted on Models › Repairable, how the unit fails between replacements.
// Picking one emits ``{kind: "repairable", source: "saved", modelId, name, form, params, options}``.

// The block model for a saved repairable model (the shape rbd_repairable_blocks stores).
export function repairableRef(doc) {
  const r = doc.results || {};
  const opts = doc.spec?.options || {};
  const options = Object.fromEntries(["m", "baseline"].filter((k) => opts[k] != null && opts[k] !== "").map((k) => [k, opts[k]]));
  return {
    kind: "repairable", source: "saved", modelId: doc.id, name: doc.name,
    form: doc.spec?.model_id || r.model?.id || "crow_amsaa",
    params: (r.params || []).map((p) => ({ name: p.name, value: p.value })),
    ...(Object.keys(options).length ? { options } : {}),
    unit: r.unit || "",
  };
}

// The saved-model select's frame: the shared Field, compact in the stacked picker (a block dialog's panel).
function FieldOr({ grid, label, children }) {
  return <Field label={label} size={grid ? undefined : "compact"}>{children}</Field>;
}

const REP = "rep:"; // a repairable model's id in the saved-model list
const TYPE_ENTRY = "__type__"; // "Type parameters…" in the saved-model list (typeEntry)

export default function ModelPicker({ label, value: stored, onChange, rbdBlock = false, meanEntry = null, unit = "",
                                      preferSaved = false, wanted = null, autoPick = true, initialSavedId = "", wt,
                                      joint = null, onSource = null, repairableModels = false,
                                      degradationModels = false, typeEntry = false, layout = "stack",
                                      children = null, initialSource = null, rateFirst = false,
                                      oneShot = false, wear = false, otherLives = null, onMissing = null }) {
  const value = useMemo(() => typedModel(stored), [stored]);
  const [source, setSource] = useState(() => pickerStartSource({ value, initialSource, oneShot, wear, joint, initialSavedId, preferSaved, meanEntry, rateFirst }));

  const [dists, setDists] = useState([]);
  const [saved, setSaved] = useState([]);
  const [savedLoaded, setSavedLoaded] = useState(false);
  const [forms, setForms] = useState(null); // {distId: {given: [...]}} — which take a mean
  const [distId, setDistId] = useState(
    value?.source === "params" ? value.distribution_id : meanEntry ? "exponential" : "weibull"
  );
  const [pvals, setPvals] = useState(() =>
    Object.fromEntries(
      (value?.source === "params" ? value.params || [] : []).map((p) => [p.name, p.value])
    )
  );
  // An exponential typed in where there's no Mean choice (#1010): MTBF first, kept as typed; the
  // model takes the failure rate it means.
  const [expEntry, setExpEntry] = useState(() => {
    const r = value?.source === "params" && value.distribution_id === "exponential"
      ? Number((value.params || []).find((p) => p.name === "failure_rate")?.value) : NaN;
    return { value: r > 0 ? String(roundSig(1 / r, 6)) : "", as: "mtbf" };
  });
  const [savedId, setSavedId] = useState(
    value?.source === "saved" ? (value.kind === "repairable" ? REP : "") + value.modelId : initialSavedId || ""
  );
  const [repairables, setRepairables] = useState([]);
  // Degradation models, where a tool takes one (their life to the limit), listed as "deg:<id>".
  const [degradations, setDegradations] = useState([]);
  // Mean entry: the mean, the given shape/spread, the parameters it made
  // (shown under the inputs) and the server's reason when it can't.
  // A typed exponential reopens on Mean with its mean filled in (NET-J07).
  const [meanVal, setMeanVal] = useState(() => {
    const m = meanEntry ? exponentialMean(value) : null;
    return m != null ? String(roundSig(m, 6)) : "";
  });
  // A rate that reads like a mean (72 typed into the λ box) is held back from the model until the
  // user picks the rate, enters it as the mean, or keeps it as typed: never saved silently (NET-J07).
  const [keptRates, setKeptRates] = useState({});
  const repairEntry = /repair/i.test(meanEntry || "");
  const meanWord = repairEntry ? "MTTR" : "MTBF";
  const [given, setGiven] = useState({});
  const [meanOut, setMeanOut] = useState(null); // {params} | {error}
  const reqRef = useRef(0);

  useEffect(() => {
    getDistributions()
      // Manual-parameter entry only makes sense for plain parametric
      // distributions — not "best" (a selector) or non-parametric (no params).
      .then((d) => setDists(d.distributions.filter((x) => !x.covariates && !x.nonparametric && x.id !== "best")))
      .catch(() => {});
    // Include proportional-hazards (regression) models: they can't be entered
    // as plain parameters, but a node can reference a saved one and supply
    // covariate values on the calculator.
    listModels()
      // Fits by failure mode (#177) have no single life distribution to pick.
      .then((d) => setSaved(d.models.filter((m) => m.kind !== "competing_risks"
        && !(rbdBlock && m.kind === "nonparametric")
        // A per-demand fit is a chance per demand, not a life: picked under Fixed reliability.
        && !(rbdBlock && m.kind === "per_demand"))))
      .catch(() => {})
      .finally(() => setSavedLoaded(true));
    if (meanEntry) rbdMeanForms().then(setForms).catch(() => setForms({}));
    if (degradationModels) {
      listDegradationModels().then((d) => setDegradations((d.models || []).map((m) => ({ ...m, id: DEG + m.id }))))
        .catch(() => {});
    }
    if (repairableModels) {
      // A proportional-intensity model needs covariates, which a block can't give it.
      listRecurrentModels().then((d) => setRepairables((d.models || []).filter((m) => m.family !== "regression")))
        .catch(() => {});
    }
  }, [rbdBlock, meanEntry, repairableModels, degradationModels]);

  const dist = useMemo(() => dists.find((d) => d.id === distId), [dists, distId]);
  const meanDists = useMemo(() => dists.filter((d) => forms?.[d.id]), [dists, forms]);
  // Mean entry needs a distribution that takes a mean: the exponential (an
  // MTBF on its own) when the one chosen doesn't.
  const meanDistId = forms && !forms[distId] ? "exponential" : distId;

  const modelOf = (id, values) => {
    const d = dists.find((x) => x.id === id);
    return {
      source: "params",
      distribution: d?.name || id,
      distribution_id: id,
      params: values,
    };
  };

  // What a parameter's box takes: a time or a rate also with its unit ("12 years", "35 per million hours").
  const [medianText, setMedianText] = useState(null); // a lognormal's median as typed, else null
  const boxKind = (id, p) => PARAMS[id]?.[p]?.[1] || null;
  const boxValue = (id, p, text) => readEntry(text, unit, boxKind(id, p))?.value ?? null;

  const emitParams = (id, values, kept = keptRates) => {
    const d = dists.find((x) => x.id === id);
    const names = d?.params || [];
    const ok = names.length && names.every((p) => boxValue(id, p, values[p]) !== null);
    const held = meanEntry && names.some((p) => rateLooksLikeMean(id, p, values[p], unit)
      && kept[p] !== String(values[p]));
    onChange(ok && !held ? modelOf(id, names.map((p) => ({ name: p, value: boxValue(id, p, values[p]) }))) : null);
  };

  // A mean (and its shape/spread) to parameters, on the server: SurPyval's
  // own mean, solved for the parameter it leaves free. The latest typing wins.
  const emitMean = (id, mean, givenVals) => {
    const need = forms?.[id]?.given || [];
    const meanValue = readEntry(mean, unit, "mean")?.value ?? null;
    // Counted for a blank or a word too: an answer still on its way (for the "12" of "12 years") is dropped.
    const n = ++reqRef.current;
    if (meanValue === null || need.some((g) => boxValue(id, g, givenVals[g]) === null)) {
      setMeanOut(null);
      onChange(null);
      return;
    }
    onChange(null);
    if (meanValue === 0) {
      setMeanOut({ error: repairEntry ? "Must be above 0. For a repair that takes no time, tick “Repaired instantly”." : "Must be above 0." });
      return;
    }
    rbdBlockModel({
      distribution_id: id,
      mean: meanValue,
      given: Object.fromEntries(need.map((g) => [g, boxValue(id, g, givenVals[g])])),
    })
      .then((out) => {
        if (n !== reqRef.current) return;
        setMeanOut({ params: out.params });
        setPvals(Object.fromEntries(out.params.map((p) => [p.name, p.value])));
        onChange(modelOf(id, out.params));
      })
      .catch((err) => {
        if (n !== reqRef.current) return;
        setMeanOut({ error: err.message });
        onChange(null);
      });
  };

  // Switching to Mean from parameters starts from the model's own mean and
  // shape, so nothing typed is lost.
  const toMean = () => {
    const id = meanDistId;
    const need = forms?.[id]?.given || [];
    const nextGiven = Object.fromEntries(need.map((g) => [g, pvals[g] ?? given[g] ?? ""]));
    setDistId(id);
    setGiven(nextGiven);
    const names = dists.find((x) => x.id === id)?.params || [];
    const complete = id === distId && names.length && names.every((p) => boxValue(id, p, pvals[p]) !== null);
    if (!complete) {
      emitMean(id, meanVal, nextGiven);
      return;
    }
    rbdBlockModel({ distribution_id: id, params: names.map((p) => ({ name: p, value: boxValue(id, p, pvals[p]) })) })
      .then((out) => {
        const m = out.mean != null ? String(roundSig(out.mean, 6)) : "";
        setMeanVal(m);
        emitMean(id, m, nextGiven);
      })
      .catch(() => emitMean(id, meanVal, nextGiven));
  };

  // The latest pick wins: the first choice made for the user (the newest
  // saved model) can still be loading when they pick another one.
  const pickSeq = useRef(null);
  if (!pickSeq.current) pickSeq.current = latestOnly();
  const onPickSaved = async (id) => {
    const current = pickSeq.current();
    setSavedId(id);
    // Nothing is kept while the new pick loads: the dialog's Save waits for it, rather than saving the
    // model picked before (NEW-J10: a block saved as the previous model while the list showed the new).
    onChange(null);
    if (!id) return undefined;
    if (id.startsWith(DEG)) {
      try {
        const doc = await getDegradationModel(id.slice(DEG.length));
        if (current()) onChange(degradationLifeRef(doc));
      } catch {
        if (current()) onChange(null);
      }
      return;
    }
    if (id.startsWith(REP)) {
      try {
        const doc = await getRecurrentModel(id.slice(REP.length));
        if (current()) onChange(repairableRef({ ...doc, id: id.slice(REP.length) }));
      } catch {
        if (current()) onChange(null);
      }
      return;
    }
    try {
      const m = await getModel(id);
      const ref = savedModelRef({ ...m, id });
      if (m.kind === "two_clock") {
        // Two clocks: used at a usage rate (landings per hour, say), the fleet's typical one until changed.
        const at = await modelAtRate(id, { rate: ref.usage_rate });
        if (current()) onChange(twoClockAt(ref, at));
        return;
      }
      if (current()) onChange(ref);
    } catch {
      if (current()) onChange(null);
    }
  };
  // A two-clock model's rate typed in: the life at it, emitted with the reference.
  const [rateBox, setRateBox] = useState(null);
  const [rateError, setRateError] = useState(null);
  const applyRate = async () => {
    if (rateBox == null || value?.kind !== "two_clock") return;
    const parsed = parseRate(rateBox, clockWords(value.clocks, value.unit, value.second_unit));
    if (parsed.error) { setRateError(parsed.error); return; }
    setRateError(null);
    try {
      const at = await modelAtRate(value.modelId, { rate: parsed.rate });
      onChange(twoClockAt(value, at));
      setRateBox(null);
    } catch (e) { setRateError(e.message); }
  };

  // Strategy tools start on a saved model (#294): once the list is in, pick
  // the preferred plain distribution, or fall back to Type parameters. A preset
  // (``initialSavedId``) is picked on mount instead.
  const autoRef = useRef(false);
  useEffect(() => {
    if (!preferSaved || initialSavedId || !savedLoaded || autoRef.current || value || source !== "saved") return;
    autoRef.current = true;
    // Only the model a link asked for: the newest or last-used model was
    // often an unrelated one, and Compute ran on it unnoticed.
    const id = autoPick && wanted && (saved.some((m) => m.id === wanted) || (degradationModels && wanted.startsWith(DEG))) ? wanted : null;
    if (id) onPickSaved(id);
    else if (!saved.length) setSource("params");
    // onPickSaved is this render's; the pick runs once.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [preferSaved, savedLoaded, saved, wanted, value, source]);

  useEffect(() => {
    onSource?.(source);
  }, [source, onSource]);

  useEffect(() => {
    if (initialSavedId) onPickSaved(initialSavedId);
    // Once, on mount: the preset is a starting point, not a binding.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const u = unit ? unitInText(unit) : "";
  // 5e-4 hours, or 35 beside blocks that last 60,000 hours: a failure rate in the mean's box, most likely.
  const looksRate = meanEntry && !repairEntry ? meanLooksLikeRate(meanVal, otherLives, unit) : null;
  const grid = layout === "grid";
  // A repair time's exponential rate is a repair rate, not a failure rate (NET-J07).
  const rateWord = (l) => (repairEntry ? l.replace(/^Failure rate/, "Repair rate") : l);
  const constant = distId === "exponential" && rateFirst; // λDU: what a certificate or a data sheet gives
  const paramFieldLabel = (p) => { const l = rateWord(paramLabel(distId, p, unit)); return constant ? l.replace(/^Failure rate λ/, "Rate λDU") : l; };
  const paramHelp = (p) => readEntry(pvals[p], unit, boxKind(distId, p))?.note
    || (constant && !String(pvals[p] ?? "").trim() ? "As quoted: 6e-7 per hour, 0.6 per million hours or 600 FIT." : null);
  // A lognormal's log-mean from the median people have ("half are back within 24 h"): typed here, it
  // fills the log-mean in, and a log-mean typed shows its median.
  const medianBox = (
    <Field key="median" label={`Median${u ? ` (${u})` : ""}`} size={grid ? undefined : "compact"} optional
           error={numberEntryError(medianText, unit, "time")} help={readEntry(medianText, unit, "time")?.note || "Fills in the log-mean."}>
      <TextInput type="text" inputMode="decimal" value={medianText ?? medianOf(boxValue("lognormal", "mu", pvals.mu))} onChange={(e) => {
        setMedianText(e.target.value);
        const next = { ...pvals, mu: logMeanOf(e.target.value, unit) };
        setPvals(next);
        emitParams("lognormal", next);
      }} />
    </Field>
  );
  // What's still blank of a half-typed entry, for the dialog's line beside its greyed Save.
  const missing = source === "mean"
    ? stillToEnter([{ label: meanEntry, value: readEntry(meanVal, unit, "mean")?.value ?? null },
      ...(forms?.[meanDistId]?.given || []).map((g) => ({ label: GIVEN_LABEL[meanDistId]?.[g] || paramLabel(meanDistId, g, unit), value: boxValue(meanDistId, g, given[g]) }))])
    : source === "params" ? stillToEnter((dist?.params || []).map((p) => ({ label: paramFieldLabel(p), value: boxValue(distId, p, pvals[p]) }))) : null;
  useEffect(() => { onMissing?.(missing); }, [missing]); // eslint-disable-line react-hooks/exhaustive-deps
  // A plain MTBF is an exponential's: one press, not a search of the list, until a number is typed.
  const typedAny = Object.values(pvals).some((v) => v != null && v !== "");
  const distSelect = (options, valueId, onPick) => (grid ? (
    <Field label="Distribution" help={source === "params" && valueId !== "exponential" && !typedAny && options.some((d) => d.id === "exponential")
      ? <Button variant="link" size="sm" onClick={() => onPick("exponential")}>Only have an MTBF?</Button> : null}>
      <Select value={valueId} onChange={onPick} options={options.map((d) => ({ value: d.id, label: d.name }))} />
    </Field>
  ) : (
    <Field label="Distribution" size="compact">
      <Select
        value={valueId}
        onChange={onPick}
        options={options.map((d) => ({ value: d.id, label: d.name }))}
      />
    </Field>
  ));

  return (
    <div className={"picker" + (grid ? " picker-grid" : "")} data-wt={wt}>
      {label && !grid && <div className="picker-label">{label}</div>}
      {!typeEntry && <SegmentedControl
        label={label || "Model source"}
        className="picker-seg"
        value={source}
        onChange={(v) => {
          pickSeq.current(); // a saved model still loading no longer counts
          setSource(v);
          if (v === "mean") toMean();
          else if (v === "params") emitParams(distId, pvals);
          else if (v === "joint" || v === "oneshot" || v === "wear") onChange(null);
          else onPickSaved(savedId);
        }}
        options={[
          // One wording and order everywhere (ToolPage.md): Saved model, then Type parameters.
          { value: "saved", label: "Saved model" },
          { value: "params", label: "Type parameters" },
          ...(meanEntry ? [{ value: "mean", label: "Mean" }] : []),
          ...(wear ? [{ value: "wear", label: "Wear", title: "Wear that builds up to a limit (a floor coating worn by 3 mm): its life from the wear measured today" }] : []),
          ...(oneShot ? [{ value: "oneshot", label: "Fixed reliability", title: "A chance of working that isn't a life: 98% for the mission, or one-shot, each time it's called on (an igniter, a relay)" }] : []),
          ...(joint ? [{ value: "joint", label: "Condition and life", title: "One unit of a condition and life model (remaining life from its readings)" }] : []),
        ]}
      />}

      {source === "joint" ? (
        <JointBlockSource value={value} onChange={onChange} repairable={!!joint?.repairable} />
      ) : null}

      {source === "oneshot" ? <OneShotFields value={value} onChange={onChange} unit={unit} /> : null}
      {source === "wear" ? <WearFields value={value} onChange={onChange} unit={unit} /> : null}

      {source === "joint" || source === "oneshot" || source === "wear" ? null : source === "mean" ? (
        <>
          {distSelect(meanDists, meanDistId, (id) => {
            const need = forms?.[id]?.given || [];
            const nextGiven = Object.fromEntries(need.map((g) => [g, given[g] ?? ""]));
            setDistId(id);
            setGiven(nextGiven);
            emitMean(id, meanVal, nextGiven);
          })}
          <div className="param-fields">
            <Field label={`${meanEntry}${u ? ` (${u})` : ""}`} size="compact" className="param-mean" error={numberEntryError(meanVal, unit, "mean")}
                   // Before anything's typed: that it takes a figure as the supplier quotes it.
                   help={readEntry(meanVal, unit, "mean")?.note || (String(meanVal).trim() ? null
                     : repairEntry ? "As quoted: 8, 30 min or 2 days." : "As quoted: 26,500, 11 years, 5e-4 per hour or 85 per million hours.")}>
              <TextInput
                type="text" inputMode="decimal"
                value={meanVal}
                onChange={(e) => {
                  setMeanVal(e.target.value);
                  emitMean(meanDistId, e.target.value, given);
                }}
              />
            </Field>
            {(forms?.[meanDistId]?.given || []).map((g) => (
              <Field label={GIVEN_LABEL[meanDistId]?.[g] || paramLabel(meanDistId, g, unit)} key={g} size="compact"
                     error={numberEntryError(given[g], unit, boxKind(meanDistId, g))} help={readEntry(given[g], unit, boxKind(meanDistId, g))?.note}>
                <TextInput
                  type="text" inputMode="decimal"
                  value={given[g] ?? ""}
                  onChange={(e) => {
                    const next = { ...given, [g]: e.target.value };
                    setGiven(next);
                    emitMean(meanDistId, meanVal, next);
                  }}
                />
              </Field>
            ))}
          </div>
          {looksRate && (
            <InlineError warning className="rbd-dlg-echo" data-testid="mean-looks-like-rate">
              {looksRate.text}{" "}
              <Button variant="link" size="sm" onClick={() => { setMeanVal(looksRate.use); emitMean(meanDistId, looksRate.use, given); }}>
                Use {looksRate.use}
              </Button>
            </InlineError>
          )}
          {meanOut?.error && <InlineError>{meanOut.error}</InlineError>}
          {meanOut?.params && (
            <p className="rbd-dlg-echo text-muted sm">
              {meanOut.params
                .map((p) => rateWord(smallRateText(p, unit) || `${paramLabel(meanDistId, p.name, unit)} ${formatNumber(p.value, { sig: 4 })}`))
                .join(" · ")}
            </p>
          )}
        </>
      ) : source === "params" ? (
        <>
          {typeEntry && saved.length > 0 && (
            <Button variant="link" size="sm" className="picker-back" onClick={() => { setSource("saved"); onPickSaved(savedId === TYPE_ENTRY ? "" : savedId); }}>
              Pick a saved model
            </Button>
          )}
          {distSelect(dists, distId, (id) => {
            setDistId(id);
            setPvals({});
            setMedianText(null);
            setExpEntry({ value: "", as: "mtbf" });
            onChange(null);
          })}
          {distId === "exponential" && !meanEntry ? (
            <ExponentialLifeField value={expEntry.value} as={expEntry.as} unit={unit} onChange={(e) => {
              setExpEntry(e);
              const rate = exponentialRate(e.as, e.value, unit);
              const next = { failure_rate: Number.isFinite(rate) ? rate : "" };
              setPvals(next);
              emitParams("exponential", next);
            }} />
          ) : grid ? [...(distId === "lognormal" ? [medianBox] : []), ...(dist?.params || []).map((p) => (
            <Field key={p} label={paramFieldLabel(p)} error={numberEntryError(pvals[p], unit, boxKind(distId, p))}
                   help={readEntry(pvals[p], unit, boxKind(distId, p))?.note}>
              <TextInput inputMode="decimal" value={pvals[p] ?? ""} onChange={(e) => {
                const next = { ...pvals, [p]: e.target.value };
                setPvals(next);
                if (p === "mu") setMedianText(null);
                emitParams(distId, next);
              }} />
            </Field>
          ))] : <div className="param-fields">
            {distId === "lognormal" && medianBox}
            {(dist?.params || []).map((p) => (
              <Field label={paramFieldLabel(p)} key={p} size="compact" error={numberEntryError(pvals[p], unit, boxKind(distId, p))}
                     help={paramHelp(p)}>
                <TextInput
                  type="text" inputMode="decimal"
                  value={pvals[p] ?? ""}
                  onChange={(e) => {
                    const next = { ...pvals, [p]: e.target.value };
                    setPvals(next);
                    if (p === "mu") setMedianText(null);
                    emitParams(distId, next);
                  }}
                />
              </Field>
            ))}
          </div>}
          {!(distId === "exponential" && !meanEntry) && (dist?.params || []).map((p) => {
            // An MTBF typed into the rate box (4,000 for 0.00025 per hour): asked, never changed for the user.
            const looks = rateLooksLikeMean(distId, p, pvals[p], unit, meanWord);
            if (!looks) return null;
            const typed = String(pvals[p]);
            const kept = keptRates[p] === typed;
            return (
              <InlineError warning key={`looks-${p}`} className="rbd-dlg-echo" data-testid="rate-looks-like-mean">
                {looks.text}{" "}
                <Button variant="link" size="sm" onClick={() => {
                  const next = { ...pvals, [p]: String(looks.rate) };
                  setPvals(next);
                  emitParams(distId, next);
                }}>Use {formatPlain(looks.rate)}</Button>
                {meanEntry && (
                  <>
                    {" "}
                    <Button variant="link" size="sm" onClick={() => {
                      setSource("mean");
                      setMeanVal(typed);
                      emitMean(meanDistId, typed, given);
                    }}>Enter {typed} as the {meanWord}</Button>
                    {!kept && (
                      <>
                        {" "}
                        <Button variant="link" size="sm" onClick={() => {
                          const next = { ...keptRates, [p]: typed };
                          setKeptRates(next);
                          emitParams(distId, pvals, next);
                        }}>Keep {typed} as the rate</Button>
                      </>
                    )}
                    {!kept && <span className="text-muted"> Save waits until you choose.</span>}
                  </>
                )}
              </InlineError>
            );
          })}
        </>
      ) : saved.length === 0 && !repairables.length && !degradations.length ? (
        <EmptyState inline>No saved distribution models yet.</EmptyState>
      ) : (
        <FieldOr grid={grid} label="Model">
          <Select
            value={savedId}
            onChange={(id) => {
              if (typeEntry && id === TYPE_ENTRY) {
                pickSeq.current();
                setSource("params");
                emitParams(distId, pvals);
                return;
              }
              onPickSaved(id);
            }}
            searchable={saved.length + repairables.length + degradations.length > 8}
            ariaLabel={label ? `${label}: saved model` : "Saved model"}
            placeholder="— choose —"
            options={[
              { value: "", label: "— choose —" },
              ...(typeEntry ? [{ value: TYPE_ENTRY, label: "Type parameters…", hint: "A distribution and its parameters" }] : []),
              ...(repairables.length || degradations.length ? [{ heading: "Non-repairable models" }] : []),
              ...saved.map((m) => ({
                value: m.id,
                label: m.name,
                savedAt: m.created_at,
                // The unit too: a class's model fitted from maintenance records is in days.
                hint: m.distribution + (m.kind === "regression" ? ", covariates" : "")
                  + (m.unit ? ` · ${unitInText(m.unit)}` : ""),
              })),
              ...(degradations.length ? [{ heading: "Degradation models (life to the limit)" }] : []),
              ...degradations.map((m) => ({
                value: m.id,
                label: m.name,
                savedAt: m.created_at,
                hint: (m.path_model ? `${m.path_model} path` : "Degradation") + (m.unit ? ` · ${unitInText(m.unit)}` : ""),
              })),
              ...(repairables.length ? [{ heading: "Repairable models" }] : []),
              ...repairables.map((m) => ({
                value: REP + m.id,
                label: m.name,
                savedAt: m.created_at,
                hint: (m.model || "Repairable") + (m.unit ? ` · ${unitInText(m.unit)}` : ""),
              })),
            ]}
          />
        </FieldOr>
      )}
      {children}
      {rbdBlock && source === "saved" && blockConversion(value, unit) && (
        // A model fitted in another unit of the diagram's kind: converted by the analysis.
        <p className="text-muted">{`${blockConversion(value, unit).text}: the analysis converts its life to the diagram's unit.`}</p>
      )}
      {source === "saved" && value?.kind === "two_clock" && (
        <>
          <Field label={rateLabel(clockWords(value.clocks, value.unit, value.second_unit))} size="compact" error={rateError || null}
                 help={value.rate_words ? `${value.rate_words}: a life on two clocks, used at this rate.`
                   : rateHint(clockWords(value.clocks, value.unit, value.second_unit))}>
            <TextInput type="text" inputMode="decimal"
                       aria-label={rateLabel(clockWords(value.clocks, value.unit, value.second_unit))}
                       value={rateBox ?? rateText(value.usage_rate)}
                       onChange={(e) => setRateBox(e.target.value)} onBlur={applyRate}
                       onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); applyRate(); } }} />
          </Field>
          {rbdBlock && (
            // Usage counts are phase behaviour: a mission's phases count the second clock; this rate fills in only
            // for answers over time and a phase that counts none.
            <p className="rbd-dlg-echo text-muted sm">{`In a mission, each phase counts its ${clockWords(value.clocks, value.unit, value.second_unit).second_word}: `
              + "this rate is only the fallback, for answers over time and a phase that counts none."}</p>
          )}
        </>
      )}
    </div>
  );
}
