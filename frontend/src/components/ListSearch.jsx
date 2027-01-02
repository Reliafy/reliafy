import { useField } from "./ui/Field.jsx";
import "./ListSearch.css";

// The one search box (docs/design-system/components/ListSearch.md): a magnifier and a search input
// in a control-sized box. Lists are small and fully loaded, so filtering in the browser is exact
// and instant — no backend round-trip. Every list, tree, picker and table filter uses it; the
// top-bar search (GlobalSearch) and Select's own type-to-filter are the only other search inputs.
const SearchIcon = () => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <circle cx="11" cy="11" r="7" />
    <path d="m20 20-3.5-3.5" />
  </svg>
);

// The class list for the box.
function searchClass({ size = "md", className = "" } = {}) {
  return ["search", "live", "list-search", size === "sm" ? "list-search-sm" : "", className].filter(Boolean).join(" ");
}

// `label`: its accessible name ("Search assets"); the placeholder by default. A placeholder that's a
// field list ("Name, tag or serial…") made "Name" match it beside a dialog's own Name field.
// Inside a <Field> the field's label names it instead (unless `label` is given), and the box takes
// the field's id and help.
// `size`: "md" (control-md, the default) or "sm" (control-sm, for a dense row: a table pane's bar).
// `className`: layout only (its flex or width in the row it sits in), never its look.
// `inputRef`, `disabled`, `onKeyDown` and any aria-* / role go on the input itself.
export default function ListSearch({
  value, onChange, placeholder = "Search…", autoFocus = false, label = null, size = "md", className = "", inputRef, ...rest
}) {
  const field = useField();
  const named = field?.id ? label || undefined : label || placeholder;
  const input = (
    <input
      ref={inputRef}
      type="search"
      id={field?.id}
      aria-describedby={field?.describedBy}
      {...rest}
      value={value}
      placeholder={placeholder}
      onChange={(e) => onChange(e.target.value)}
      aria-label={named}
      autoFocus={autoFocus}
    />
  );
  // A box of its own is a <label>, so a click on the magnifier focuses the input too; inside a Field
  // the field's own label already points at the input, so the box is a plain div.
  const Box = field?.id ? "div" : "label";
  return (
    <Box className={searchClass({ size, className })}>
      <SearchIcon />
      {input}
    </Box>
  );
}

// The match helper the list views share: case-insensitive substring over the
// fields that identify a row.
export function matches(query, ...fields) {
  const q = (query || "").trim().toLowerCase();
  if (!q) return true;
  return fields.some((f) => String(f || "").toLowerCase().includes(q));
}
