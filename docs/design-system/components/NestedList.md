# NestedList

**Planned: not built yet.** See `consolidation.md` (role 9).

A plain tree you can fold and edit, without columns: item classes, conditions, a structure. A tree with columns is `TreeTable`.

## Intended props

`nodes` (`[{id, label, children?, kind?, meta?}]`), `expanded` and `onToggle(id)` (or uncontrolled), `selected` and `onSelect(id)`, `rowActions(node)` (the row's ⋯ menu, by the menu standard), `onAdd(parentId)` (an `AddRow` at the end of a level), `openToLevel` (the one "open to level" control), `label`, `className`. A `role="tree"` with ← → ↑ ↓; one chevron (›, turning when open); indents of `space-4`.

## Replaces

The three copy-paste `maint-node` trees (ItemClasses, Conditions, Structure), `RcmTree`, the fault tree outline, the second "open to level" control and the six chevron styles.
