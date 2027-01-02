import { useEffect, useState } from "react";
import Plot from "./Plot.jsx";
import { CheckCard } from "./model/ModelLayouts.jsx";
import Panel from "./Panel.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { fitLine, referenceLine, legendBg } from "../plotTheme.js";
import { degradationInducedLife } from "../api.js";
import { formatCount, formatNumber, formatPercent, roundSig } from "../format.js";
import { reliabilityAt, routesCheck, timeAtReliability } from "../degradationFrame.js";
import { unitInText } from "./unitText.js";
import Loading from "./ui/Loading.jsx";
import { InlineError } from "./ui/Callout.jsx";

// The degradation model's induced life, a check on its Diagnostics tab: the
// failure-time distribution the path model itself implies (Lu-Meeker: path
// parameters drawn from the fitted population, each run to the threshold),
// beside the non-repairable model fitted to the items' crossing times. The
// two agreeing is evidence the model hangs together. Every number comes from
// the server; a model's first answer is kept for the page's life, so going
// back to the tab doesn't draw the paths again.
const first = new Map();

const SMALL = { margin: { t: 6, r: 10, b: 40, l: 50 } };

// The induced life of a saved model: its first answer (reliability at a
// round time near the median, the time to 90%), and ``ask(time, relPct)``
// for another.
export function useInducedLife(modelId) {
  const [data, setData] = useState(() => first.get(modelId) || null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!modelId || first.has(modelId)) return undefined;
    let live = true;
    degradationInducedLife(modelId, { reliability: [0.9] })
      .then((d) => {
        if (!live) return null;
        if (d.median == null) return d;
        const start = roundSig(d.median, 2); // a round time near the median
        return degradationInducedLife(modelId, { times: [start], reliability: [0.9] });
      })
      .then((d) => {
        if (!live || !d) return;
        first.set(modelId, d);
        setData(d);
      })
      .catch((err) => live && setError(err.message || "Couldn't compute the induced life."));
    return () => { live = false; };
  }, [modelId]);
  const ask = async (time, relPct) => {
    setBusy(true);
    setError(null);
    try {
      const body = { reliability: [relPct / 100] };
      if (time !== "" && Number.isFinite(Number(time)) && Number(time) >= 0) body.times = [Number(time)];
      setData(await degradationInducedLife(modelId, body));
    } catch (err) {
      setError(err.message || "Couldn't compute the induced life.");
    } finally {
      setBusy(false);
    }
  };
  return { data, error, busy, ask };
}

// "Do the two routes to a life agree?": the two reliability curves, and the
// figures on their medians.
export function InducedLifeCheck({ induced, unit, name }) {
  const { data, error } = induced;
  const v = routesCheck(data, unit);
  let body;
  let finding = v?.words || null;
  if (!data) {
    body = <p className="text-muted">{error || "Drawing 10,000 paths from the fitted population…"}</p>;
    finding = null;
  } else if (!data.available) {
    body = <p className="text-muted">No induced life for this model: {data.reason}</p>;
  } else {
    const curve = data.curve || {};
    const traces = [];
    if (curve.life_sf) {
      traces.push(referenceLine({ x: curve.x, y: curve.life_sf, name: "Fit to the crossing times", hoverinfo: "skip" }));
    }
    traces.push(fitLine({
      x: curve.x, y: curve.sf, name: "Induced by the path model",
      hovertemplate: `%{x:,.4~g}${unit ? ` ${unitInText(unit)}` : ""}: R=%{y:.3f}<extra></extra>`,
    }));
    body = (
      <Plot
        fill
        data={traces}
        download={`${name || "Degradation model"} — induced life`}
        layout={{
          ...SMALL,
          showlegend: true,
          // Bottom left: the curves start at the top left and fall away right.
          legend: { x: 0.01, xanchor: "left", y: 0.02, yanchor: "bottom", bgcolor: legendBg() },
          xaxis: { title: { text: unit ? `Time (${unit})` : "Time" }, rangemode: "tozero" },
          yaxis: { title: { text: "Reliability" }, range: [0, 1.02] },
        }}
      />
    );
  }
  return (
    <CheckCard chart question="Do the two routes to a life agree?" term="induced life, Lu–Meeker"
               finding={finding}
               footer={data?.available && (
                 <p className="text-muted">
                   Solid: {formatCount(Number(data.n_samples || 0))} paths drawn from the fitted population, each
                   run to the threshold. Dashed: the life model fitted to the items' own crossing times.
                   {data.curve?.beyond > 0 && <> The chart stops at {formatNumber(data.curve.x[data.curve.x.length - 1])}{unit ? ` ${unitInText(unit)}` : ""}: {formatPercent(data.curve.beyond)} of the drawn paths cross later or never.</>}
                 </p>
               )}>
      {body}
    </CheckCard>
  );
}

