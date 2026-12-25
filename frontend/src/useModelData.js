import { useEffect, useState } from "react";
import { getDataset, getModel } from "./api.js";

// The dataset a saved model was fitted to, by its id or the model's; null until it's read, and when
// there's none or it can't be read (what's said about it is a note: the page stands without it).
export function useModelData({ datasetId = null, modelId = null }) {
  const [data, setData] = useState(null);
  useEffect(() => {
    setData(null);
    if (!datasetId && !modelId) return undefined;
    let live = true;
    (async () => {
      const id = datasetId || (await getModel(modelId)).dataset_id;
      const d = id ? await getDataset(id) : null;
      if (live) setData(d);
    })().catch(() => {});
    return () => { live = false; };
  }, [datasetId, modelId]);
  return data;
}
