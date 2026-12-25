import { useState } from "react";
import ListSearch, { matches } from "../ListSearch.jsx";
import EmptyState from "../ui/EmptyState.jsx";
import { Checkbox } from "../ui/Controls.jsx";

const SEARCH_FROM = 9; // a longer team gets a search box

// The team's people to tick. Someone who can't answer is shown with why, and
// can't be ticked (one already in can be taken out).
export default function PeopleList({ people, value, onChange, label }) {
  const [find, setFind] = useState("");
  const shown = (people || []).filter((p) => matches(find, p.name, p.email));
  const toggle = (uid) => onChange(value.includes(uid) ? value.filter((u) => u !== uid) : [...value, uid]);
  return (
    <div className="stack gap-2" role="group" aria-label={label}>
      {(people || []).length >= SEARCH_FROM && <ListSearch value={find} onChange={setFind} placeholder="Find someone…" />}
      <div className="appr-people-list">
        {shown.map((p) => (
          <Checkbox key={p.uid} checked={value.includes(p.uid)} disabled={!p.can_answer && !value.includes(p.uid)}
                    onChange={() => toggle(p.uid)}
                    label={<>{p.name}{(!p.can_answer || p.email) && (
                      <span className="text-muted sm"> · {p.can_answer ? p.email : p.why_not}</span>)}</>} />
        ))}
        {!shown.length && <EmptyState inline>Nobody matches.</EmptyState>}
      </div>
    </div>
  );
}
