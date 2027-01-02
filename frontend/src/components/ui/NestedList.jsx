import { useMemo, useRef, useState } from "react";
import { Chevron } from "../OutlineBits.jsx";
import { allRows, openToLevel, rowKey, treeKeyAction, visibleRows } from "./nestedList.js";
import "./NestedList.css";

// A plain tree you can fold, without columns (item classes, conditions, a
// product structure). A tree with columns is TreeTable (TreePane). The rules
// are in docs/design-system/components/NestedList.md.
//
// It's a WAI-ARIA tree: one tab stop (the row last focused), ↑ ↓ Home End to
// move, → ← to open, close or go to the child or parent, * to open a level,
// a letter to jump, Enter to pick the row (onSelect) or follow its name.
//
//   nodes        [{id, children?, …}] — any shape; `getChildren(node)` if the children live elsewhere
//   renderRow    (node, {depth, key, open, primary}) => the row's content. Spread `primary` on the
//                row's name (its link or button): Enter follows it, and it leaves the tab order
//                (the row is the tab stop).
//   label        the tree's accessible name
//   getText      (node) => text for type-to-jump (default node.name ?? node.label)
//   selected / onSelect(node, key)  a pickable tree: the picked row (by node id) is aria-selected
//   expanded / onToggle(key)        controlled open rows (a Set of row keys), or
//   defaultOpen  uncontrolled: a level to open to (1 = top level only) or "all" (default)
//   controls     true: "Expand all" and "Collapse all" over the tree (shown when it has 3+ rows)
//   collapsedLevel  what "Collapse all" opens to (default 0: everything closed)
export default function NestedList({
  nodes, renderRow, label, getText = (n) => n.name ?? n.label, getChildren,
  selected, onSelect, expanded: controlled, onToggle, defaultOpen = "all",
  controls = false, collapsedLevel = 0, className = "",
}) {
  const [own, setOwn] = useState(() => openToLevel(nodes, defaultOpen, getChildren));
  // Rows that arrive later with children (a reload after an edit, a class given its first
  // subclass) open by defaultOpen too; the ones already seen keep what the user chose.
  const parents = (list) => allRows(list, getChildren).filter((r) => r.hasKids);
  const [seen, setSeen] = useState(() => new Set(parents(nodes).map((r) => r.key)));
  const [seenNodes, setSeenNodes] = useState(nodes);
  if (!controlled && nodes !== seenNodes) {
    const fresh = parents(nodes).filter((r) => !seen.has(r.key));
    const level = defaultOpen === "all" ? Infinity : defaultOpen;
    setSeenNodes(nodes);
    if (fresh.length) {
      setSeen(new Set([...seen, ...fresh.map((r) => r.key)]));
      const add = fresh.filter((r) => r.depth < level).map((r) => r.key);
      if (add.length) setOwn(new Set([...own, ...add]));
    }
  }
  const expanded = controlled || own;
  const setExpanded = (next) => {
    if (controlled) {
      for (const k of new Set([...expanded, ...next])) if (expanded.has(k) !== next.has(k)) onToggle?.(k);
    } else setOwn(next);
  };
  const toggle = (key) => {
    if (controlled) return onToggle?.(key);
    setOwn((s) => { const n = new Set(s); n.has(key) ? n.delete(key) : n.add(key); return n; });
  };

  const rows = useMemo(() => visibleRows(nodes, expanded, getChildren), [nodes, expanded, getChildren]);
  const byKey = useMemo(() => new Map(rows.map((r) => [r.key, r])), [rows]);
  const total = useMemo(() => allRows(nodes, getChildren).length, [nodes, getChildren]);
  const [focusKey, setFocusKey] = useState(null);
  const items = useRef(new Map());
  // The tab stop: the row last focused if it's still on show, else the picked row, else the first.
  const tabKey = byKey.has(focusKey) ? focusKey
    : (rows.find((r) => selected != null && r.node.id === selected) || rows[0])?.key;

  const focusRow = (key) => {
    setFocusKey(key);
    items.current.get(key)?.focus();
  };
  const activate = (row) => {
    if (onSelect) return onSelect(row.node, row.key);
    items.current.get(row.key)?.querySelector(":scope > .nl-row [data-nl-primary]")?.click();
  };

  const onKeyDown = (e) => {
    const li = e.target.closest?.('[role="treeitem"]');
    // Keys belong to the row itself, not a control inside it (an Edit button keeps its Enter).
    if (!li || li !== e.target || e.altKey || e.ctrlKey || e.metaKey) return;
    const act = treeKeyAction(e.key, li.dataset.nlKey, rows, getText);
    if (!act) return;
    e.preventDefault();
    e.stopPropagation();
    if (act.focus) focusRow(act.focus);
    if (act.toggle) toggle(act.toggle);
    if (act.activate) activate(byKey.get(act.activate));
    if (act.expandSiblings?.length) setExpanded(new Set([...expanded, ...act.expandSiblings]));
  };

  const renderLevel = (level, parentKey, depth) => level.map((node) => {
    const key = rowKey(parentKey, node.id);
    const row = byKey.get(key);
    if (!row) return null;
    const kids = (getChildren ? getChildren(node) : node.children) || [];
    const isSelected = onSelect ? selected != null && selected === node.id : undefined;
    return (
      <li key={key} role="treeitem" data-nl-key={key} className="nl-item"
          ref={(el) => { if (el) items.current.set(key, el); else items.current.delete(key); }}
          tabIndex={key === tabKey ? 0 : -1} aria-expanded={row.hasKids ? row.open : undefined}
          aria-selected={isSelected} aria-level={depth}
          onFocus={(e) => { if (e.target === e.currentTarget) setFocusKey(key); }}>
        <div className={"nl-row" + (isSelected ? " is-selected" : "")}>
          {row.hasKids ? (
            <span className={"tp-chev nl-chev" + (row.open ? " open" : "")} aria-hidden="true"
                  onClick={() => { toggle(key); setFocusKey(key); }}><Chevron /></span>
          ) : <span className="tp-chev-sp" aria-hidden="true" />}
          {renderRow(node, { depth, key, open: row.open, primary: { tabIndex: -1, "data-nl-primary": "" } })}
        </div>
        {row.open && <ul role="group" className="nl-group">{renderLevel(kids, key, depth + 1)}</ul>}
      </li>
    );
  });

  return (
    <>
      {controls && total > 2 && (
        <div className="nl-controls cluster items-stretch gap-3">
          <button type="button" className="link quiet" onClick={() => setExpanded(openToLevel(nodes, "all", getChildren))}>Expand all</button>
          <button type="button" className="link quiet" onClick={() => setExpanded(openToLevel(nodes, collapsedLevel, getChildren))}>Collapse all</button>
        </div>
      )}
      <ul role="tree" aria-label={label} className={"nl-tree" + (className ? ` ${className}` : "")} onKeyDown={onKeyDown}>
        {renderLevel(nodes || [], "", 1)}
      </ul>
    </>
  );
}
