import { RunButton } from "./ToolPage.jsx";
import "./OverhaulReplace.css";
import { useEffect, useMemo, useRef, useState } from "react";
import Select from "./Select.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import Fold from "./ui/Fold.jsx";
import SaveAnalysisButton from "./SaveAnalysisButton.jsx";
import OverhaulReplaceResult from "./OverhaulReplaceResult.jsx";
import { repairableRef } from "./ModelPicker.jsx";
import { getRecurrentModel, listRecurrentModels, overhaulReplace } from "../api.js";
import { unitInText } from "./unitText.js";
import { useCurrency } from "../WorkspaceProvider.jsx";
import { costLabel, formatCost } from "../money.js";
import {
  TYPED_FORMS, modelUnit, overhaulReplaceBody, overhaulReplaceInputs, overhaulReplaceMissing, startsReplaceOnly, usableRepairable,
} from "../overhaulReplace.js";
import { keepTyped, lastTyped } from "../typedMemory.js";
import Callout from "./ui/Callout.jsx";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import { QuantityInput } from "./ui/QuantityInput.jsx";

// Overhaul every X, replace after N overhauls: the one tool for it, on Strategy › Overhaul and
// replace, a repairable model's Plan ahead tab and the Explorer's table pane (a model's Strategy).
//
//   modelId     a saved repairable model, chosen (the model's own page, the Explorer)
//   lockModel   that model only: no picker (the model's page and the Explorer)
//   presets     starting figures {cost_repair, cost_overhaul, cost_replace, overhaul_restores, ...}
//   extraInputs kept with a saved analysis (the Explorer: the position's model row)
//   onSaved     after Save (the Explorer shows the model's Strategy item)
export default function OverhaulReplace({ modelId = null, lockModel = false, presets = {}, extraInputs = null,
  defaultName = null, compact = false }) {
  const currency = useCurrency();
  // Back, a reload or another tab: the form as it was left (typedMemory.js), unless the address fills it in.
  const preset = Object.fromEntries(Object.entries(presets || {})
    .filter(([, v]) => v !== null && v !== undefined && v !== "").map(([k, v]) => [k, String(v)]));
  const memory = `overhaul-replace:${lockModel ? modelId : "page"}`;
  const [kept] = useState(() => (Object.keys(preset).length || (modelId && !lockModel) ? {} : lastTyped(memory)));
  const [source, setSource] = useState(kept.source || "saved");
  const [saved, setSaved] = useState(null); // the list of usable saved models
  const [savedId, setSavedId] = useState(modelId || kept.savedId || "");
  const [model, setModel] = useState(null);
  const [modelError, setModelError] = useState(null);
  const [form, setForm] = useState(kept.form || "crow_amsaa");
  const [alpha, setAlpha] = useState(kept.alpha || "");
  const [beta, setBeta] = useState(kept.beta || "");
  const [unit, setUnit] = useState(kept.unit || "");
  const [f, setF] = useState(() => kept.f || { ...preset, replace_only: startsReplaceOnly(preset) });
  const [result, setResult] = useState(null);
  const [ran, setRan] = useState(null); // the inputs the result is for
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  const none = !!f.replace_only; // not overhauled: when to replace it

  useEffect(() => {
    if (lockModel) return undefined;
    let live = true;
    listRecurrentModels().then((d) => live && setSaved((d.models || []).filter(usableRepairable)))
      .catch(() => live && setSaved([]));
    return () => { live = false; };
  }, [lockModel]);
  // With no saved repairable models, the parameters.
  useEffect(() => { if (saved && !saved.length && !modelId) setSource("params"); }, [saved, modelId]);

  // The saved model chosen, read in full (its form and parameters, kept with a saved analysis).
  useEffect(() => {
    if (source !== "saved" || !savedId) { if (source === "saved") setModel(null); return undefined; }
    let live = true;
    setModelError(null);
    getRecurrentModel(savedId).then((doc) => {
      if (!live) return;
      const fam = doc.results?.family || "nhpp";
      if (fam !== "nhpp") {
        setModel(null);
        setModelError("This is an imperfect-repair or covariate model: overhaul and replace needs a minimal-repair "
          + "model (Crow-AMSAA, Duane, HPP or Cox-Lewis), whose failures can be worked out from any age.");
        return;
      }
      setModel(repairableRef(doc));
    }).catch((e) => live && (setModel(null), setModelError(e.message)));
    return () => { live = false; };
  }, [source, savedId]);

  const typed = useMemo(() => (source === "params"
    ? { source: "params", form, params: [alpha, beta], unit: "" } : null), [source, form, alpha, beta]);
  const chosen = source === "params" ? typed : model;
  const missing = overhaulReplaceMissing({ model: chosen, f, unit });
  const inputsNow = chosen && !missing ? JSON.stringify(overhaulReplaceBody(chosen, f, unit)) : null;
  const stale = !!result && inputsNow !== ran;
  const ut = unitInText(modelUnit(chosen, unit) || "");

  useEffect(() => {
    keepTyped(memory, { source, savedId, form, alpha, beta, unit, f, asked: !!result });
  }, [memory, source, savedId, form, alpha, beta, unit, f, result]);
  // An answer was showing when the page was left: worked out again as it opens.
  const again = useRef(!!kept.asked);
  useEffect(() => {
    if (!again.current || !inputsNow) return;
    again.current = false;
    run();
  }, [inputsNow]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async () => {
    setLoading(true);
    setError(null);
    try {
      const body = overhaulReplaceBody(chosen, f, unit);
      setResult(await overhaulReplace(body));
      setRan(JSON.stringify(body));
    } catch (e) {
      setError(e.message);
      setResult(null);
    } finally {
      setLoading(false);
    }
  };

  const money = (k, label, hint) => (
    <Field label={costLabel(label, currency)}>
      <TextInput type="number" inputMode="decimal" min="0" step="any" value={f[k] ?? ""} onChange={set(k)} placeholder={hint} />
    </Field>
  );
  const hours = (k, label) => (
    <Field label={label}>
      <TextInput type="number" inputMode="decimal" min="0" step="any" value={f[k] ?? ""} onChange={set(k)} placeholder="optional" />
    </Field>
  );

  return (
    <div className={"strategy-tool overhaul-replace" + (compact ? " is-compact" : "")}>
      <div className="strategy-form stack gap-4">
        {!lockModel && (
          <SegmentedControl size="sm" label="Repairable model" value={source} onChange={setSource}
            options={[{ value: "saved", label: "Saved model" }, { value: "params", label: "Type parameters" }]} />
        )}
        {!lockModel && source === "saved" && (
          <Field label="Repairable model (minimal repair)" className="or-model">
            <Select value={savedId} onChange={setSavedId} searchable ariaLabel="Repairable model"
              placeholder={saved && !saved.length ? "No saved repairable models yet" : "— choose —"}
              options={(saved || []).map((m) => ({ value: m.id, label: m.name, hint: [m.model, m.unit].filter(Boolean).join(" · "), savedAt: m.created_at }))} />
          </Field>
        )}
        {lockModel && model && (
          <p className="text-muted or-model-fixed">Model: <b>{model.name}</b>{model.unit ? ` · ${unitInText(model.unit)}` : ""}</p>
        )}
        {modelError && <p className="text-muted" role="note">! {modelError}</p>}
        {source === "params" && !lockModel && (
          <div className="strategy-costs items-start">
            <Field label="Form">
              <Select value={form} onChange={setForm} ariaLabel="Model form" options={TYPED_FORMS} />
            </Field>
            <Field label="Scale alpha" help="Expects (t / alpha)^beta failures by age t">
              <TextInput type="number" inputMode="decimal" min="0" step="any" value={alpha} onChange={(e) => setAlpha(e.target.value)} />
            </Field>
            <Field label="Shape beta">
              <TextInput type="number" inputMode="decimal" min="0" step="any" value={beta} onChange={(e) => setBeta(e.target.value)} />
            </Field>
            <Field label="Unit of the model's times">
              <TextInput placeholder="e.g. flight hours" value={unit} onChange={(e) => setUnit(e.target.value)} />
            </Field>
          </div>
        )}
        <Field label="Between replacements" as="fieldset">
          <SegmentedControl size="sm" label="Between replacements" value={none ? "repair" : "overhaul"}
            onChange={(v) => setF((x) => ({ ...x, replace_only: v === "repair" }))}
            options={[{ value: "overhaul", label: "Repaired and overhauled" }, { value: "repair", label: "Repaired only" }]} />
        </Field>
        <div className="strategy-costs items-start">
          {money("cost_repair", "Repair cost, per failure")}
          {!none && money("cost_overhaul", "Overhaul cost")}
          {money("cost_replace", "Replacement cost")}
          <Field label="Replaced now at" help={`${ut || "the model's unit"} · priced beside the best`}>
            <TextInput type="number" inputMode="decimal" min="0" step="any" value={f.current_interval ?? ""}
              onChange={set("current_interval")} placeholder="optional" />
          </Field>
          <Field label="Use a year" help={`${ut || "the model's unit"} · gives costs a year too`}>
            <TextInput type="number" inputMode="decimal" min="0" step="any" value={f.use_per_year ?? ""}
              onChange={set("use_per_year")} placeholder="optional" />
          </Field>
          {!none && (
            <Field label="Most overhauls to search">
              <TextInput type="number" inputMode="numeric" min="1" max="60" step="1" value={f.max_overhauls ?? ""}
                onChange={set("max_overhauls")} placeholder="19" />
            </Field>
          )}
          {/* Last in the row: its help sits under it, never under the field before (it was a line under the row). */}
          {!none && (
            <Field label="An overhaul takes off (% of its age)"
                   help="100% makes it as good as new; 50% takes off half its age. Ask whoever does the overhaul.">
              <QuantityInput label="An overhaul takes off (% of its age)" unit="%" chars={4} min="0" max="100"
                value={f.overhaul_restores ?? ""} onChange={(v) => setF((x) => ({ ...x, overhaul_restores: v }))} />
            </Field>
          )}
        </div>
        <Fold className="or-downtime" title="Downtime (optional)" summary={downtimeSummary(f, currency)}>
          <div className="strategy-costs">
            {hours("downtime_repair", "Hours down per repair")}
            {!none && hours("downtime_overhaul", "Hours down per overhaul")}
            {hours("downtime_replace", "Hours down per replacement")}
            {money("downtime_cost", "Cost of an hour down", "optional")}
          </div>
          <p className="field-help">Downtime is added to each event's cost. The model's clock{ut ? ` (${ut})` : ""} stops while the unit is down.</p>
        </Fold>
        <RunButton onClick={run} busy={loading} stale={!!result && stale} reason={missing || null} />
      </div>

      {error && <Callout tone="danger">{error}</Callout>}
      {result && stale && <p className="text-muted" role="status">The inputs changed: Calculate again to update the answer below.</p>}
      {result && (
        <OverhaulReplaceResult
          result={result}
          name={chosen?.name}
          compact={compact}
          actions={ran && chosen && (
            <SaveAnalysisButton
              kind="overhaul_replace"
              inputs={overhaulReplaceInputs(chosen, f, unit, extraInputs || {})}
              defaultName={defaultName || `${none ? "Replacement interval" : "Overhaul and replace"}${chosen.name ? ` · ${chosen.name}` : ""}`}
            />
          )}
        />
      )}
    </div>
  );
}

// What the Downtime fold holds while it's folded ("2 h a repair · $500 an hour down"), so nothing
// set inside is hidden; "" when nothing is.
function downtimeSummary(f, currency) {
  const set = (k) => f?.[k] !== "" && f?.[k] != null && Number.isFinite(Number(f[k]));
  return [
    set("downtime_repair") && `${f.downtime_repair} h a repair`,
    !f?.replace_only && set("downtime_overhaul") && `${f.downtime_overhaul} h an overhaul`,
    set("downtime_replace") && `${f.downtime_replace} h a replacement`,
    set("downtime_cost") && `${formatCost(f.downtime_cost, currency)} an hour down`,
  ].filter(Boolean).join(" · ");
}
