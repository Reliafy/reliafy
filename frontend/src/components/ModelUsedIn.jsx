import { Fragment, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getModelUsedIn } from "../api.js";
import { usedInGroups } from "../modelUsedIn.js";

// On a model's page: where it's used ("Used in RBDs: Hydraulic unit (2 blocks) · Saved analyses: …"),
// each a link, found by the model's id so a renamed model keeps them (modelUsedIn.js). Nothing when
// nothing uses it, or the list can't be read.
export default function ModelUsedIn({ modelId }) {
  const [uses, setUses] = useState(null);
  useEffect(() => {
    if (!modelId) return undefined;
    let live = true;
    getModelUsedIn(modelId).then((d) => live && setUses(d), () => live && setUses(null));
    return () => { live = false; };
  }, [modelId]);
  const groups = usedInGroups(uses);
  if (!groups.length) return null;
  return (
    <p className="mf-notice text-muted sm wrap-anywhere" role="note" data-testid="model-used-in">
      Used in{" "}
      {groups.map((g, gi) => (
        <Fragment key={g.label}>
          {gi > 0 && " · "}
          {g.label}:{" "}
          {g.items.map((it, i) => (
            <Fragment key={it.key}>
              {i > 0 && ", "}
              <Link to={it.to}>{it.text}</Link>
            </Fragment>
          ))}
        </Fragment>
      ))}
    </p>
  );
}
