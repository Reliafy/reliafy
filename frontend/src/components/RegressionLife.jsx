import { useEffect, useState } from "react";
import { lifeAt } from "../api.js";
import { formatNumber } from "../format.js";
import { boundWords } from "../lifeResults.js";
import { unitInText } from "./unitText.js";
import "./RegressionChecks.css";
import Panel from "./Panel.jsx";
import { InlineError } from "./ui/Callout.jsx";
import Loading from "./ui/Loading.jsx";
import { boundText } from "./panel.js";
import "./CalcRail.css";

// The life card of a regression model (#54): B1, B5, B10, B50 and the MTTF at
// the calculator's first covariate combination, each B-life with its one-sided
// lower bound at the calculator's confidence — SurPyval's qf / quantile_cb /
// mean at that row, fetched from the model's life path. Cox PH has none (its
// curve is a step function), and ``note`` says so instead.
const cache = new Map();
const LIFE_NAMES = { B50: "B50 (median)" };

export default function RegressionLife({ path, note, values, level = 90, unit, dot = null }) {
  const key = path ? `${path}|${level}|${JSON.stringify(values || {})}` : null;
  const [got, setGot] = useState(() => (key && cache.has(key) ? { key, data: cache.get(key) } : null));
  useEffect(() => {
    if (!key || !(level > 0 && level < 100)) return undefined;
    if (cache.has(key)) {
      setGot({ key, data: cache.get(key) });
      return undefined;
    }
    let live = true;
    const id = setTimeout(() => {
      lifeAt(path, { confidence: level / 100, covariates: values || {} })
        .then((data) => {
          cache.set(key, data);
          if (live) setGot({ key, data });
        })
        .catch((err) => live && setGot({ key, data: null, error: err.message }));
    }, 300);
    return () => {
      live = false;
      clearTimeout(id);
    };
  }, [key, level, path, values]);

  const u = unit ? unitInText(unit) : "";
  const withU = (v) => `${formatNumber(v)}${u ? ` ${u}` : ""}`;
  // The card: a compact inline Panel in the calculator's rail, its B-lives as ruled rows (value
  // over its one-sided lower bound, in the Panel's bound form).
  const title = (
    <>
      {dot && <span className="combo-dot rl-dot" style={{ background: dot }} aria-hidden="true" />}
      Life
    </>
  );
  if (!path) {
    return (
      <Panel mode="inline" compact className="calc-rail-panel rl-card" title={title} ariaLabel="Life">
        <p className="param-ci-note text-muted xs">{note}</p>
      </Panel>
    );
  }
  // While another row or level loads, the last values stand.
  const life = got?.data || null;
  const pending = got?.key !== key;
  const rows = life
    ? [
        ...life.b_lives.map((b) => ({
          key: b.label, label: LIFE_NAMES[b.label] || b.label, value: b.value, lower: b.lower,
          what: `${b.label}: ${Math.round(b.p * 100)}% have failed by then`,
        })),
        { key: "MTTF", label: "MTTF (mean)", value: life.mttf?.value, lower: null,
          what: life.mttf_note || "MTTF: the mean time to failure" },
      ]
    : [];
  const failed = got?.error && got.key === key;
  return (
    <Panel mode="inline" compact className="calc-rail-panel rl-card" title={title} ariaLabel="Life" busy={pending}
           facts={failed || !life ? null : rows.map((r) => ({
             key: r.key, label: r.label, value: withU(r.value),
             bound: r.lower != null ? boundText({ lo: formatNumber(r.lower), unit: u, level, side: "lower" }) : pending ? "…" : null,
             title: r.lower != null
               ? `${r.what}. ${boundWords(level, "lower", r.lower, null, withU)}.`
               : `${r.what}.`,
           }))}>
      {failed ? (
        <InlineError className="param-ci-note">Couldn't compute the B-lives: {got.error}</InlineError>
      ) : !life ? (
        <Loading inline as="p" className="param-ci-note" label="Working out the B-lives…" />
      ) : life.bounds_note ? <p className="param-ci-note text-muted xs">{life.bounds_note}</p> : null}
    </Panel>
  );
}
