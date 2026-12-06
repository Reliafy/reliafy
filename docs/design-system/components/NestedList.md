# NestedList

A plain tree you can fold, without columns: item classes, conditions, a product structure. A tree with columns is `TreeTable` (`TreePane`). In code: `components/ui/NestedList.jsx`, its logic in `components/ui/nestedList.js` (tested in `nestedList.test.js`).

## Use it

```jsx
<NestedList nodes={data.tree} label="Item classes"
            selected={selected} onSelect={(n) => setSelected(n.id)}
            renderRow={(node, { primary }) => (
              <>
                <button {...primary} type="button" className="link nl-name" onClick={() => setSelected(node.id)}>{node.name}</button>
                <span className="text-muted">{node.all_items} items</span>
              </>
            )} />
```

## Props

- `nodes`: `[{id, children?, …}]`, any shape. `getChildren(node)` if the children live under another name. An empty `children` list is a leaf.
- `renderRow(node, {depth, key, open, primary})`: the row's content after the chevron. Spread `primary` on the row's name (its link or button): Enter on the row follows it, and it leaves the tab order, because the row is the tab stop. The name takes `nl-name` (600 weight); quiet text after it takes `text-muted` (MutedText.md). Badges and dates keep their own classes.
- `label`: the tree's accessible name ("Item classes", "Structure of P-100").
- `selected` and `onSelect(node, key)`: a pickable tree. The picked row (by node id) is `aria-selected`, on `accent-subtle` with its name in `accent-text`. Enter picks the focused row.
- Open rows: uncontrolled with `defaultOpen` (a number of levels to show, 1 = the top level only, or `"all"`, the default), or controlled with `expanded` (a `Set` of row keys) and `onToggle(key)`. Rows that arrive later with children (a reload after an edit, a class given its first subclass) open by `defaultOpen` too; rows already seen keep what the user chose.
- `controls`: "Expand all" and "Collapse all" (`link` buttons) over the tree, when it has three rows or more. `collapsedLevel` says how many levels Collapse all leaves showing (default 0).
- `getText(node)`: the text type-to-jump matches (default `node.name ?? node.label`).

A row's key is the path of ids from the top (`pump/seal`), so the same node can sit in two places (a part used in two assemblies) and open and close in each.

## Keyboard and screen readers

The WAI-ARIA tree view pattern: `role="tree"` with `treeitem` rows (`aria-expanded`, `aria-level`, `aria-selected` when pickable) and `group` children.

- One tab stop: the row last focused, else the picked row, else the first.
- ↓ ↑ next and previous row; Home and End the first and last.
- → opens a closed row, then moves to its first child; ← closes an open row, else moves to its parent.
- Enter picks the row (`onSelect`) or follows its name; `*` opens the rows beside it; a letter jumps to the next row starting with it.
- The keys belong to the row itself: a button inside a row (edit, remove) keeps its own Enter and Space.
- The focus ring (`focus-ring-inset`) goes round the row's own line, not its whole branch.

## Look

- The chevron is the outline's (`Chevron` in `OutlineBits.jsx`, `.tp-chev`): one chevron everywhere, pointing right, turning down when open. A row with nothing inside it has the same space with no chevron, so names line up. The chevron is for the mouse; the keyboard uses → ←.
- Each level indents `space-4` past its parent's chevron, with a 1px `border` guide line down from the chevron's centre.
- Rows are at least `space-8` tall with `space-1` padding and `space-2` between their parts; they wrap on a phone.

## Not yet

- `rowActions(node)` (the row's ⋯ menu by the menu standard), `onAdd(parentId)` (an add row at the end of a level) and `openToLevel` (the one "open to level" control): add them when the first tree that needs them moves on (see `consolidation.md`, role 9). Until then the product structure keeps its quiet edit and remove buttons on the line, and the item classes put a `RowMore` (`LibRows.jsx`: Open, then Retire…, greyed with the reason while the class is in use, asking first) last in `renderRow`; the tree's CSS pushes a row's `.row-more` to the line's end.

## Replaces

The three copy-paste `maint-node` trees (item classes, conditions, product structure), retired December 2026; `nestedList.test.js` fails if `maint-tree`, `maint-node`, `maint-node-item` or `maint-toggle` come back anywhere in `src/`, or if those three files draw a tree by hand. Still to move: `RcmTree`, the fault tree outline, the second "open to level" control and the other chevron styles.
