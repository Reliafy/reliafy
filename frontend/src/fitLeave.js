// Whether leaving the fit flow loses work (useLeaveGuard): a fit on the Result step not saved yet, or
// fit options chosen (Advanced fit options, a fit method, the lives of a correlated-lives fit) before
// fitting. ``state``: { step, result, kept, fitOpts }; ``kept`` is the result last saved.
export function fitLeaveDirty(state) {
  const s = state || {};
  if (s.result && s.kept !== s.result) return true;
  return (s.step || 1) < 4 && chosen(s.fitOpts);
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
  body: "The fit and the options you chose aren't saved.",
  confirmLabel: "Leave without saving",
  cancelLabel: "Keep fitting",
};
