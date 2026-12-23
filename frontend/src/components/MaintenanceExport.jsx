import { useCallback, useEffect, useRef, useState } from "react";
import { downloadMaintenanceExport, getMaintenanceExports, startMaintenanceExport } from "../api.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { EXPORT_FORMATS, madeText, makingText, pollDelay } from "../maintenanceExport.js";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";
import Card, { CardHeader } from "./ui/Card.jsx";
import "./MaintenanceExport.css";

// Settings > General: the workspace's maintenance data as files. A press has the file made (a
// large workspace's takes minutes, in the background) and downloads it when it's ready; the
// last one made can be downloaded again for a day.
export default function MaintenanceExport() {
  const workOrders = useWorkManagementOn();
  const [byFormat, setByFormat] = useState({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  // The files this page asked for: downloaded as they become ready.
  const wanted = useRef(new Set());
  const asked = useRef(0);

  const take = useCallback((exports) => setByFormat(Object.fromEntries(exports.map((x) => [x.format, x]))), []);
  useEffect(() => {
    getMaintenanceExports().then((d) => take(d.exports)).catch(() => {}); // a press says what's wrong
  }, [take]);

  const save = useCallback(async (format) => {
    setBusy(format);
    try {
      await downloadMaintenanceExport(format);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy("");
    }
  }, []);

  const making = Object.values(byFormat).some((x) => x.status === "making");
  useEffect(() => {
    if (!making) return undefined;
    let live = true;
    let timer = null;
    const look = async () => {
      try {
        const { exports } = await getMaintenanceExports();
        if (!live) return;
        for (const x of exports) {
          if (x.status !== "making" && wanted.current.delete(x.format)) {
            if (x.status === "ready") save(x.format);
            else setError(x.error);
          }
        }
        take(exports);
        if (!exports.some((x) => x.status === "making")) return;
      } catch { /* the next look may answer */ }
      if (live) timer = setTimeout(look, pollDelay(asked.current++));
    };
    timer = setTimeout(look, pollDelay(0));
    return () => { live = false; clearTimeout(timer); };
  }, [making, save, take]);

  const make = async (format) => {
    setError("");
    asked.current = 0;
    wanted.current.add(format);
    try {
      const state = await startMaintenanceExport(format);
      setByFormat((cur) => ({ ...cur, [format]: state }));
      if (state.status === "failed") { wanted.current.delete(format); setError(state.error); }
    } catch (e) {
      wanted.current.delete(format);
      setError(e.message);
    }
  };

  return (
    <Card className="mt-4">
      <CardHeader
        title="Export maintenance data"
        subtitle={`Everything in this workspace's maintenance: assets, places, items, tasks, packages, ${workOrders ? "work orders and their costs, " : ""}readings, parts and stock, failure modes, failure reports, and a list of attached files.${workOrders ? "" : " Work orders are off here, so they're left out."}`}
      />
      <ul className="mx-list stack gap-3">
        {EXPORT_FORMATS.map((f) => {
          const x = byFormat[f.id];
          const isMaking = x?.status === "making";
          return (
            <li key={f.id} className="cluster justify-between">
              <div className="mx-what stack gap-0">
                <b>{f.label}</b>
                <span className="text-muted sm" role="status">{isMaking ? makingText(x.progress) : x?.file ? madeText(x.file) : f.body}</span>
              </div>
              <div className="actions">
                {x?.file && !isMaking && (
                  <Button variant="ghost" size="sm" onClick={() => save(f.id)} disabled={!!busy}>
                    {busy === f.id ? "Downloading…" : "Download again"}
                  </Button>
                )}
                <Button variant="secondary" size="sm" onClick={() => make(f.id)} disabled={isMaking || !!busy} aria-busy={isMaking || undefined}>
                  {isMaking ? "Making…" : "Export"}
                </Button>
              </div>
            </li>
          );
        })}
      </ul>
      {error && <Callout tone="danger" className="mb-0 mt-2">{error}</Callout>}
    </Card>
  );
}
