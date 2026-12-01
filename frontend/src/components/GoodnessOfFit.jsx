import { useState } from "react";
import { formatNumber } from "../format.js";
import { gofTestLive, gofTestModel } from "../api.js";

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
  return n.toLocaleString("en-US", { minimumFractionDigits: 3, maximumFractionDigits: 3 });
}

// ``note`` qualifies the numbers, e.g. a Cox model's AIC is on its partial
// likelihood and compares only with other Cox models (SurPyval 0.23, #604).
// ``bestFit`` (the fit chose among distributions) drops the pointer to it.
// ``test`` (a plain fit): the Anderson-Darling goodness-of-fit test (the statistic, and its
// bootstrap p-value on asking), which says whether the distribution describes the data at all
// (the criteria above only rank fits). Shown as the numbers and their meaning, never a verdict.
const SHORT_MEANING = "A small p-value (under 0.05 or 0.10, say) is evidence the distribution doesn't describe the data; a large one is no proof that it does.";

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
        {gof.busy ? "Working out the p-value\u2026" : "Work out the p-value"}
      </button>
      {gof.busy && <p className="muted-line">Up to about 10 seconds.</p>}
      {gof.error && <p className="error mt-2">{gof.error}</p>}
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
  return (
    <div className={bare ? "gof-test-bare" : "gof-metrics-card gof-test-card"}>
      {!bare && <div className="gofh">Goodness-of-fit test <span className="gof-sub">{test.test}</span></div>}
      <div className="gofr">
        <span className="gk">Statistic</span>
        <span className="gv">{formatAd(test.statistic)}</span>
      </div>
      <div className="gofr">
        <span className="gk">p-value{test.n_boot ? <span className="gof-sub"> · {test.n_boot} refits</span> : null}</span>
        <span className="gv">{p != null ? (p < 0.001 ? "< 0.001" : formatNumber(p, { sig: 2 })) : "\u2014"}</span>
      </div>
      {p != null && !bare && (
        <p className="muted-line gof-test-words">
          Data drawn from this fitted model would sit at least this far from its curve about{" "}
          <b>{p < 0.01 ? "1 time in 100 or less" : `${Math.round(p * 100)} times in 100`}</b>.
        </p>
      )}
      <p className="muted-line gof-test-words">{test.note || (bare ? SHORT_MEANING : test.meaning)}</p>
      {test.note && p != null && <p className="muted-line gof-test-words">{bare ? SHORT_MEANING : test.meaning}</p>}
      <PValueButton gof={g} />
    </div>
  );
}

export default function GoodnessOfFit({ gof, n, note, bestFit = false, test = null, modelId = null, testPath = null }) {
  if (!gof || gof.length === 0) {
    return <p className="muted-line">No goodness-of-fit metrics available.</p>;
  }
  return (
    <>
      <div className="gof-metrics-card">
        <div className="gofh">
          Goodness of fit <span className="gof-sub">Lower is better</span>
        </div>
        {gof.map((g) => (
          <div className="gofr" key={g.id}>
            <span className="gk">
              {g.label}
              {g.id === "log_likelihood" && <span className="gof-sub"> · higher is better</span>}
            </span>
            <span className="gv">{fmt(g.value)}</span>
          </div>
        ))}
        {n != null && (
          <div className="gofr">
            <span className="gk">Observations</span>
            <span className="gv">{n.toLocaleString()}</span>
          </div>
        )}
      </div>
      {note && <p className="muted-line" style={{ margin: "8px 0 0" }}>{note}</p>}
      <FitTest test={test} modelId={modelId} path={testPath} />
      {!bestFit && (
        <p className="muted-line" style={{ margin: "8px 0 0" }}>
          These compare fits to the same data. To let the distributions compete, fit with{" "}
          <b>Best fit</b>.
        </p>
      )}
    </>
  );
}
