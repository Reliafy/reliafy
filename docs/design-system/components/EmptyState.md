# EmptyState

**Planned: not built yet.** Until it is, use `TabLanding` (an Explorer tab) or `SectionEmpty` (a section list); don't add another empty class. See `consolidation.md` (role 4).

What a list, tab or panel shows when it has nothing yet: a heading that says so, one line on what goes here, the ways to add the first one and the guide. It grows from `TabLanding` and `SectionEmpty`, which then use it. A failed load is never an empty state (`LoadFailed`), and nothing shows it before the load is in (`Loading`).

## Intended props

`title` ("No models yet"), `body` (one line), `actions` (`[{id, label, onSelect, primary, disabled, reason}]`, at most one primary), `guide` (a guide slug, for Read the guide), `sample` (optional link to a sample to open), `inline` (a quiet one-line form for a small spot: a cell, a short card), `className`.

## Replaces

`RbdEmptyState`, `.empty` / `card empty`, `home-none`, `fr-empty`, `ds-part-empty`, `rsw-empty`, `tp-empty`, `team-empty`, `chat-empty` and about 30 other one-off empty classes.
