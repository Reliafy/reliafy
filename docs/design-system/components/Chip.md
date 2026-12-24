# Chip

A small label: 12px sans, sentence case, 6px radius (`radius-md`). Colour only when it means something.

## Tones

- **neutral** (default) — a kind, a source, a flag ("Sample", "Shared").
- **accent** — the current or chosen thing ("Current plan", "Suggested").
- **success** — a good state ("Supported", "Inside limits"): `success-text` on `success-bg`.
- **warning** — a caveat or a fact worth a look, not a verdict ("Simulated", "Unsaved", "Past plan threshold", "Shorter than its evidence"): `warning-text` on `warning-bg`.
- **danger** — a bad state ("Contradicted", "Past replace threshold"): `danger-text` on `danger-bg`.

## Props

`tone`, `dot` (a CSS colour: a small `Swatch` (size `sm`) before the text, e.g. a distribution's chart colour; see [`Swatch.md`](Swatch.md)), `onClick` (renders a `<button>` — an editable value such as a decision), `className`, children (the words).

The words carry the meaning; colour only reinforces it.

A chip is one line. In a panel's heading (`pnl-status`), where it can carry how often a task is done ("On condition · every 500 hours or 6 months, whichever comes first"), it wraps inside its own box instead of running out of it.

## Planned: a status variant

A `status` variant (planned) will show a record's state (Draft, Active, Retired, an RCM study's stage) the one way, so `RcmStatusBadge`, `maint-badge` (a pill radius), `td-pill`, raw `chip chip-*` markup and the one-off chip classes can go. Until it's built, use `Chip` with a `tone`; never add a new badge class. See `../consolidation.md` (role 16).
