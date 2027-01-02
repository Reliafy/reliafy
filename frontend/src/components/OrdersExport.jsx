import { useState } from "react";
import { downloadWorkOrders } from "../api.js";
import Button from "./ui/Button.jsx";
import Toast from "./ui/Toast.jsx";

// Orders: the tab's list as a spreadsheet, with the filters it's shown with and every order
// they match (the Closed tab shows the newest; the file has them all).
//   tab "open" | "done", and the tab's own filters: locationId, kind, query, person, priority
export default function OrdersExport({ tab, locationId, kind, query, person, priority, disabled = false }) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState("");
  const save = async () => {
    setBusy(true);
    setFailed("");
    try {
      await downloadWorkOrders({ tab, locationId, kind, query, person, priority });
    } catch (e) {
      setFailed(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Button variant="secondary" size="sm" onClick={save} disabled={disabled || busy} aria-busy={busy || undefined}>
        {busy ? "Exporting…" : "Export to Excel"}
      </Button>
      {failed && <Toast message={failed} tone="danger" onClose={() => setFailed("")} />}
    </>
  );
}
