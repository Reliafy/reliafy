import { formatNumber } from "../format.js";

// Fit quality tab: the information criteria in the shared card format. Lower
// AIC/AICc/BIC means a better fit (a higher log-likelihood does too); the
// numbers only mean something next to another fit to the same data, which is
// what Best fit does.
const fmt = (v) => formatNumber(v, { sig: 5 });

// ``note`` qualifies the numbers, e.g. a Cox model's AIC is on its partial
// likelihood and compares only with other Cox models (SurPyval 0.23, #604).
// ``bestFit`` (the fit chose among distributions) drops the pointer to it.
// ``test`` (a plain fit): the Anderson-Darling goodness-of-fit test with its bootstrap
// p-value, which says whether the distribution describes the data at all (the
// criteria above only rank fits). Shown as the numbers and their meaning, never a verdict.
const SHORT_MEANING = "A small p-value (under 0.05 or 0.10, say) is evidence the distribution doesn't describe the data; a large one is no proof that it does.";

// ``bare``: inside a card that already names the test (the Diagnostics tab's check).
export function FitTest({ test, bare = false }) {
  if (!test) return null;
  const p = test.p_value;
  return (
    <div className={bare ? "gof-test-bare" : "gof-metrics-card gof-test-card"}>
      {!bare && <div className="gofh">Goodness-of-fit test <span className="gof-sub">{test.test}</span></div>}
      <div className="gofr">
        <span className="gk">Statistic</span>
        <span className="gv">{test.statistic != null ? fmt(test.statistic) : "—"}</span>
      </div>
      <div className="gofr">
        <span className="gk">p-value{test.n_boot ? <span className="gof-sub"> · {test.n_boot} refits</span> : null}</span>
        <span className="gv">{p != null ? (p < 0.001 ? "< 0.001" : formatNumber(p, { sig: 2 })) : "—"}</span>
      </div>
      {p != null && !bare && (
        <p className="muted-line gof-test-words">
          Data drawn from this fitted model would sit at least this far from its curve about{" "}
          <b>{p < 0.01 ? "1 time in 100 or less" : `${Math.round(p * 100)} times in 100`}</b>.
        </p>
      )}
      <p className="muted-line gof-test-words">{test.note || (bare ? SHORT_MEANING : test.meaning)}</p>
    </div>
  );
}

export default function GoodnessOfFit({ gof, n, note, bestFit = false, test = null }) {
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
      <FitTest test={test} />
      {!bestFit && (
        <p className="muted-line" style={{ margin: "8px 0 0" }}>
          These compare fits to the same data. To let the distributions compete, fit with{" "}
          <b>Best fit</b>.
        </p>
      )}
    </>
  );
}
