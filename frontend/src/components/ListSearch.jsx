// Client-side list filter: an input styled like the table toolbar search.
// Lists are small and fully loaded, so filtering in the browser is exact
// and instant — no backend round-trip.
const SearchIcon = () => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <circle cx="11" cy="11" r="7" />
    <path d="m20 20-3.5-3.5" />
  </svg>
);

// `label`: its accessible name ("Search assets"); the placeholder by default. A placeholder that's a
// field list ("Name, tag or serial…") made "Name" match it beside a dialog's own Name field.
export default function ListSearch({ value, onChange, placeholder = "Search…", autoFocus = false, label = null }) {
  return (
    <div className="search live">
      <SearchIcon />
      <input
        type="search"
        value={value}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        aria-label={label || placeholder}
        autoFocus={autoFocus}
      />
    </div>
  );
}

// The match helper the list views share: case-insensitive substring over the
// fields that identify a row.
export function matches(query, ...fields) {
  const q = (query || "").trim().toLowerCase();
  if (!q) return true;
  return fields.some((f) => String(f || "").toLowerCase().includes(q));
}
