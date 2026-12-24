import { useEffect, useState } from "react";
import CounterOffer from "./CounterOffer.jsx";
import { getCounterNeed } from "../api.js";
import { byUse, counterOfferWords } from "../addCounter.js";

// While an interval is being set (typed in a form, or a calculator's answer): one in a unit of use on a
// position with nothing to count it would get no due date, so it's said there and then with Add an hours
// counter… (CounterOffer), not only once the task is saved. Nothing for a calendar unit, a unit something
// here, above or below counts, or a product's design.
//   positionId   where the task goes          unit   the interval's unit now
//   taskId       the saved task it's being set on: its second limit by the calendar still dates it
//   byDate       the same, from a form whose second limit may not be saved yet
//   rows         the tree's rows, for the counter form's line on what it ages
export default function CounterCheck({ positionId, unit, taskId = null, byDate = false, rows = null, className = "" }) {
  const [need, setNeed] = useState(null);
  const [added, setAdded] = useState("");
  const ask = !!positionId && byUse(unit);
  useEffect(() => {
    setNeed(null);
    setAdded("");
    if (!ask) return undefined;
    let live = true;
    getCounterNeed(positionId, unit, taskId).then((d) => live && setNeed(d), () => {}); // the saved task says it too
    return () => { live = false; };
  }, [ask, positionId, unit, taskId]);
  if (!ask) return null;
  if (added) return <p className="field-help" role="status">{added}</p>;
  if (!need?.needs_counter) return null;
  return (
    <div className={className || undefined} data-testid="counter-check">
      <CounterOffer unit={need.needs_counter} position={need.position} rows={rows} inForm onAdded={setAdded}
                    lead={counterOfferWords(need.needs_counter, need.position.name, { byDate: byDate || need.by_date, would: true }).why} />
    </div>
  );
}
