// FormModal's footer state (FormModal.jsx): while busy both buttons wait; a
// greyed submit says why (`missing`) only when it's idle; the note's place is
// kept whenever `missing` is passed, so the footer doesn't jump.
export function formModalFooter({ busy = false, canSubmit = true, missing = null }) {
  const why = !canSubmit && !busy && missing ? missing : null;
  return { why, submitDisabled: busy || !canSubmit, cancelDisabled: busy, showNote: missing != null };
}
