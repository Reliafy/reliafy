// The RBD toolbar's own icons.

export const Caret = () => (
  <svg viewBox="0 0 12 12" width="10" height="10" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
    <path d="M2.5 4.5 6 8l3.5-3.5" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);

// The save status's icon: a tick (saved), a pulsing dot (saving), a warning (couldn't save) or a dot.
export function SaveIcon({ kind }) {
  // Saved is a cloud with a tick, not a bare tick: beside the check's ✓ (Valid) on a phone, where
  // both show their icon alone, two ticks side by side read as one thing said twice.
  if (kind === "saved") {
    return (
      <svg className="rbd-save-icon" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4.6 12.5h7a2.9 2.9 0 0 0 .4-5.8A4 4 0 0 0 4.3 6 3.3 3.3 0 0 0 4.6 12.5Z" /><path d="m6.2 9.2 1.4 1.4 2.6-2.7" /></svg>
    );
  }
  if (kind === "warn") {
    return (
      <svg className="rbd-save-icon" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M8 2.2 14.2 13H1.8L8 2.2Z" /><path d="M8 6.5v3M8 11.4v.1" /></svg>
    );
  }
  if (kind === "saving") return <span className="rbd-save-dot is-busy" aria-hidden="true" />;
  return <span className="rbd-save-dot" aria-hidden="true" />;
}

export const MoreIcon = () => (
  <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor" aria-hidden="true">
    <circle cx="5" cy="12" r="1.8" /><circle cx="12" cy="12" r="1.8" /><circle cx="19" cy="12" r="1.8" />
  </svg>
);

export const UndoIcon = () => (
  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M9 14 4 9l5-5" /><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11" />
  </svg>
);
export const RedoIcon = () => (
  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="m15 14 5-5-5-5" /><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13" />
  </svg>
);
export const SlidersIcon = () => (
  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M4 7h10M18 7h2M4 17h4M12 17h8" /><circle cx="16" cy="7" r="2" /><circle cx="10" cy="17" r="2" />
  </svg>
);
