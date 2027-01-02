// A list row's click: the name cell holds the real link (RowLink), and the
// rest of the row opens the same address for convenience. A ctrl/cmd or
// middle click on the row opens a new tab, as it would on the link itself.
export function rowOpen(navigate, to) {
  return (e) => {
    if (e && (e.metaKey || e.ctrlKey || e.button === 1)) {
      window.open(to, "_blank", "noopener");
      return;
    }
    // Selecting text in a row shouldn't open it.
    if (typeof window !== "undefined" && window.getSelection && String(window.getSelection()).length > 0) return;
    navigate(to);
  };
}

// A list row that opens (or edits) on a double-click, or on Enter while the
// row itself has the focus (design system role 10: a row's actions are its ⋯
// menu, and the row opens on a double-click or Enter). Spread on the <tr> or
// <li>: `<tr {...rowOpenProps(() => edit(r))}>`. A double-click on a control
// inside the row (a button, a link, a field, the ⋯ menu) is that control's,
// not the row's. No `open`: nothing to spread.
const CONTROL = "button, a, input, select, textarea, label, [role='menuitem'], [role='menu']";
export function rowOpenProps(open) {
  if (!open) return {};
  return {
    tabIndex: 0,
    onDoubleClick: (e) => {
      if (e?.target?.closest?.(CONTROL)) return;
      open();
    },
    onKeyDown: (e) => {
      if (e.key !== "Enter" || e.target !== e.currentTarget) return;
      e.preventDefault();
      open();
    },
  };
}

// A list row's ⋯ menu, in the design system's order: Open, the row's own
// actions (falsy entries skipped), then the one destructive item after a line.
// ``deleteReason`` greys the destructive item with that reason (it stays in the menu).
export function rowMenuItems({ open, actions = [], onDelete, deleteLabel = "Delete…", deleteReason }) {
  const own = actions.filter(Boolean);
  return [
    ...(open ? [{ id: "open", label: "Open", onSelect: open }] : []),
    ...own,
    ...(onDelete
      ? [...(open || own.length ? [{ separator: true }] : []),
         { id: "delete", label: deleteLabel, danger: true, onSelect: onDelete,
           ...(deleteReason ? { disabled: true, reason: deleteReason } : {}) }]
      : []),
  ];
}

