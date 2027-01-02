import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getPositionCondition } from "../api.js";
import { positionRisk } from "../joint.js";
import { UnitCharts, UnitSummary } from "./model/RiskTable.jsx";
import { tabPlace } from "../explorerTabs.js";
import "./PositionRisk.css";
import LoadFailed from "./LoadFailed.jsx";
import EmptyState from "./ui/EmptyState.jsx";

// One position's risk now, the one implementation for both places it shows in
// the Explorer: a position's Condition monitoring tab, and the member chosen
// in a class's fleet (ClassFleet). In words first (its age and readings, its
// chance of failing in the next 30, 90 and 365 days, its median life left),
// then its two charts: survival from now, and its readings with the fitted
// path. The words and the charts are the model page's own
// (model/RiskTable.jsx); the numbers come from the condition and life model
// linked to the position, and the item fitted there.
//
// A position that can't be scored says why, never a blank panel: no model
// linked (how to link one, and `onModelling` opens the Modelling tab), or a
// model with something missing (the reason the read gives). `detail`: the
// position's own tab, which also says what the numbers were worked out from
// (a class's fleet says that under its table).
export default function PositionRisk({ positionId, version, onModelling = null, detail = false, label = "This position's risk now" }) {
  const [read, setRead] = useState(null);
  const [error, setError] = useState(null);
  const [tries, setTries] = useState(0);

  useEffect(() => {
    let live = true;
    setError(null);
    getPositionCondition(positionId)
      .then((d) => live && setRead(d))
      .catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [positionId, version, tries]);

  if (error) {
    return <LoadFailed what="This position's risk didn't load." error={error} onRetry={() => setTries((n) => n + 1)} />;
  }
  const mine = read && read.position?.id === positionId ? read : null;
  if (!mine) return <p className="text-muted">Working out this position's risk…</p>;

  const say = positionRisk(mine);
  const model = mine.model ? <Link to={mine.model.path}>{mine.model.name}</Link> : null;
  if (say.state === "scored") {
    const { member } = mine;
    const results = { ...mine.model, horizons: member.unit.horizons };
    const item = `${member.item.name || "(no name)"}${member.item.serial ? ` (${member.item.serial})` : ""}`;
    return (
      <section className="pr" aria-label={label}>
        <UnitSummary view={member.unit} results={results} what="Position" />
        <UnitCharts view={member.unit} results={results} name={mine.position.name} />
        {detail && (
          <p className="text-muted pr-note">
            Worked out from the item fitted here, {item}: its age since {member.in_service} and its readings
            {member.point?.name ? <> of {member.point.name}</> : ""}, with the condition and life model {model}.
            {" "}The bands on the charts are 90%; “at least” on the median life left is a 90% lower bound
            (one-sided), from the model's uncertainty. “&gt; 99.9%” means very likely, not certain.
          </p>
        )}
      </section>
    );
  }
  return (
    <EmptyState className="pr-blank" as="section" label={label}
                title={say.state === "no-model"
                  ? "No risk to show yet: no condition and life model is linked to this position."
                  : <>No risk to show yet: the condition and life model linked here ({model}) can&apos;t score this position.</>}
                body={say.why}
                action={onModelling && say.state === "no-model" && (
                  <button type="button" className="link" onClick={onModelling} title="Show the life models on this position, and link one">
                    Open {tabPlace("models")}
                  </button>
                )}>
      {say.state === "no-model" && (
        <p>
          A condition and life model gives the chance of failing from an item&apos;s age and its condition readings.
          To link one, open this position&apos;s {tabPlace("models")} and choose Life model, then “Assign a saved model…”.
        </p>
      )}
      {say.facts && <p className="text-muted pr-facts">{say.facts}</p>}
    </EmptyState>
  );
}
