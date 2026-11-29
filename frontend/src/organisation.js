// The Organisation page's words (local accounts): a person's status chip,
// what the roles mean, and how a one-time sign-in is described.

export const ROLE_HELP =
  "Administrators add and manage people. Members work as usual. Read-only people can look at everything and export, but not save or run analyses.";

// The chip for a person, or null when there's nothing to say (an active account).
export function statusOf(u) {
  if (u.disabled) return { tone: "neutral", label: "Disabled" };
  if (!u.password_set) return { tone: "warning", label: "Hasn't signed in yet" };
  if (u.must_change_password) return { tone: "warning", label: "Temporary password" };
  return null;
}

// What to hand the person: a link or a temporary password, with a note.
export function credentialText(result) {
  if (result?.temporary_password) {
    return {
      label: "Temporary password",
      value: result.temporary_password,
      note: "They choose their own password the first time they sign in.",
    };
  }
  const hours = result?.link_hours || 72;
  const days = Math.round(hours / 24);
  return {
    label: "Sign-in link",
    value: result?.link || "",
    note: result?.emailed
      ? `Also emailed to them. It works once, for ${days} days.`
      : `It works once, for ${days} days. Mail isn't set up here, so pass it on yourself.`,
  };
}
