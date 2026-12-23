import { useState } from "react";
import { ErrorNotice, useCapReached } from "./StorageCap.jsx";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../AuthProvider.jsx";
import { capReason } from "../plan.js";
import { getWorkspace, saveModel } from "../api.js";
import { relativeTime } from "../instrument.js";
import { canSaveAgain, forgetUnsavedFit, loadUnsavedFit } from "../unsavedFit.js";

import Button from "./ui/Button.jsx";
import Card from "./ui/Card.jsx";
// Where an unsaved fit is kept: this user's active workspace.
export function useUnsavedFitScope() {
  const { user } = useAuth();
  return `${user?.uid || "local"}:${getWorkspace()}`;
}

// A gentle reminder on the Models pages (#434): a fit was left without
// saving. One click saves it (and its data) when the data came along;
// otherwise it offers to fit it again. Dismiss forgets it.
export default function UnsavedFitReminder() {
  const scope = useUnsavedFitScope();
  const navigate = useNavigate();
  const [fit, setFit] = useState(() => loadUnsavedFit(scope));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  // At the Free plan's limit the save would only be refused: greyed, with the reason beside it.
  const full = useCapReached("models");
  if (!fit) return null;

  const dismiss = () => {
    forgetUnsavedFit(scope);
    setFit(null);
  };
  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      const file = fit.datasetId ? null : new File([fit.csv], fit.fileName, { type: "text/csv" });
      const model = await saveModel(fit.name, fit.distribution, file, fit.mapping, {
        ...fit.opts, ...(fit.datasetId ? { datasetId: fit.datasetId } : {}),
      });
      forgetUnsavedFit(scope);
      navigate(`/models/m/${model.id}`);
    } catch (err) {
      setError(err);
      setSaving(false);
    }
  };

  return (
    <Card as="section" className="unsaved-fit" aria-label="Unsaved fit">
      <div className="unsaved-fit-text">
        <b>You left a fit without saving it</b>
        <span className="text-muted sm">{fit.name} · {relativeTime(fit.at)}</span>
      </div>
      <div className="unsaved-fit-actions actions gap-3">
        {canSaveAgain(fit) ? (
          <Button onClick={save} disabled={saving || !!full}
                  reason={capReason("models", full) || null}>
            {saving ? "Saving…" : fit.datasetId ? "Save it" : "Save it and its data"}
          </Button>
        ) : (
          <button type="button" onClick={() => { forgetUnsavedFit(scope); navigate("/models/new?mode=data"); }}>
            Fit it again
          </button>
        )}
        <button type="button" className="link" onClick={dismiss} disabled={saving}>Dismiss</button>
      </div>
      <ErrorNotice error={error} style={{ flexBasis: "100%", margin: 0 }} />
    </Card>
  );
}
