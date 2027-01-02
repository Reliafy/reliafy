import { useState } from "react";
import { Link } from "react-router-dom";
import { matches } from "./ListSearch.jsx";
import SectionToolbar, { ListFilter, countText } from "./SectionToolbar.jsx";
import PageHeader from "./ui/PageHeader.jsx";
import LoadFailed from "./LoadFailed.jsx";
import HelpLink from "./ui/HelpLink.jsx";
import { ShowMeHow } from "./Walkthrough.jsx";
import { openGuide, usePageGuide } from "./HelpButton.jsx";
import { getWalkthrough } from "../walkthroughs.js";
import { SampleGroups } from "./LibRows.jsx";
import { useNavCrumbs } from "../RolesProvider.jsx";
import Loading from "./ui/Loading.jsx";
import EmptyState, { SamplesHidden } from "./ui/EmptyState.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";

export { SectionToolbar, ListFilter, countText };

// One template for every section's landing page and its children's pages:
//
//   header   title, a purpose (up to two lines) and its help link, the main action
//            ("New …") top right with any secondary actions beside it;
//   starter  at most one starter banner, styled the same everywhere;
//   list     the section's full list: search, a type filter where the section
//            has types, the user's own items then the shared samples, and
//            one empty state that points at the samples and the guide.
//
// A section's own landing page has no label above its title; a child page
// (Models › Non-repairable) shows its menu entry there, linked.

// A section's help: its walkthrough when it has one (it opens a sample and
// points at each step), else its how-to guide in the Help drawer. The label
// names what it does: "Take the tour" or "Read the guide", never "Show me how"
// (design system, HelpLink). In a section header (``asHelp``) it is the quiet
// help link (ui/HelpLink); in a sentence (an empty state) an inline text link.
export function ShowMe({ help, children, asHelp = false, className = "" }) {
  if (!help) return null;
  if (help.walkthrough && getWalkthrough(help.walkthrough)) {
    return <ShowMeHow id={help.walkthrough} asHelp={asHelp} className={className}>{children || "Take the tour"}</ShowMeHow>;
  }
  if (!help.guide) return null;
  if (asHelp) return <HelpLink kind="guide" onClick={() => openGuide(help.guide)} />;
  return (
    <button type="button" className={"link wt-launch" + (className ? ` ${className}` : "")} onClick={() => openGuide(help.guide)}>
      {children || "Read the guide"}
    </button>
  );
}

//   section  the menu entry's id (navigation.js): on a child page its label
//            shows above the title, linked (none on the entry's landing page)
//   title, purpose, help ({ walkthrough?, guide? }), primary, actions, menu
export function SectionHeader({ section, title, purpose, help, primary, actions, menu, children }) {
  const crumbs = useNavCrumbs(section);
  usePageGuide(help?.guide || null); // the top bar's "?" opens this page's guide
  return (
    <PageHeader
      className="section-header"
      crumbs={section ? crumbs : []}
      title={title}
      meta={(purpose || help) && (
        <span className="sh-purpose">
          {purpose && <span className="sh-purpose-text" title={typeof purpose === "string" ? purpose : undefined}>{purpose}</span>}
          <ShowMe help={help} asHelp />
        </span>
      )}
      primary={primary}
      actions={actions}
      menu={menu}
    >
      {children}
    </PageHeader>
  );
}

// The one starter banner a section may show: an icon, a title, a line, and a
// link (or a button) to start.
// ``terms``: an optional quieter line after the plain description (a
// standard's vocabulary, for the people who search for it).
export function SectionStarter({ icon, title, body, terms, to, state, onClick, cta = "Start" }) {
  return (
    <div className="sif-card section-starter">
      {icon && <span className="sif-card-ic">{icon}</span>}
      <div className="sif-card-body">
        <b>{title}</b>
        <span className="text-muted sm">{body}</span>
        {terms && <small className="sif-card-terms text-muted xs">{terms}</small>}
      </div>
      {to ? (
        <Link className="link quiet sm sif-card-cta" to={to} state={state} onClick={onClick}>{cta} →</Link>
      ) : (
        <button type="button" className="link quiet sm sif-card-cta" onClick={onClick}>{cta} →</button>
      )}
    </div>
  );
}

