import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { approvals } from "../../api.js";
import { approvalPath, requestLine, whatText } from "../../approvals.js";
import { useRoles } from "../../RolesProvider.jsx";
import Callout from "../ui/Callout.jsx";
import Button from "../ui/Button.jsx";
import "./Approvals.css";

// What a plan, task or job waits for: "Changing a plan: Waiting for Operations
// supervisors, sent 3 Jan 2027 by Alex", linked to the request; then how the
// latest one ended ("Approved by Eli Fox, 4 Jan 2027", "Approval withdrawn: request
// #12 was declined by Sam Lee, 4 Jan 2027"), with the ones before it
// a press away. Nothing for a thing nobody was ever asked about, and nothing read
// for a team with no approvals.
//   about  the record's id      at  anything that changes when it should be read again
export default function ApprovalLine({ about, at = null }) {
  const { has } = useRoles();
  const [rows, setRows] = useState([]);
  const [all, setAll] = useState(false);
  useEffect(() => {
    if (!has.approvals || !about) return undefined;
    let alive = true;
    // Said beside the record, so a failed read leaves the record's own page alone.
    approvals.about(about).then((found) => alive && setRows(found)).catch(() => {});
    return () => { alive = false; };
  }, [has.approvals, about, at]);
  if (!has.approvals || !rows.length) return null;
  const waiting = rows.filter((r) => r.status === "waiting");
  const ended = rows.filter((r) => r.status !== "waiting");
  return (
    <div className="appr-line stack gap-2">
      {waiting.length > 0 && (
        <Callout tone="info">
          {waiting.map((r) => (
            <div key={r.id}>
              <p className="m-0">{r.kind_label}: <Link className="link" to={approvalPath(r.id)}>{requestLine(r)}</Link></p>
              {r.what && <p className="m-0 appr-said">{whatText(r)}</p>}
            </div>
          ))}
        </Callout>
      )}
      {ended.slice(0, all ? undefined : 1).map((r) => (
        <p key={r.id} className="m-0 sm text-muted">
          <Link className="link quiet" to={approvalPath(r.id)}>{requestLine(r)}</Link>{r.what ? `${r.withdrawn?.itself ? "." : ":"} ${whatText(r)}` : ""}
        </p>
      ))}
      {ended.length > 1 && !all && (
        <div><Button variant="ghost" size="sm" onClick={() => setAll(true)}>Earlier approvals ({ended.length - 1})</Button></div>
      )}
    </div>
  );
}
