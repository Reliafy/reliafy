import { useEffect, useState } from "react";
import { getRbdCalc, setRbdCalc } from "../../../api.js";
import { formatDate } from "../../../dates.js";
import { formatNumber } from "../../../format.js";
import { onSharedChanged } from "../../../sharedChanged.js";
import { unitInText } from "../../../components/unitText.js";
import Button from "../../../components/ui/Button.jsx";
import Callout from "../../../components/ui/Callout.jsx";
import { isShown, reportTimeText, shownOn, unsharedTimeText } from "./calcInputs.js";

// The time a saved non-repairable diagram's shared pages and report sections show it at. Read again after
// every calculation: the first one at a typed time keeps it, unless somebody may already be reading the
// diagram (isShown), when only the button here moves it.
export function useReportTime(rbdId, result) {
  const [kept, setKept] = useState(null);
  useEffect(() => { setKept(null); }, [rbdId]);
  useEffect(() => {
    let live = true;
    const read = () => {
      if (rbdId) getRbdCalc(rbdId).then((k) => { if (live) setKept(k); }).catch(() => { if (live) setKept(null); });
    };
    read();
    const stop = onSharedChanged(read);
    return () => { live = false; stop(); };
  }, [rbdId, result]);
  return [kept, setKept];
}

// One the diagram's readers already have is said before anyone calculates, beside the time box (`before`):
// typing another time there used to change a page a customer had, and only a line under the result said so.
// Otherwise it's a quiet line under the result. The button is for the time this result was calculated at.
export default function ReportTime({ rbdId, unit, result, kept, onKept, before = false }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => { setError(null); }, [rbdId, result]);
  if (!rbdId || !kept || isShown(kept) !== before) return null;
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
      onKept(await setRbdCalc(rbdId, t, result.band ? { level: result.band.level } : null));
    } catch (e) {
      setError(e?.message || "Couldn't keep the time. Try again, or save the diagram.");
    } finally {
      setBusy(false);
    }
  };
  const said = (before ? reportTimeText : unsharedTimeText)(kept, unit, (iso) => formatDate(new Date(iso)));
  const button = offer && (
    <Button variant={before ? "secondary" : "link"} size="sm" onClick={use} disabled={busy}>
      Show {formatNumber(t, { sig: 4 })}{u ? ` ${u}` : ""} on shared pages
    </Button>
  );
  const failed = error && <span role="alert"> {error}</span>;
  if (before) {
    return (
      <Callout title={`On ${shownOn(kept.shared)}`} actions={button || null}>
        <p>{said} Calculating at another time here doesn&rsquo;t change that.{failed}</p>
      </Callout>
    );
  }
  return <p className="text-muted">{said} {button}{failed}</p>;
}

// A network's time is typed on its Calculator and saved with the diagram, so its shared pages follow a save.
export function NetworkTimeNote({ rbdId }) {
  const [kept] = useReportTime(rbdId, null);
  if (!rbdId || !isShown(kept)) return null;
  return (
    <Callout title={`On ${shownOn(kept.shared)}`}>
      <p>Shared pages show this network at the time typed here once you save it.</p>
    </Callout>
  );
}
