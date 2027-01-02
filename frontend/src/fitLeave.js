// Whether leaving the fit flow loses work (useLeaveGuard): a fit on the Result step not saved yet, or
// fit options chosen (Advanced fit options, a fit method, the lives of a correlated-lives fit) before
// fitting, or values pasted and not read yet, or the unit typed for data that has none. ``state``:
// { step, result, kept, fitOpts, pasted, unit }; ``kept`` is the result last saved, ``pasted`` the text
// in the paste box while it's the source, ``unit`` the unit typed.
export function fitLeaveDirty(state) {
  const s = state || {};
  if (s.result && s.kept !== s.result) return true;
  if ((s.step || 1) === 1 && String(s.pasted || "").trim()) return true;
  return (s.step || 1) < 4 && (chosen(s.fitOpts) || !!String(s.unit || "").trim());
}

// An option counts once it holds something: true, a number, text, or an object or list with content.
function chosen(value) {
  if (value == null || value === false || value === "") return false;
  if (Array.isArray(value)) return value.some(chosen);
  if (typeof value === "object") return Object.values(value).some(chosen);
  return true;
}

export const FIT_LEAVE_CONFIRM = {
  title: "Leave without saving this fit?",
  body: "What you've entered, and any fit made from it, isn't saved.",
  confirmLabel: "Leave without saving",
  cancelLabel: "Keep fitting",
};

// The new fit's page keeps more than that (unsavedFit.js, fitMemory.js), and the page and its dialog say so
// in the same words: the dialog said nothing was saved while the page said the fit was kept.
export const FIT_KEPT = "This browser keeps your latest fit on the Models page, so you can save it later.";
const SETUP_KEPT = "This tab keeps what you've set until you close it: fit the same dataset again and it's as you left it.";

// What leaving the new fit's page asks. ``state``: fitLeaveDirty's, with ``fitKept`` (the fit on the Result
// step is on the Models page) and ``setupKept`` (the Model step's choices are kept for this tab). The way out
// is red only when something goes.
export function fitLeaveConfirm(state) {
  const s = state || {};
  const words = (body, lost) => ({ ...FIT_LEAVE_CONFIRM, body, destructive: lost });
  if ((s.step || 1) === 1 && String(s.pasted || "").trim()) return words("The values you've pasted aren't kept.", true);
  if (s.step === 4 && s.result) {
    if (s.fitKept) return words(FIT_KEPT, false);
    return words(`This fit isn't kept.${s.setupKept ? ` ${SETUP_KEPT}` : ""}`, true);
  }
  if (!s.setupKept) return words("What you've set for this fit isn't kept.", true);
  return { ...FIT_LEAVE_CONFIRM, title: "Leave this fit?", body: SETUP_KEPT, confirmLabel: "Leave the fit", destructive: false };
}