// The induced life's figures, and a time or reliability to read it at. Each has the other route's figure under it
// (``curves``: the life fitted to the crossing times, which the Calculator reads), so the two don't pass for one
// question answered twice.
export function InducedLifeCard({ induced, unit, curves = null }) {
  const { data, error, busy, ask } = induced;
  const [t, setT] = useState(() => (data?.at_times?.[0]?.t != null ? String(data.at_times[0].t) : ""));
  const [relPct, setRelPct] = useState(90);
  const [seeded, setSeeded] = useState(!!data?.at_times?.length);
  if (!seeded && data?.at_times?.[0]?.t != null) {
    setSeeded(true);
    setT(String(data.at_times[0].t));
  }
  if (!data?.available) return null;
  const u = unit ? ` ${unitInText(unit)}` : "";
  const atT = data.at_times?.[0];
  const atR = data.at_reliability?.[0];
  const commit = () => ask(t, relPct);
  const crossing = (words) => (words ? `by the crossing times, as the Calculator: ${words}` : undefined);
  const calcR = atT && reliabilityAt(curves, atT.t)?.value;
  const calcT = atR && timeAtReliability(curves, atR.reliability)?.value;
  return (
    <Panel mode="inline" compact className="mf-flex-none deg-induced" title="Induced life" sub="a new item's, by the path model">
      <div className="calc-eval-body deg-induced-inputs">
        <Field size="compact" label="Time">
          <QuantityInput min="0" suffix={unit ? unitInText(unit) : null} chars={8} value={t}
                         onChange={setT} onBlur={commit}
                         onKeyDown={(e) => { if (e.key === "Enter") commit(); }} />
        </Field>
        <Field size="compact" label="Reliability">
          <QuantityInput inputMode="numeric" min="1" max="99" step="1" unit="%" chars={4} value={relPct}
                         onChange={(v) => setRelPct(Number(v))} onBlur={commit}
                         onKeyDown={(e) => { if (e.key === "Enter") commit(); }} />
        </Field>
      </div>
      {/* The figures under the time and reliability they're read at: the Panel's ruled rows. */}
      <Panel.Facts className="deg-induced-facts" facts={[
        atT && { key: "at-t", label: `Reliability at ${formatNumber(atT.t)}${u}`,
                 value: atT.reliability != null ? formatPercent(atT.reliability, { sig: 3 }) : "—",
                 bound: crossing(calcR != null && formatPercent(calcR, { sig: 3 })) },
        atR && { key: "at-r", label: `Time to ${formatNumber(atR.reliability * 100)}% reliability`,
                 value: atR.t != null ? `${formatNumber(atR.t)}${u}` : "never reached",
                 bound: crossing(calcT != null && `${formatNumber(calcT)}${u}`) },
        { key: "median", label: "Median life", value: `${formatNumber(data.median)}${u}`,
          bound: crossing(data.life_median != null && `${formatNumber(data.life_median)}${u}`) },
        // Some paths never reaching the threshold make the mean infinite.
        data.mean != null && !(data.prob_never_fails > 0) && { key: "mean", label: "Mean life", value: `${formatNumber(data.mean)}${u}` },
        data.prob_never_fails > 0 && { key: "never", label: "Never reach the threshold", value: formatPercent(data.prob_never_fails) },
      ]} />
      {busy && <Loading inline as="p" label="Calculating…" className="mf-pad" />}
      {error && <InlineError className="mf-pad">{error}</InlineError>}
    </Panel>
  );
}
