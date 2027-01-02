# MoreMenu

A ⋯ button that opens a small menu of one item's actions (Edit, Move up, Move down, Remove), drawn by the app's row menu (`RowMenu`: arrow keys, Enter, Esc), opened under the button; the focus goes back to the button when it closes. File: `frontend/src/components/ui/MoreMenu.jsx`.

## Props

- `label` — what it's for, the button's name: "Actions for pH 7.4–7.6".
- `items` — `[{id, label, danger?, disabled?, reason?, onSelect, items?}]`; `items` on an entry is a submenu ("Open in ›"); `reason` says why a greyed entry can't be used, in the menu.
- `text` — a word on the button in place of ⋯: a secondary button with a down arrow ("Export", on the heading of the Explorer's Maintenance, RCM and FME(C)A tabs). For one kind of action with several forms, which people look for by its name; the other actions stay under ⋯.
- `disabled`, `className` (layout only).

## Rules

- A list row's ⋯ is `RowActions` or `RowMore` (`LibRows.jsx`), which are built on this and order the menu by the standard (`rowMenuItems`, see `ContextMenu.md`, "On a list row"). Use `MoreMenu` directly only for an item that isn't a list row (a chip, a block in an editor).
- The order is the README's: Open or Edit… first, the item's own actions, then the one destructive entry last, after a line, in red, asking first (`useConfirm`).
- Never a row of icon buttons instead, and never actions only on right-click.
- The button is a ghost `more-btn`; on a phone it takes the touch size like every icon-only button.
