import Select from "../Select.jsx";
import IconButton from "../ui/IconButton.jsx";
import { CloseIcon } from "../icons.jsx";

// The assets and places a rule is about: each chosen one with a way to take it
// out, and a drop-down to add one (its options from placeOptions, null while
// they're being read). None: everywhere.
export default function ApprovalPlaces({ value, options, onChange }) {
  const chosen = new Set(value.map((p) => p.id));
  const add = (id) => {
    const o = (options || []).find((x) => x.value === id);
    if (o) onChange([...value, { id, name: o.name }]);
  };
  return (
    <div className="stack gap-2">
      {value.length > 0 && (
        <ul className="appr-picked cluster gap-2" aria-label="Where">
          {value.map((p) => (
            <li key={p.id} className="chip chip-neutral">
              {p.name}
              <IconButton size="sm" label={`Remove ${p.name}`} onClick={() => onChange(value.filter((x) => x.id !== p.id))}><CloseIcon /></IconButton>
            </li>
          ))}
        </ul>
      )}
      <Select value="" searchable ariaLabel="Add an asset or place" onChange={add}
              placeholder={options == null ? "Loading…" : value.length ? "Add another asset or place…" : "Everywhere"}
              options={(options || []).filter((o) => !chosen.has(o.value))} />
    </div>
  );
}
