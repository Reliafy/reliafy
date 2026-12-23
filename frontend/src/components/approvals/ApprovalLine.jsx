import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { approvals } from "../../api.js";
import { approvalPath, requestLine } from "../../approvals.js";
import { useRoles } from "../../RolesProvider.jsx";
import Callout from "../ui/Callout.jsx";

// What a plan, task or job waits for: "Changing a plan: Waiting for Operations
// supervisors, sent 3 Jan 2027 by Alex", linked to the request. Nothing for a
// thing with nothing waiting, and nothing read for a team with no approvals.
//   about  the record's id      at  anything that changes when it should be read again
export default function ApprovalLine({ about, at = null }) {
  const { has } = useRoles();
  const [waiting, setWaiting] = useState([]);
  useEffect(() => {
    if (!has.approvals || !about) return undefined;
    let alive = true;
    // Said beside the record, so a failed read leaves the record's own page alone.
    approvals.about(about).then((rows) => alive && setWaiting(rows.filter((r) => r.status === "waiting"))).catch(() => {});
    return () => { alive = false; };
  }, [has.approvals, about, at]);
  if (!has.approvals || !waiting.length) return null;
  return (
    <Callout tone="info" className="appr-line">
      {waiting.map((r) => (
        <p key={r.id} className="m-0">{r.kind_label}: <Link className="link" to={approvalPath(r.id)}>{requestLine(r)}</Link></p>
      ))}
    </Callout>
  );
}
