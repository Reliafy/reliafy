# IconButton

A button that is only an icon: a close ×, a heading's ⋯, the tree pane's « and », a toolbar tool. Square, on the control heights, and always named.

```jsx
<IconButton label="Close" onClick={onClose}><CloseIcon /></IconButton>
<IconButton variant="secondary" label="Fold the tree away" title="Fold the tree away (Ctrl+\)">«</IconButton>
```

## Props

- `label` (required) — what it does ("Close", "More actions", "Show the tree"): its `aria-label`, and its tooltip unless `title` is given.
- `children` — the icon: an `<svg>` from `icons.jsx` (`aria-hidden`), or a glyph ("«", "»").
- `title` — a longer tooltip than the label: a shortcut ("Fold the tree away (Ctrl+\)") or, on a greyed one, why. A greyed icon button is the one place a reason may sit in `title` beside the name (README, Tooltips; `reasonGuard.test.js` counts `IconButton` with `label` as named).
- `size` — `"md"` (default, `control-md` 32px square) or `"sm"` (`control-sm` 28px). On a phone both are `control-lg` (40px) square.
- `variant` — `"ghost"` (default: no outline or fill until hovered) or `"secondary"` (an outline on `bg-surface`, for a tool in a toolbar beside outlined controls: the Explorer's « » ⋯ and Full screen).
- `pressed` — a toggle tool's state (`aria-pressed`); pressed, it takes the chosen look (`accent-subtle`, `accent-border`, `accent-text`). Leave it out on a plain action.
- `className` — a hook or layout only (`modal-close`, `ovm-trigger`, `tp-fold`), never its look.
- Any other `<button>` attribute (`onClick`, `disabled`, `aria-expanded`, `aria-haspopup`) and a `ref` reach the button.

`iconButtonClass({ size, variant, className })` gives the same classes for a shared component that draws its own button and takes a look as a class (the Explorer's `FullScreenButton`, `base={iconButtonClass({ variant: "secondary" })}`).

## Look

`text-secondary` icon at `icon-md` (`icon-sm` small), `radius-md`, no shadow; hover `bg-subtle` with `text`. The global focus ring. Glyph text at `fs-16`/600.

## Used by

The dialog's close (`Modal`, the Help drawer), a table pane's and the RBD pane's close (`TablePane`, `RbdEditor`, `RbdMaintenancePlan`), the agent's New chat and Close, the Explorer's « and » (`TreePane`), the detail panel's ⋯ (`TreeDetail`), the tree's Close everything (`OutlineBits`), and the Explorer heading's Full screen (by its class).

## Replaces

`tp-icon-btn` (it was defined three times), `rw-x` (30px, off the control grid), `chat-iconbtn` and `modal-close`'s own look (December 2026). **Left:** `rbd-icon-btn` (the RBD toolbar's, which shows its words when there's room), the readings table's `rt-more`, the list rows' `.lib-acts .act` and `more-btn`, and the Explorer tree's `tt-more`, `tp-unpin` and `rcm-mt-arrow`; move them when their files are next touched.

Source: `frontend/src/components/ui/IconButton.jsx`, `IconButton.css`.
