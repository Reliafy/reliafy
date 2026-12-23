import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { SectionHeader, ShowMe } from "./SectionPage.jsx";
import { matches } from "./ListSearch.jsx";
import SectionToolbar from "./SectionToolbar.jsx";
import { RowActions } from "./LibRows.jsx";
import MoreMenu from "./ui/MoreMenu.jsx";
import { isEditable, panelRowMore } from "../contextMenu.js";

// A right-click on a row opens its ⋯ menu (the app's, not the browser's); a field keeps the browser's.
export function rowContextMenu(e) {
  if (isEditable(e.target)) return;
  const more = panelRowMore(e.target);
  if (!more) return;
  e.preventDefault();
  more.click();
}
import LoadFailed from "./LoadFailed.jsx";
import "./RegisterList.css";
import Loading from "./ui/Loading.jsx";
import Callout from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";

// The landing page of a register: Assets (the places you look after) and
// Products (what you design and build) share it, so the two look and work the
// same. The section header (title, one-line purpose, "Read the guide", the main
// action top right, a ⋯ menu); the counts line with one search box; one table:
// the name with a quiet line under it, then the numbers, each column the same
// width on both pages; the same empty state (what it is, the main action, the
// sample, the guide). Opening a row opens its tree.
//
// `rows`: null while loading. `columns`: [{ key, label, num?, cell(row) }]
// after the name. `name(row)`: { to, label, sub }. `search(row)`: the texts a
// query matches. `count`: the counts line with no query. `after`: rows after
// the list (Assets' "Not at a place yet"), given the same columns.
// `empty`: { title, text, sample (a button), more (a line under it) }.
// `onDelete(row)`: a bin at the end of each row (Delete…); the `after` rows
// then end in an empty cell of their own. `pane`: work opened from the header's
// ⋯ menu (Assets' Excel import and export), drawn under the header, above the list.
// `rowMenu(row)`: a ⋯ menu at the end of each row in place of the bin ([{id,
// label, danger?, onSelect}]: Assets' Merge into another asset… and Delete…).
// `loadError`: the list's read failed (the Error or its message): the shared
// LoadFailed card in place of the list, with Try again from `onRetry`. `error`
// stays for a failed action (a delete), shown above the list.
// `found(query, shown)`: what else the query finds, drawn under the list while
// there's a query (Assets: the positions and items inside the assets); it then
// says "nothing matches" itself, with `shown` the rows the list kept.
// `note`: said under the header (why it can only be read, what Pro adds, Assets' Free-plan limit).
// `filter`: a type filter beside the search (a ListFilter, the section pages'
// "All types" drop-down), with `keep(row)` the rows it keeps.
export default function RegisterList({
  title, purpose, help, primary, actions = null, menu, error, rows, noun, count, search, placeholder, columns, name, after = null, empty,
  className = "", onDelete = null, pane = null, rowMenu = null, loadError = null, onRetry = null, found = null,
  filter = null, keep = null, note = null,
}) {
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const all = rows || [];
  const kept = keep ? all.filter(keep) : all;
  const visible = kept.filter((r) => matches(query, ...search(r)));
  const [one, many] = noun;
  return (
    <div className={"app reg-page" + (className ? ` ${className}` : "")}>
      <SectionHeader title={title} purpose={purpose} help={help} primary={primary} actions={actions} menu={menu} />
      {note}
      {pane}
      {note}
      {error && <Callout tone="danger">{error}</Callout>}
      {loadError ? (
        <LoadFailed what={`Couldn't load your ${many}.`} error={loadError} onRetry={onRetry} />
      ) : rows === null ? (
        !error && <Loading card />
      ) : all.length === 0 && !after ? (
        <EmptyState level={2} title={empty.title} body={empty.text} action={<>{primary}{empty.sample}</>}
                    more={(empty.more || help) && <>
                      {empty.more}{empty.more && help ? " " : ""}
                      {help && <ShowMe help={help}>{empty.guide}</ShowMe>}
                    </>} />
      ) : (
        <>
          <SectionToolbar
            count={query || kept.length !== all.length ? `${visible.length} of ${all.length} ${many}` : count}
            search={{ value: query, onChange: setQuery, placeholder: placeholder || `Search ${many}…`, label: `Search ${many}` }}
          >
            {filter}
          </SectionToolbar>
          {!(found && query.trim() && !visible.length) && <div className="lib list-rows maint-scroll reg-list">
            <table className="table">
              <colgroup>
                <col className="reg-col-name" />
                {columns.map((c) => <col key={c.key} className="reg-col" />)}
                {(onDelete || rowMenu) && <col className="reg-col-act" />}
              </colgroup>
              <thead>
                <tr>
                  <th>{one[0].toUpperCase() + one.slice(1)}</th>
                  {columns.map((c) => <th key={c.key} className={c.num ? "num" : undefined}>{c.label}</th>)}
                  {(onDelete || rowMenu) && <th><span className="sr-only">Actions</span></th>}
                </tr>
              </thead>
              <tbody onContextMenu={rowContextMenu}>
                {visible.map((r) => {
                  const n = name(r);
                  return (
                    <tr key={r.id} className="is-clickable" onClick={() => navigate(n.to)}>
                      <td>
                        <Link to={n.to} className="lib-name maint-node-name" onClick={(e) => e.stopPropagation()}>{n.label}</Link>
                        {n.sub && <div className="text-muted sm reg-sub" title={typeof n.sub === "string" ? n.sub : undefined}>{n.sub}</div>}
                      </td>
                      {columns.map((c) => (
                        <td key={c.key} className={c.num ? "num" : undefined} data-label={c.label}>{c.cell(r)}</td>
                      ))}
                      {rowMenu ? (
                        // The menu's clicks stay in the menu (the row itself opens the asset).
                        <td className="lib-actions" onClick={(e) => e.stopPropagation()}>
                          <MoreMenu label={`Actions for ${n.label}`} items={rowMenu(r)} />
                        </td>
                      ) : onDelete && <RowActions item={r} to={n.to} onDelete={() => onDelete(r)} />}
                    </tr>
                  );
                })}
                {!query && after}
              </tbody>
            </table>
            {!visible.length && (query || kept.length !== all.length) && !found && <EmptyState inline className="section-nomatch">No {one} matches.</EmptyState>}
          </div>}
          {query.trim() && found && found(query.trim(), visible.length)}
        </>
      )}
    </div>
  );
}

// A count that links on when there's something to open, a quiet 0 when not.
export function CountCell({ n, to, label }) {
  if (!(n > 0)) return <span className="text-muted sm">0</span>;
  if (!to) return n;
  return <Link to={to} onClick={(e) => e.stopPropagation()} aria-label={label}>{n}</Link>;
}
