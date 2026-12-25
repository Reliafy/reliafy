import { useState } from "react";
import { formatDecimals, formatNumber } from "../format.js";
import { gofTestLive, gofTestModel } from "../api.js";
import { fitStatsCounts } from "../lifeResults.js";
import Panel from "./Panel.jsx";
import "./GoodnessOfFit.css";
import Callout from "./ui/Callout.jsx";

// Fit quality tab: the information criteria in the shared card format. Lower
// AIC/AICc/BIC means a better fit (a higher log-likelihood does too); the
// numbers only mean something next to another fit to the same data, which is
// what Best fit does.
const fmt = (v) => formatNumber(v, { sig: 5 });

// An Anderson-Darling statistic, always to three decimals, so a column of them
// lines up and reads alike (0.640 next to 0.638, never 0.64).
export function formatAd(v) {
  const n = Number(v);
  if (v == null || v === "" || !Number.isFinite(n)) return "\u2014";
  return formatDecimals(n, { min: 3, max: 3 });
}

// ``note`` qualifies the numbers, e.g. a Cox model's AIC is on its partial
// likelihood and compares only with other Cox models (SurPyval 0.23, #604).
// ``bestFit`` (the fit chose among distributions) drops the pointer to it.
// ``test`` (a plain fit): the Anderson-Darling goodness-of-fit test (the statistic, and its
// bootstrap p-value on asking), which says whether the distribution describes the data at all
// (the criteria above only rank fits). Shown as labelled numbers and the null hypothesis; what a
// p-value means is in the guide, never on the result.
const SHORT_MEANING = "Null hypothesis: the data come from the fitted distribution.";

// The p-value refits the model up to 200 times, so a fit carries only the statistic (``p_available``
// says the p-value can be asked for). This works it out on asking: a saved model by ``modelId``, an
// unsaved fit by its ``functions.gof_test_path``. The server caps it by time and says how many refits.
export function useGofPValue(test, modelId = null, path = null) {
  const [state, setState] = useState(null);
  const shown = state?.data || test || null;
  const canRun = !!(shown && shown.p_value == null && shown.p_available && (modelId || path));
  const run = () => {
    setState({ busy: true });
    (modelId ? gofTestModel(modelId) : gofTestLive(path))
      .then((data) => setState({ data }))
      .catch((err) => setState({ error: err.message }));
  };
  return { test: shown, canRun, run, busy: !!state?.busy, error: state?.error || null };
}

export function PValueButton({ gof }) {
  if (!gof.canRun) return null;
  return (
    <div className="mt-2">
      <button type="button" className="secondary sm" onClick={gof.run} disabled={gof.busy}>
        {gof.busy ? "Calculating the p-value\u2026" : "Calculate the p-value"}
      </button>
      {gof.busy && <p className="text-muted">Up to about 10 seconds.</p>}
      {gof.error && <Callout tone="danger" className="mt-2">{gof.error}</Callout>}
    </div>
  );
}

// ``bare``: inside a card that already names the test (the Diagnostics tab's check).
// ``gof`` (from useGofPValue): a parent that also shows the p-value elsewhere shares its state.
export function FitTest({ test, bare = false, modelId = null, path = null, gof = null }) {
  const own = useGofPValue(test, modelId, path);
  const g = gof || own;
  test = g.test;
  if (!test) return null;
  const p = test.p_value;
  const facts = [
    { key: "stat", label: "Statistic", value: formatAd(test.statistic) },
    { key: "p", label: <>p-value{test.n_boot ? <span className="text-muted xs"> · {test.n_boot} refits</span> : null}</>,
      value: p != null ? (p < 0.001 ? "< 0.001" : formatNumber(p, { sig: 2 })) : "\u2014" },
  ];
  // The server's note points at the button; a shared page or a report has none to press.
  const note = p == null && test.p_available && !g.canRun ? "The p-value wasn't calculated with this fit." : test.note;
  const words = (
    <>
      {p != null && !bare && (
        <p className="text-muted gof-test-words">
          Data drawn from this fitted model would sit at least this far from its curve about{" "}
          <b>{p < 0.01 ? "1 time in 100 or less" : `${Math.round(p * 100)} times in 100`}</b>.
        </p>
      )}
      <p className="text-muted gof-test-words">{note || (bare ? SHORT_MEANING : test.meaning)}</p>
      {note && p != null && <p className="text-muted gof-test-words">{bare ? SHORT_MEANING : test.meaning}</p>}
      <PValueButton gof={g} />
    </>
  );
  // Inside a card that already names the test: its figures as the Panel's rows, then their meaning.
  if (bare) {
    return (
      <div className="gof-test-bare">
        <Panel.Facts facts={facts} label="Test figures" />
        {words}
      </div>
    );
  }
  return (
    <Panel mode="inline" compact className="gof-test-card" title="Goodness-of-fit test" sub={test.test} facts={facts}>
      {words}
    </Panel>
  );
}

export default function GoodnessOfFit({ gof, n, note, bestFit = false, test = null, modelId = null, testPath = null }) {
  if (!gof || gof.length === 0) {
    return <p className="text-muted">No goodness-of-fit metrics available.</p>;
  }
  const counts = fitStatsCounts(gof, n);
  return (
    <>
      <Panel mode="inline" compact className="gof-panel" title="Goodness of fit" sub="Lower is better"
             facts={[
               ...gof.map((g) => ({
                 key: g.id, value: fmt(g.value),
                 label: <>{g.label}{g.id === "log_likelihood" && <span className="text-muted xs"> · higher is better</span>}</>,
               })),
               ...counts.facts,
             ]} />
      {(note || counts.note) && (
        <p className="text-muted" style={{ margin: "8px 0 0" }}>{[note, counts.note].filter(Boolean).join(" ")}</p>
      )}
      <FitTest test={test} modelId={modelId} path={testPath} />
      {!bestFit && (
        <p className="text-muted" style={{ margin: "8px 0 0" }}>
          These compare fits to the same data. To let the distributions compete, fit with{" "}
          <b>Best fit</b>.
        </p>
      )}
    </>
  );
}
