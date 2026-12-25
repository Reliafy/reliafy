import { useEffect, useState } from "react";
import { getSignalStorage, setSignalStorageCap } from "../api.js";
import { fmtMB } from "../signals.js";
import { formatCount } from "../format.js";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";

import Card from "./ui/Card.jsx";
// What the workspace's snapshots take up, with an optional warning level.
// It only warns: nothing is ever deleted. Shown once there is something stored.

export default function SignalStorage({ refresh }) {
  const [st, setSt] = useState(null);
  const [editing, setEditing] = useState(false);
  const [cap, setCap] = useState("");
  const [err, setErr] = useState(null);

  useEffect(() => {
    let live = true;
    getSignalStorage().then((d) => live && setSt(d)).catch(() => live && setSt(null));
    return () => { live = false; };
  }, [refresh]);
  if (!st || (st.snapshots === 0 && !st.cap_mb)) return null;

  const save = async (value) => {
    setErr(null);
    try {
      setSt(await setSignalStorageCap(value));
      setEditing(false);
    } catch (x) {
      setErr(x.message);
    }
  };
  return (
    <Card size="inner" pad="sm" className={`sg-storage text-muted sm${st.over_cap ? " sg-over" : ""}`} role={st.over_cap ? "alert" : "status"}>
      <span>
        Snapshots in this workspace: <strong>{formatCount(st.snapshots)}</strong> using <strong>{fmtMB(st.bytes)}</strong>
        {st.cap_mb ? <> of the {st.cap_mb} MB warning level</> : null}.
      </span>
      {st.over_cap && <strong> Over the level you set. Nothing is deleted: this is a reminder to decide what to keep.</strong>}
      {!editing ? (
        <button type="button" className="link" onClick={() => { setCap(st.cap_mb ? String(st.cap_mb) : ""); setEditing(true); }}>
          {st.cap_mb ? "Change the warning level" : "Warn me at a size"}
        </button>
      ) : (
        <form className="cluster items-end" onSubmit={(e) => { e.preventDefault(); save(cap === "" ? null : Number(cap)); }}>
          <Field label="Warn above (MB)" size="compact">
            <TextInput type="number" inputMode="decimal" min="1" step="any" value={cap} onChange={(e) => setCap(e.target.value)} placeholder="no warning" />
          </Field>
          <button type="submit" className="sm">Save</button>
          {st.cap_mb && <button type="button" className="secondary sm" onClick={() => save(null)}>Turn off</button>}
          <button type="button" className="ghost sm" onClick={() => setEditing(false)}>Cancel</button>
        </form>
      )}
      {err && <span className="sg-bad" role="alert"> {err}</span>}
    </Card>
  );
}
