import { useEffect, useState } from "react";
import Select from "./Select.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import { getAltModel, getModel, listAltModels, listModels } from "../api.js";
import { betaSource } from "../requirement.js";
import "./Requirement.css";
import { formatBound, formatNumber } from "../format.js";
import Callout from "./ui/Callout.jsx";

// "Use β from a saved model" in the demonstration test (#295): pick a saved
// Weibull model (non-repairable, or an accelerated life fit, whose shape is
// the same at every stress), see its β and its interval, and plan with the estimate or
// the conservative lower bound. ``source`` is { name, estimate, lower,
// upper, modelId? } or null; ``onSource(source, unit)`` sets it (null clears
// it); ``bound`` is "estimate" | "lower".

// β with three figures, keeping a decimal: 1.0, 2.08, 5.1.
export function fmtBeta(v) {
  const s = formatNumber(v);
  return s === "—" || /[.,e]/.test(s) ? s : `${s}.0`;
}

const isWeibull = (m) => m.kind === "distribution" && /^weibull$/i.test(String(m.distribution || "").trim());
const isWeibullAlt = (m) => /^weibull$/i.test(String(m.distribution || "").trim());
// An accelerated life model's id in the picker: "alt:<id>".
const ALT = "alt:";

export default function DemoShapeSource({ source, onSource, bound, onBound }) {
  const [picking, setPicking] = useState(false);
  const [models, setModels] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!picking || models) return;
    Promise.all([listModels(), listAltModels().catch(() => ({ models: [] }))])
      .then(([d, a]) => setModels([
        ...(d.models || []).filter(isWeibull),
        ...(a.models || []).filter(isWeibullAlt).map((m) => ({ ...m, id: `${ALT}${m.id}`, name: `${m.name} · accelerated life` })),
      ]))
      .catch((err) => setError(err.message));
  }, [picking, models]);

  const pick = async (id) => {
    setError(null);
    try {
      const alt = id.startsWith(ALT);
      const realId = alt ? id.slice(ALT.length) : id;
      const full = alt ? await getAltModel(realId) : await getModel(realId);
      const src = betaSource(full.results, full.name, realId);
      if (!src) throw new Error("That model has no Weibull shape β.");
      onSource(src, full.results?.unit || "");
      setPicking(false);
    } catch (err) {
      setError(err.message);
    }
  };

  if (source) {
    const hasCi = source.lower != null && source.upper != null;
    return (
      <div className="demo-beta stack items-start">
        <p className="demo-beta-line text-muted">
          β from <b>{source.name}</b>:{" "}
          {hasCi
            ? formatBound(source.estimate, { lower: source.lower, upper: source.upper }, { form: "sentence", fmt: fmtBeta })
            : `${fmtBeta(source.estimate)} (no interval)`}
          <button type="button" className="link demo-beta-clear" onClick={() => onSource(null)}>Don't use</button>
        </p>
        {hasCi && (
          <SegmentedControl
            label="Which β to plan with"
            size="sm"
            value={bound}
            onChange={onBound}
            options={[
              { value: "estimate", label: `Estimate ${fmtBeta(source.estimate)}` },
              { value: "lower", label: `Lower bound ${fmtBeta(source.lower)} (conservative)`,
                title: "The safe side when each unit runs longer than the mission" },
            ]}
          />
        )}
      </div>
    );
  }

  if (!picking) {
    return (
      <div className="demo-beta stack items-start">
        <button type="button" className="link quiet" onClick={() => setPicking(true)}>Use β from a saved model</button>
      </div>
    );
  }
  return (
    <div className="demo-beta stack items-start">
      <div className="demo-beta-pick cluster gap-3">
        <Select
          value=""
          onChange={pick}
          placeholder={models == null ? "Loading…" : models.length ? "Choose a Weibull model" : "No saved Weibull models"}
          disabled={!models?.length}
          options={(models || []).map((m) => ({ value: m.id, label: m.name, savedAt: m.created_at }))}
        />
        <button type="button" className="link" onClick={() => setPicking(false)}>Cancel</button>
      </div>
      {error && <Callout tone="danger">{error}</Callout>}
    </div>
  );
}
