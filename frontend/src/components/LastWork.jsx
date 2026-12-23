import { Link } from "react-router-dom";
import { workOrderPath } from "../maintenanceOrders.js";
import { lastWorkCost, lastWorkDone } from "../taskStart.js";

// The last work order that did a task, and what it came to: "Work order #1 did it on 6 Feb 2026 and
// found a problem. The visit took 2 h and cost $200 for its 2 tasks." Nothing when no work order has.
//   work   the server's `last_work`
export default function LastWork({ work, className = "text-muted sm m-0 wrap-anywhere" }) {
  if (!work) return null;
  const cost = lastWorkCost(work);
  return (
    <p className={className}>
      <Link to={workOrderPath(work.work_order.id)}>Work order #{work.work_order.number}</Link> {lastWorkDone(work)}{cost ? ` ${cost}` : ""}
    </p>
  );
}
