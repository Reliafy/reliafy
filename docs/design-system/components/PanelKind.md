# PanelKind

`LevelIcon` (`frontend/src/components/PanelKind.jsx`) is a row's kind icon: a spanner for a task, a bolt for a failure mode, a play-box for a function, a scale for a performance standard, a warning for a functional failure, an arrow for a cause. It's used in the tree's rows and lists, and as `kindIcon` on the shared `Panel`'s kind line.

The kind line itself (icon, kind, "· where", with the panel's Expand, ⋯ and Close) is now drawn by `Panel` (see `panel.md`); the old `PanelKind` component and the hand-copied `rw-panel-head` it sat in are gone.

## Props

- `type`: `fn`, `std`, `fail`, `mode`, `cause`, `task`.
- `className` (default `rw-ic`).

## Rules

- One icon per kind, so a task reads the same on the RCM and Maintenance tabs. Don't draw a kind icon by hand.
- `icon-sm` (14px), in `currentColor`.