// The empty list: what goes here, the section's main action, and the two ways
// in for someone who hasn't made one yet: the samples (hidden ones come back
// from Settings) and the guide. A team's workspace has no samples: only the guide.
export function SectionEmpty({ title, body, action, help }) {
  const { workspace } = useWorkspace();
  const more = workspace === "personal" ? <SamplesHidden help={help} /> : help && <ShowMe help={help} />;
  return <EmptyState level={2} title={title} body={body} action={action} more={more} />;
}

// The section's list.
//
//   rows      the items, or null while loading
//   noun      [one, many] for the count ("model", "models")
//   fields    (row) => the strings a search matches on (the id always counts)
//   types     optional [{ value, label }]: a type filter, with typeOf(row)
//   head      the <th> cells; render(row) returns its <tr>
//   empty     { title, body, action } for SectionEmpty, with help
//   className extra class on the table's wrapper (e.g. "ds-lib")
//   tagsOf    optional (row) => its tags: chips that filter the list (a row must
//             have every chip that's on)
//   initialType a type to filter by on arrival (a link's ?kind=)
//   loadError the list's read failed (the Error or its message): the shared
//             LoadFailed card in place of the list, never "Loading…" under it
//   onRetry   loads the list again (LoadFailed's Try again)
export function SectionList({
  rows, noun, fields, types, typeOf, tagsOf, head, render, empty, help, placeholder, className = "",
  initialType = "", loadError = null, onRetry = null,
}) {
  const [query, setQuery] = useState("");
  const [type, setType] = useState(initialType || "");
  const [on, setOn] = useState([]);
  if (loadError) return <LoadFailed what={`Couldn't load your ${noun[1]}.`} error={loadError} onRetry={onRetry} />;
  if (rows === null || rows === undefined) return <Loading card />;
  if (!rows.length) return <SectionEmpty {...empty} help={help} />;
  const many = noun[1];
  const visible = rows.filter((r) =>
    (!type || typeOf(r) === type)
    && (!on.length || on.every((t) => (tagsOf(r) || []).includes(t)))
    && matches(query, ...(fields ? fields(r) : [r.name]), r.id));
  const allTags = tagsOf ? [...new Set(rows.flatMap((r) => tagsOf(r) || []))] : [];
  const toggle = (t) => setOn((cur) => (cur.includes(t) ? cur.filter((x) => x !== t) : [...cur, t]));
  const present = types ? types.filter((t) => rows.some((r) => typeOf(r) === t.value)) : [];
  return (
    <>
      <SectionToolbar
        count={countText(visible.length, rows.length, noun)}
        start={allTags.length > 0 && (
          <div className="section-tags" role="group" aria-label="Filter by what it holds">
            {allTags.map((t) => (
              <button key={t} type="button" aria-pressed={on.includes(t)}
                className={"chip chip-btn " + (on.includes(t) ? "chip-accent" : "chip-neutral")}
                onClick={() => toggle(t)}>
                {t}
              </button>
            ))}
            {on.length > 0 && <button type="button" className="link" onClick={() => setOn([])}>Clear</button>}
          </div>
        )}
        search={{ value: query, onChange: setQuery, placeholder: placeholder || `Search ${many}…` }}
      >
        {(present.length > 1 || type) && (
          <ListFilter
            label="Type"
            value={type}
            onChange={setType}
            options={[{ value: "", label: "All types" }, ...(type && !present.some((t) => t.value === type)
              ? [...present, ...types.filter((t) => t.value === type)] : present)]}
          />
        )}
      </SectionToolbar>
      <div className={"lib list-rows" + (className ? " " + className : "")}>
        <table className="table">
          <thead><tr>{head}</tr></thead>
          <tbody>
            <SampleGroups rows={visible} cols={Array.isArray(head) ? head.length : 5} render={render} />
          </tbody>
        </table>
        {!visible.length && <EmptyState inline className="section-nomatch">Nothing matches.</EmptyState>}
      </div>
    </>
  );
}
