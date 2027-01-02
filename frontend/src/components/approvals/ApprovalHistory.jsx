import { useEffect, useState } from "react";
import { dayText } from "../../dates.js";
import LoadFailed from "../LoadFailed.jsx";
import EmptyState from "../ui/EmptyState.jsx";
import Loading from "../ui/Loading.jsx";

// Who changed the groups and rules, when, and each line before and after.
// `at`: the settings shown, so a change just made is read too.
export default function ApprovalHistory({ api, at }) {
  const [changes, setChanges] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let alive = true;
    api.history().then((d) => alive && setChanges(d.changes)).catch((e) => alive && setError(e));
    return () => { alive = false; };
  }, [api, at]);
  if (error) return <LoadFailed what="Couldn't load the changes." error={error} />;
  if (!changes) return <Loading />;
  if (!changes.length) return <EmptyState inline>Nothing has been set up yet.</EmptyState>;
  return (
    <ul className="appr-rules">
      {changes.map((c, i) => (
        <li key={i} className="appr-rule">
          <div className="appr-rule-text">
            <span>{c.by.name} {c.did} the {c.what} “{c.title}”, {dayText(c.on)}</span>
            {c.changes.map((l) => (
              <span key={l.what} className="text-muted sm">
                {l.what}: {l.before || "nothing"}, now {l.after || "nothing"}</span>
            ))}
          </div>
        </li>
      ))}
    </ul>
  );
}
