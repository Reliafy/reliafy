# Stepper

**Planned: not built yet.** Until it is, copy nothing new: use FitFlow's `.steps` as it stands. See `consolidation.md` (role 12).

The numbered steps across the top of a multi-step flow (the new-model wizards: Data, Model, Results), showing which step you're on, which are done and which you can go back to. Likely wrapped in a shared fit-wizard shell, so every new-model page has the same frame.

## Intended props

`steps` (`[{id, label, done?, disabled?}]`), `current` (the id), `onStep(id)` (go back to a done step; future steps aren't buttons), `label` (the flow's name, for screen readers), `className`. The current step carries `aria-current="step"`; done steps a ✓ so state isn't colour alone. Wraps on a phone, never scrolls the page sideways.

## Replaces

The `.steps` stepper copied in FitFlow, AltNewPage, RecurrentNewPage and DegradationNewPage (only FitFlow sets `aria-current`), and `fr-step`.
