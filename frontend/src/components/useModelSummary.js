import { useEffect, useState } from "react";
import { modelAtRate, rbdBlockModel } from "../api.js";
import { modelMean, modelMedian } from "./rbdModelText.js";

// A block model's mean and median for the dialog's echo (#299), from the
// server (SurPyval's mean() and qf(0.5)), a moment after the typing stops.
// A model the server can't summarise (covariates, a fitted offset) keeps the
// plain mean the block itself shows, and no median. A life on two clocks (hours
// and starts) is one distribution only at a usage rate, so that's asked first.
export default function useModelSummary(model) {
  const [out, setOut] = useState(null);
  const plain = model && model.kind !== "regression" && !model.extras && model.distribution_id
    && (model.params || []).length > 0;
  const atRate = plain && model.kind === "two_clock" && /_two_clock$/.test(model.distribution_id);
  const key = !plain ? null : JSON.stringify(atRate
    ? { modelId: model.modelId, rate: model.usage_rate ?? null }
    : { distribution_id: model.distribution_id, params: model.params });
  useEffect(() => {
    if (!key) {
      const mean = modelMean(model);
      setOut(mean == null ? null : { mean, median: modelMedian(model) });
      return undefined;
    }
    let live = true;
    const { modelId, rate, ...typed } = JSON.parse(key);
    const life = async () => (modelId ? (await modelAtRate(modelId, { rate })).as_distribution : typed);
    const t = setTimeout(() => {
      life()
        .then(({ distribution_id, params }) => rbdBlockModel({ distribution_id, params }))
        .then((r) => live && setOut({ mean: r.mean, median: r.median }))
        .catch(() => {
          if (!live) return;
          const mean = modelMean(model);
          setOut(mean == null ? null : { mean, median: modelMedian(model) });
        });
    }, 200);
    return () => {
      live = false;
      clearTimeout(t);
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return model ? out : null;
}
