import { useEffect, useState } from "react";
import { getAfterClosing } from "../api.js";
import { formatDate } from "../dates.js";
import { workspaceToday } from "../workspaceDate.js";
import { LaterNote } from "./CountsFrom.jsx";

// Before a work order is closed: each of its tasks required by law whose next date, on the plan's dates,
// would be more than an interval after the day it's done, with the choice to count from that day instead
// (sent with the close as count_from_done). It informs; closing is never held back.
//   wo         the work order; its next_by_plan answers for today, another day is asked for
//   on         the day it was done, as typed
//   instead    the ids of the tasks to count from the day they're done; onInstead(ids)
export default function AfterClosing({ wo, on, instead, onInstead, disabled = false }) {
  const [got, setGot] = useState({ on: workspaceToday(), later: wo.next_by_plan || [] });
  useEffect(() => {
    if (!on || on === got.on) return undefined;
    let live = true;
    getAfterClosing(wo.id, on).then((d) => live && setGot({ on, later: d.later || [] }), () => live && setGot({ on, later: [] }));
    return () => { live = false; };
  }, [wo.id, on, got.on]);
  // A line that wasn't done isn't counted from this visit.
  const notDone = new Set((wo.lines || []).filter((l) => l.state === "not_done").map((l) => l.task_id));
  const later = got.on === on ? got.later.filter((x) => !notDone.has(x.task_id)) : [];
  return later.map((x) => (
    <LaterNote key={x.task_id} later={x} named={!!wo.package} chosen={instead.includes(x.task_id)} disabled={disabled}
               after={`Next due ${formatDate(x.if_done)}: from now on it counts from the day it was done.`}
               onChoose={(yes) => onInstead(yes ? [...instead, x.task_id] : instead.filter((id) => id !== x.task_id))} />
  ));
}
