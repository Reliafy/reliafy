import { useEffect, useState } from "react";
import { getRbdCalc, setRbdCalc } from "../../../api.js";
import { formatDate } from "../../../dates.js";
import { formatNumber } from "../../../format.js";
import { unitInText } from "../../../components/unitText.js";
import Button from "../../../components/ui/Button.jsx";
import { reportTimeText } from "./calcInputs.js";

// Under a saved non-repairable diagram's result: the time its shared pages and report sections show
// it at, and who kept it. A Calculate never moves that time on its own (MGR-J11): "Use … for shared
// pages and reports" does, for the time this result was calculated at (typed, from new).
export default function ReportTime({ rbdId, unit, result }) {
  const [kept, setKept] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => {
    let live = true;
    setKept(null);
    setError(null);
    if (rbdId) getRbdCalc(rbdId).then((k) => { if (live) setKept(k); }).catch(() => { if (live) setKept(null); });
    return () => { live = false; };
  }, [rbdId, result]);
  if (!rbdId || !kept || result?.any_time) return null; // one-shot blocks alone: no time to keep
  const imp = result?.importance || {};
  // Only a time typed for this result, from new: an "as of now" or "given survived to" answer
  // runs from another start, which a shared page doesn't show.
  const fromNew = !result?.current_state && !(result?.conditional_age > 0);
  const t = imp.time_basis === "given" && fromNew ? Number(imp.time) : null;
  const offer = t > 0 && Number(kept.evaluate_at) !== t;
  const u = unitInText(unit || "");
  const use = async () => {
    setBusy(true);
    setError(null);
    try {
      setKept(await setRbdCalc(rbdId, t, result.band ? { level: result.band.level } : null));
    } catch (e) {
      setError(e?.message || "Couldn't keep the time. Try again, or save the diagram.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <p className="text-muted">
      {reportTimeText(kept, unit, (iso) => formatDate(new Date(iso)))}
      {offer && (
        <>
          {" "}
          <Button variant="link" size="sm" onClick={use} disabled={busy}>
            Use {formatNumber(t, { sig: 4 })}{u ? ` ${u}` : ""} for shared pages and reports
          </Button>
        </>
      )}
      {error && <span role="alert"> {error}</span>}
    </p>
  );
}
