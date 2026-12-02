# IconButton

**Planned: not built yet.** Until it is, use a `ghost` `Button` with `size="sm"`. See `consolidation.md` (role 18).

A button that is only an icon (close ×, a row's ⋯, a toolbar tool), square, on the control heights, with a required accessible name.

## Intended props

`icon` (from `icons.jsx`), `label` (required: its `aria-label` and tooltip), `size` ("sm" = `control-sm`, "md" = `control-md`; `control-lg` on a phone, as every control), `variant` ("ghost" default, "secondary"), `pressed` (for a toggle tool: `aria-pressed`), `onClick`, `disabled`, `className`. Icon `icon-md`; `radius-md`; the global focus ring.

## Replaces

`tp-icon-btn` (defined three times), `rw-x` (30px, off the control grid), `rbd-icon-btn`, `chat-iconbtn`, `modal-close` and about 8 more.
