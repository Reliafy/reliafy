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
  return hasParams || !meanEntry ? "params" : "mean";
}
