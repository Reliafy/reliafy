// A life on two clocks (hours and starts, flight hours and landings...), in the model
// frame's tabs: "Life at a rate" (the answer at a usage rate: the fleet's typical one
// first, any other typed), "Model characteristics" (what one unit of the second clock
// costs, the test that it matters, the life at the fleet's low, typical and high rates,
// the parameters) and Data. Every word uses the model's units. A fresh fit asks its at_rate_path; a saved model its
// /at-rate route.
import { useEffect, useRef, useState } from "react";
import TwoClockLife from "./TwoClockLife.jsx";
import DataTab from "./model/DataTab.jsx";
import { ModelTabs } from "./model/ModelFrame.jsx";
import { ScrollCard, TablePanel } from "./model/ModelLayouts.jsx";
import { fitAtRate, modelAtRate } from "../api.js";
import { modelTabs, resolveTab } from "../modelFrame.js";
import { formatBound, formatNumber } from "../format.js";
import { unitInText } from "./unitText.js";
import { clockWords, kTestWords, kWords, rateLabel } from "../twoClocks.js";

const pText = (p) => (p == null ? "—" : p < 0.001 ? "< 0.001" : formatNumber(p, { sig: 2 }));

export default function TwoClockResult({ result, modelId = null, split = null, datasetId = null,
                                         tab: wanted = undefined, onTab = null }) {
  const tabs = modelTabs(result) || [];
  const [own, setOwn] = useState(() => resolveTab(tabs, wanted));
  const tab = resolveTab(tabs, wanted !== undefined && onTab ? wanted : own);
  const setTab = (id) => { setOwn(id); onTab?.(id); };
  const [atRate, setAtRate] = useState(result.at_rate || null);
  const [busy, setBusy] = useState(false);
  const unit = result.unit || "Hours";
  const u = unitInText(unit) || "hours";
  const words = clockWords(result.clocks, u, result.second_unit);

  const ask = async (rate) => {
    setBusy(true);
    try {
      const path = result.functions?.at_rate_path;
      const out = modelId ? await modelAtRate(modelId, { rate }) : path ? await fitAtRate(path, { rate }) : null;
      if (out) setAtRate(out);
    } finally { setBusy(false); }
  };

  // No rate saved with the model (typed in from parameters, no fleet to take a typical rate from):
  // show the life with none of the second clock, so the tab opens on an answer, and say so.
  const asked = useRef(false);
  const canAsk = !!(modelId || result.functions?.at_rate_path);
  useEffect(() => {
    if (tab !== "rate" || atRate || asked.current || !canAsk) return;
    asked.current = true;
    ask(0).catch(() => {});
  }, [tab, atRate, canAsk]); // eslint-disable-line react-hooks/exhaustive-deps
  const noRate = result.default_rate == null && atRate?.rate === 0
    ? { kind: "default", text: `No usage rate is saved with this model, so this is the life with no ${words.second_word}. Type your own rate.` }
    : null;

  let body = null;
  if (tab === "rate") {
    body = (
      <div className="detail-panel tc-panel">
        <p className="tc-headline">{kWords(result)}</p>
        <TwoClockLife atRate={atRate} unit={unit} onRate={ask} busy={busy} clocks={words} source={noRate} />
      </div>
    );
  } else if (tab === "chars") {
    body = (
      <TablePanel main={<>
        <ScrollCard title={`What a ${words.second_one} costs`}>
          <p>{kWords(result)}</p>
          <p className="text-muted">{kTestWords(result, pText)}</p>
        </ScrollCard>
        <ScrollCard title="Life by duty" sub={`The fleet's own low, typical and high ${words.rate_unit}; B10 with its one-sided lower bound.`}>
          <div className="maint-scroll">
            <table className="table table-compact table-numbers">
              <thead><tr><th></th><th>{rateLabel(words)}</th><th>B10 life ({u})</th><th>Lower bound</th><th>Mean life ({u})</th></tr></thead>
              <tbody>
                {(result.rate_table || []).map((r) => (
                  <tr key={r.label}>
                    <td>{r.label}</td><td>{r.rate_words}</td><td>{formatNumber(r.b10)}</td>
                    <td>{formatBound(r.b10, { lower: r.b10_lower }, { side: "lower" }) || "—"}</td><td>{formatNumber(r.mean)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ScrollCard>
        <ScrollCard title="Parameters" sub={result.distribution}>
          <div className="maint-scroll">
            <table className="table table-compact table-numbers">
              <thead><tr><th>Parameter</th><th>Value</th><th>Interval</th></tr></thead>
              <tbody>
                {(result.params || []).map((p) => (
                  <tr key={p.name}>
                    <td><code>{p.name}</code> {p.words}</td><td>{formatNumber(p.value, { sig: 4 })}</td>
                    <td>{formatBound(p.value, { lower: p.ci?.[0], upper: p.ci?.[1] }) || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-muted">
            alpha is in combined {u} ({u} plus k × {words.second_word}); k is in {u} per {words.second_one}.
          </p>
        </ScrollCard>
      </>} />
    );
  } else if (tab === "data") {
    body = <DataTab result={result} split={split || result.split} datasetId={datasetId} />;
  }
  return <ModelTabs tabs={tabs} value={tab} onChange={setTab}>{body}</ModelTabs>;
}
