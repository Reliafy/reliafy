import { useEffect, useRef, useState } from "react";
import Plot from "./Plot.jsx";
import { ACCENT, MUTED, bandPair, referenceShape } from "../plotTheme.js";
import { missionCurve, otherDrivers, PHASE_LABEL_CHAR_PX, phaseKey, phaseLabels } from "../rbdMission.js";
import usePhone from "../usePhone.js";
import ProPrompt from "./ui/ProPrompt.jsx";

// The whole mission as one curve (A18): the chance the mission is still going at each point of its
// clock, through every phase, the phase boundaries dashed and named. A simulated mission (blocks on
// standby only a simulation can work out) carries its band: the simulation's own precision, two-sided.
// One component for the Explorer's Missions tab (MissionPane) and the RBD's Calculator
// (RbdPhasesResult).
//
//   result   a mission result ({curve: {t, reliability, lower?, upper?}, phases: [{name, end}], interval?})
//   unit     the diagram's time unit, for the axis      name   the chart's download name
// The plot area is the figure less the y-axis ticks and title and the margins (about 72 px).
const AXIS_PX = 72;
// A saved picture is this wide, however wide the window: names placed to fit it fit both.
const PICTURE_PX = 1000;
// A line of phase names above the plot, and the corner the download buttons cover when they show.
const LINE_PX = 15;
const CORNER = { width: 110, height: 32 };

export default function MissionCurve({ result, unit = "", name = "Mission" }) {
  const figRef = useRef(null);
  const [width, setWidth] = useState(600);
  const phone = usePhone();
  const shape = missionCurve(result);
  const drawn = !!shape;
  useEffect(() => {
    const el = figRef.current;
    if (!el) return undefined;
    const read = () => { if (el.clientWidth) setWidth(el.clientWidth); };
    read();
    if (typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver(read);
    ro.observe(el);
    return () => ro.disconnect();
  }, [drawn]);
  if (!shape) return null;
  const { t, r, lower, upper, boundaries } = shape;
  // Phase names, the first one's too, in up to three lines above the plot, or their numbers with a key
  // under it, where the curve and the other phases' lines can't cross them.
  const first = boundaries.length ? (result.phases || []).find((p) => !p.waiting)?.name : null;
  const phases = [...(first ? [{ t: 0, next: first }] : []), ...boundaries];
  const span = t[t.length - 1];
  const plotPx = Math.max(120, Math.min(width, PICTURE_PX) - AXIS_PX);
  const { labels, numbered } = phaseLabels(phases, span, plotPx);
  const key = numbered ? phaseKey(phases) : "";
  const lines = labels.length ? (1 + Math.max(...labels.map((b) => b.row))) * LINE_PX + 4 : 0;
  const above = lower ? 28 : 8;
  // Clear of the download buttons, which come up over the top right corner (on a phone they have a row).
  const near = labels.filter((b) => {
    const x = (b.t / span) * plotPx;
    return (b.side === "left" ? x : x + b.text.length * PHASE_LABEL_CHAR_PX) > plotPx - CORNER.width;
  }).map((b) => above + lines - (b.row + 1) * LINE_PX);
  const names = lines + (phone || !near.length ? 0 : Math.max(0, CORNER.height - Math.min(...near)));
  const level = result?.interval?.confidence ? `${Math.round(result.interval.confidence * 100)}% range` : "range";
  const traces = [
    ...(lower ? bandPair(t, lower, upper, { name: `Simulation's ${level}` }) : []),
    {
      type: "scatter",
      mode: "lines",
      x: t,
      y: r,
      name: "Still going",
      line: { color: ACCENT, width: 2 },
      hovertemplate: `%{x:,.4~g}${unit ? ` ${unit}` : ""}: %{y:.4~%} still going<extra></extra>`,
    },
  ];
  return (
    <figure ref={figRef} className="mission-curve" aria-label="Reliability through the mission">
      <Plot
        data={traces}
        layout={{
          height: 260 + names,
          showlegend: !!lower,
          margin: { l: 8, r: 16, t: above + names, b: 40 },
          // The legend sits over the names (about 212 px of plot between the margins).
          legend: { y: 1.02 + names / 212 },
          xaxis: { title: { text: unit ? `Mission time (${unit})` : "Mission time" }, rangemode: "tozero" },
          yaxis: { title: { text: "Still going" }, tickformat: ".1~%", range: [Math.max(0, Math.min(...r, ...(lower || [])) - 0.02), 1.005] },
          // Each phase's line, and on up to its name when that's on a higher line.
          shapes: [
            ...boundaries.map((b) => referenceShape({ x: b.t })),
            ...labels.filter((b) => b.row > 0).map((b) => referenceShape({ x: b.t, ysizemode: "pixel", yanchor: 1, y1: LINE_PX * b.row + 4, line: { dash: "solid" } })),
          ],
          annotations: labels.map((b) => ({
            x: b.t, y: 1, yshift: 2 + LINE_PX * b.row, xref: "x", yref: "paper", yanchor: "bottom",
            xanchor: b.side === "left" ? "right" : "left", xshift: b.side === "left" ? -3 : 3, showarrow: false,
            text: b.text, font: { size: 11, color: MUTED },
          })),
        }}
        download={`${name} — reliability through the mission`}
        caption={key ? [key] : undefined}
      />
      <figcaption className="text-muted xs">
        The chance the mission is still going at each point; dashed lines mark where each phase begins{key ? `: ${key}` : ""}.
        {lower ? " The shaded band is the simulation's own precision, not the uncertainty in the blocks' models." : ""}
      </figcaption>
    </figure>
  );
}

// The blocks after the weakest that drive a phase's failures, in words: "Valve (31%), Pump A (12%)";
// "" when there are none. ``row``: a mission result's phase ({drivers: [{label, share}]}).
export function driversText(row) {
  return otherDrivers(row).map((d) => `${d.label} (${Math.round(d.share * 100)}%)`).join(", ");
}

// A mission only a simulation can work out, for someone without Pro (402, code pro_required): the
// server's reason, then what Pro adds and where to get it.
export function MissionProNote({ message }) {
  return (
    <ProPrompt title={message}>
      Pro runs the seeded simulation (20,000 missions), with its range, the curve through the mission and what
      drives each phase&apos;s failures.
    </ProPrompt>
  );
}
