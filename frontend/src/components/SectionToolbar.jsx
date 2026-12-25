import ListSearch from "./ListSearch.jsx";
import Select from "./Select.jsx";
import "./SectionList.css";

// The one bar above a list's table (docs/design-system/components/ListPage.md): the count at
// the left, then anything that belongs beside it (the tag chips, a view switch), a gap, then the
// list's filters and its search at the right. Every list page and every list in a tab uses it,
// through SectionList or on its own; `tablebar` is written nowhere else (sectionListGuard.test.js).
//
//   count     the count line ("12 models", "3 of 12 models", "Loading…"); a phone gives it a row
//   start     things that sit right after the count (SectionList's tag chips, a List/Structure switch)
//   children  the filters, at the right before the search (a ListFilter, a place picker, a Switch)
//   search    { value, onChange, placeholder, label? }: the list's one ListSearch, last
//   className layout only (a page's margin), never its look
export default function SectionToolbar({ count, start = null, children = null, search = null, className = "" }) {
  return (
    <div className={"tablebar section-tablebar" + (className ? ` ${className}` : "")}>
      {count != null && count !== "" && <span className="count">{count}</span>}
      {start}
      <span className="grow" />
      {children}
      {search && (
        <ListSearch value={search.value} onChange={search.onChange} placeholder={search.placeholder}
                    label={search.label || null} />
      )}
    </div>
  );
}

// The one type filter of a list: a drop-down whose first choice shows everything ("All types",
// "Every kind", "Active and paused"). Tag chips are for what a row holds (several at once); a
// SegmentedControl switches a view, never filters a list.
//   label    its accessible name ("Type", "Status")
//   options  [{ value, label }], the "show everything" choice first with value ""
//   searchable  as Select's: a box to find a choice (left out: only in a long list)
export function ListFilter({ label, value, onChange, options, searchable }) {
  return <Select className="section-type-filter" ariaLabel={label} value={value} onChange={onChange} options={options} searchable={searchable} />;
}

// The count line's usual words: "12 models", "1 model", or "3 of 12 models" while a search or a
// filter hides some. `noun` is [one, many].
export function countText(shown, total, [one, many]) {
  if (shown === total) return `${total} ${total === 1 ? one : many}`;
  return `${shown} of ${total} ${many}`;
}
