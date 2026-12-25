// NestedList's logic, kept apart from React so it can be tested: the rows on
// show, the keys that open a tree to a depth, and what a key press does (the
// WAI-ARIA tree view pattern). See docs/design-system/components/NestedList.md.

const kidsOf = (node, getChildren) => (getChildren ? getChildren(node) : node.children) || [];

// A row's key is the path of ids from the top ("pump/seal"), so one node can sit
// in two places (a part used in two assemblies) and open or close in each.
export const rowKey = (parentKey, id) => (parentKey ? `${parentKey}/${id}` : String(id));

// Every node's key with its depth (1 = the top level), parents before children.
export function allRows(nodes, getChildren, parentKey = "", depth = 1, out = []) {
  for (const node of nodes || []) {
    const key = rowKey(parentKey, node.id);
    const kids = kidsOf(node, getChildren);
    out.push({ key, node, depth, parentKey: parentKey || null, hasKids: kids.length > 0 });
    allRows(kids, getChildren, key, depth + 1, out);
  }
  return out;
}

// The keys to open so the tree shows `level` levels: every node with children
// above that level. Infinity (or "all") opens everything; 0 closes everything.
export function openToLevel(nodes, level, getChildren) {
  const max = level === "all" ? Infinity : level;
  return new Set(allRows(nodes, getChildren).filter((r) => r.hasKids && r.depth < max).map((r) => r.key));
}

// The rows on show, in order: a node's children only while it's open.
export function visibleRows(nodes, expanded, getChildren, parentKey = "", depth = 1, out = []) {
  for (const node of nodes || []) {
    const key = rowKey(parentKey, node.id);
    const kids = kidsOf(node, getChildren);
    const open = kids.length > 0 && expanded.has(key);
    out.push({ key, node, depth, parentKey: parentKey || null, hasKids: kids.length > 0, open });
    if (open) visibleRows(kids, expanded, getChildren, key, depth + 1, out);
  }
  return out;
}

// What a key press on the focused row does. Returns null (not ours: let it
// through) or one of {focus: key}, {toggle: key}, {activate: key}, {expandSiblings: [keys]}.
//   ↓ ↑ next / previous row · Home End first / last
//   → closed: open it; open: its first child · ← open: close it; else its parent
//   Enter: activate (pick or follow the row's name) · * open the row's siblings
//   a letter: the next row whose text starts with it
export function treeKeyAction(key, focusKey, rows, getText) {
  const i = rows.findIndex((r) => r.key === focusKey);
  if (i < 0) return rows.length && ["ArrowDown", "ArrowUp", "Home", "End"].includes(key) ? { focus: rows[0].key } : null;
  const row = rows[i];
  switch (key) {
    case "ArrowDown": return i < rows.length - 1 ? { focus: rows[i + 1].key } : { focus: row.key };
    case "ArrowUp": return i > 0 ? { focus: rows[i - 1].key } : { focus: row.key };
    case "Home": return { focus: rows[0].key };
    case "End": return { focus: rows[rows.length - 1].key };
    case "ArrowRight":
      if (!row.hasKids) return { focus: row.key };
      return row.open ? { focus: rows[i + 1].key } : { toggle: row.key };
    case "ArrowLeft":
      if (row.open) return { toggle: row.key };
      return row.parentKey ? { focus: row.parentKey } : { focus: row.key };
    case "Enter": return { activate: row.key };
    case "*": {
      const shut = rows.filter((r) => r.parentKey === row.parentKey && r.hasKids && !r.open).map((r) => r.key);
      return { expandSiblings: shut };
    }
    default: {
      if (!getText || key.length !== 1 || !/\S/.test(key)) return null;
      const ch = key.toLowerCase();
      for (let s = 1; s <= rows.length; s++) {
        const r = rows[(i + s) % rows.length];
        if (String(getText(r.node) || "").trim().toLowerCase().startsWith(ch)) return { focus: r.key };
      }
      return { focus: row.key };
    }
  }
}
