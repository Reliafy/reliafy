// Which source a ModelPicker opens on (Saved model, Type parameters, Mean, ...). Pure, tested in
// modelPickerSource.test.js. ``initialSource`` wins: a dialog that hides the picker and shows it
// again (an RBD block's Two failure modes ticked, then unticked) keeps the tab the user chose
// (NET-J04: it used to fall back to Mean, so a failure rate typed next was taken as an MTBF).
export function pickerStartSource({ value = null, initialSource = null, oneShot = false, wear = false, joint = null,
  initialSavedId = "", preferSaved = false, meanEntry = null } = {}) {
  if (initialSource) return initialSource;
  const hasParams = value?.source === "params" && (value.params || []).length > 0;
  if (oneShot && value?.kind === "per_demand") return "oneshot";
  if (wear && value?.kind === "wear") return "wear";
  if (joint && value?.kind === "joint") return "joint";
  if (value?.source === "saved" || initialSavedId || (preferSaved && !hasParams)) return "saved";
  // An exponential where Mean is offered reopens as its mean (MTBF or MTTR), the form it was most
  // likely typed in (NET-J07: a repair saved as MTTR 240 reopened as "Failure rate λ", so 72 typed
  // next was saved as a rate, MTTR 0.0139 h).
  if (hasParams && meanEntry && exponentialMean(value) != null) return "mean";
  return hasParams || !meanEntry ? "params" : "mean";
}

// The mean (1/λ) of a typed exponential model, else null.
export function exponentialMean(value) {
  if (value?.source !== "params" || value.distribution_id !== "exponential") return null;
  const params = value.params || [];
  if (params.length !== 1 || params[0].name !== "failure_rate") return null;
  const rate = Number(params[0].value);
  return rate > 0 && Number.isFinite(rate) ? 1 / rate : null;
}

// Why a typed number box isn't a number, else null (blank is "not given yet", not an error). The
// boxes are plain text: a number box let "12e" (half of "12 years") stand while the model kept 12,
// and Save stayed on (NEW-J22). The same rule as the picker's own reading, Number(text).
export function numberEntryError(text) {
  const t = String(text ?? "").trim();
  if (!t) return null;
  return Number.isFinite(Number(t)) ? null
    : "Type a number only (like 105120 or 1.2e5), in the unit shown: no words or commas.";
}
