# PositionTreePicker

**Planned: not built yet.** See `consolidation.md` (role 9).

Pick where something goes in the asset tree: the target of a move or a merge. It shows the tree (built on `NestedList`), a search, and which rows can't be chosen and why.

## Intended props

`root` (the asset opened: the picker never shows other assets), `value`, `onChange(id)`, `disabled(node)` (returns the reason a node can't be chosen, e.g. "It's inside the item being moved"), `search`, `label`, `className`. Used inside a `FormModal` or a table pane, with the move or merge's own wording on the submit button.

## Replaces

The move and merge pickers in PointMoveModal, RcmMoveModal and MergeAssetPane.
