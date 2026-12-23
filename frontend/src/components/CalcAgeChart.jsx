import { useEffect, useRef, useState } from "react";
import Plot from "./Plot.jsx";
import { evaluateAt } from "../api.js";
import { ageCsvRows, ageCurve, ageGrid } from "../calcAgeCurve.js";
import { csvFileName } from "../csv.js";
import { formatNumber } from "../format.js";
import { COLORWAY, pointMarker, referenceShape } from "../plotTheme.js";
import { unitInText } from "./unitText.js";

// The Calculator's chart against the age now: the chance of failing (or lasting) over the same further time, from
// each age, with the age typed marked. The chance a unit fails in its warranty against its hours of burn-in, say.
//   path      the model's evaluate route; series: [{ id, values }], a line for each; nameOf(s) its name
//   fn        "sf" or "ff"; further, age: numbers in the model's unit; now: the answers at that age, a value a series
//   words     the further time in words ("4,000 hours"); fmt(v): a value as the answer shows it
export default function CalcAgeChart({ path, series, nameOf, fn, further, age, now, words, unit, fmt, name, fill }) {
  const [got, setGot] = useState({}); // { key, lines: [[…]] | null, error }
  const ages = ageGrid(age);
  const key = JSON.stringify([ages.at(-1), further, series.map((s) => s.values || {})]);
  const want = useRef(null);
  useEffect(() => {
    want.current = key;
    const id = setTimeout(async () => {
      try {
        const lines = await Promise.all(series.map(async (s) => {
          const [at, after] = await Promise.all([ages, ages.map((a) => a + further)].map((times) => evaluateAt(path, s.values || {}, { at: times })));
          return { at: at.curves.sf, after: after.curves.sf };
        }));
        if (want.current === key) setGot({ key, lines });
      } catch (e) {
        if (want.current === key) setGot({ key, error: e.message });
      }
    }, 300);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, path]);

  const u = unit ? ` ${unitInText(unit)}` : "";
  const title = `${fn === "ff" ? "Probability of failure" : "Reliability"} over a further ${words}`;
  if (got.error) return <p className="text-muted m-0">Couldn&apos;t draw it against the age: {got.error}</p>;
  const hover = (xs, ys) => ({ text: xs.map((x, i) => (ys[i] == null ? "" : `Age now ${formatNumber(x)}${u} · ${fmt(ys[i])}`)), hovertemplate: "%{text}<extra></extra>" });
  const traces = [];
  const drawn = (got.key === key ? got.lines : []).map((l, i) => ({ name: nameOf(series[i]), y: ageCurve(fn, l.at, l.after) }));
  drawn.forEach(({ name: label, y }, i) => {
    const color = COLORWAY[i % COLORWAY.length];
    traces.push({ x: ages, y, type: "scatter", mode: "lines", name: label, line: { color, width: 2 }, ...hover(ages, y) });
    if (now[i] != null) traces.push({ ...pointMarker(color), x: [age], y: [now[i]], hoverinfo: "skip" }); // the answer above it
  });
  return (
    <Plot data={traces} fill={fill} download={`${name || "Model"} — ${title} by age now`} csv={{
      filename: csvFileName(name || "Model", "by age now"),
      rows: () => ageCsvRows({ ages, title, unit: unit ? unitInText(unit) : "", series: drawn }),
    }} layout={{
      height: 440,
      hovermode: "x", // the nearest age, wherever along it the pointer is
      showlegend: series.length > 1,
      margin: { t: 8, r: 12 },
      xaxis: { title: { text: `Age now${unit ? ` (${unitInText(unit)})` : ""}` }, rangemode: "tozero" },
      yaxis: { title: { text: title }, rangemode: "tozero", tickformat: "~%" },
      shapes: [referenceShape({ x: age, line: { dash: "dot" } })],
    }} />
  );
}
