// A saved regression with one category, over its data: each group's curve from the model beside the group's
// own estimate with no distribution assumed (groupCurves.js has the traces). On the Effects tab it's what the
// ratios mean; on Diagnostics, how well the curves fit. It needs no exact failure ages, so inspection windows
// have it where they have no residual plots.
import { useEffect, useState } from "react";
import Plot from "../Plot.jsx";
import { CheckCard, PlotCard } from "./ModelLayouts.jsx";
import { getGroupCurves } from "../../api.js";
import { formatNumber } from "../../format.js";
import { groupTraces, largestGap, oneCategory } from "../../groupCurves.js";
import { COLORWAY, legendBg } from "../../plotTheme.js";
import { valueAxisTitle } from "../../lifeData.js";
import { unitInText } from "../unitText.js";

const HOW = "Smooth line: the model. Steps: that group's own data, no distribution assumed.";
const howOf = (got) => (got?.windows ? `${HOW} They drop at the inspection that found a failure, later than the failure itself, so they tend to sit above the line.` : HOW);

// The server's answer, null while it's asked for; { reason } when there's none to draw.
function useGroupCurves(wanted, modelId) {
  const [got, setGot] = useState(null);
  useEffect(() => {
    if (!wanted) return undefined;
    let live = true;
    setGot(null);
    getGroupCurves(modelId).then((d) => live && setGot(d)).catch((err) => live && setGot({ reason: err.message }));
    return () => { live = false; };
  }, [wanted, modelId]);
  return got;
}

function GroupPlot({ got, result, name }) {
  if (!got?.available) {
    return <p className="text-muted">{got ? got.reason || "Not available for this model." : "Drawing each group's curve…"}</p>;
  }
  return (
    <Plot fill data={groupTraces(got.groups, COLORWAY, unitInText(result.unit || ""))}
          download={`${name || "Model"} — each group's curve over its data`}
          layout={{ margin: { t: 6, r: 10, b: 40, l: 50 }, xaxis: { title: { text: valueAxisTitle(result.unit) }, rangemode: "tozero" },
                    yaxis: { title: { text: "Reliability, R(t)" }, range: [0, 1.02] }, showlegend: true,
                    legend: { x: 0.95, xanchor: "right", y: 1, yanchor: "top", bgcolor: legendBg() } }} />
  );
}

export const hasGroupCurves = (result, modelId) => !!modelId && oneCategory(result);

export function GroupCurvesCard({ result, name, modelId }) {
  const got = useGroupCurves(true, modelId);
  if (got && !got.available) return null; // the ratios beside it stand without it
  return (
    <PlotCard title={`Reliability by ${result.functions.covariates[0].name}`} controls={<span className="text-muted sm">{howOf(got)}</span>}>
      <GroupPlot got={got} result={result} name={name} />
    </PlotCard>
  );
}

export default function GroupCurvesCheck({ result, name, modelId }) {
  const wanted = hasGroupCurves(result, modelId);
  const got = useGroupCurves(wanted, modelId);
  if (!wanted) return null;
  const worst = got?.available ? largestGap(got.groups) : null;
  const u = result.unit ? ` ${unitInText(result.unit)}` : "";
  return (
    <CheckCard chart question="Does each group's curve follow its data?"
               term={got?.windows ? "the model over Turnbull estimates" : "the model over Kaplan-Meier estimates"}
               finding={worst && `Largest gap: ${formatNumber(worst.gap * 100, { sig: 2 })} percentage points, ${worst.group} at ${formatNumber(worst.at)}${u}.`}
               footer={got?.available && <p className="text-muted">{howOf(got)}</p>}>
      <GroupPlot got={got} result={result} name={name} />
    </CheckCard>
  );
}
