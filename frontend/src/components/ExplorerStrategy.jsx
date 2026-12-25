import { Fragment, useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { getPackageStrategy } from "../api/maintenance/strategy.js";
import { strategyHeading, strategyRows, strategyScope, strategySubtitle, STATUS_WORDS } from "../explorerStrategy.js";
import { explorerHere } from "../products.js";
import Card, { CardHeader } from "./ui/Card.jsx";
import Chip from "./ui/Chip.jsx";
import Callout from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import Loading from "./ui/Loading.jsx";
import LoadFailed from "./LoadFailed.jsx";
import { ShowMe } from "./SectionPage.jsx";
import { planPath } from "../maintenancePlans.js";
import usePhone from "../usePhone.js";
import { formatDate } from "../dates.js";

// The Explorer's Maintenance › Strategy view (explorerTabs.js PANEL_TABS; operators only, as the
// rest of Maintenance): the packages on the asset the position picked is in, longest interval
// first, with how often each comes, its window and how its visits meet the others' (covers,
// joins, needs, and the other way round), its next visits with what becomes of each (covered, or done
// with another's), and the read's flags as notes on their rows. A
// package's name opens it beside the Tasks table (?tab=maintenance&mpkg=), as everywhere else in
// the Explorer. The read is per asset, so a position inside an asset shows its asset's packages
// and says whose they are; a place has none of its own and says so. What the visits come to is on the
// asset's plan, a link away.

const GUIDE = { guide: "lsa" };

function PackageName({ pkg, to }) {
  const missing = pkg.status === "missing" || !pkg.name;
  const name = missing ? "a package that no longer exists" : pkg.name;
  const status = !missing && pkg.status !== "active" ? STATUS_WORDS[pkg.status] : null;
  return (
    <>
      {pkg.here ? <Link className="link" to={to(pkg.id)}>{name}</Link> : name}
      {status && ` (${status})`}
      {!missing && !pkg.here && pkg.status === "active" && " (on another asset)"}
    </>
  );
}

function MeetCell({ lines, to }) {
  if (!lines.length) return <span title="Not linked to another package">—</span>;
  return (
    <div className="stack gap-1">
      {lines.map((l) => (
        <span key={l.kind}>
          {l.words}{" "}
          {l.packages.map((p, i) => (
            <Fragment key={p.id}>{i > 0 && ", "}<PackageName pkg={p} to={to} /></Fragment>
          ))}
          {l.clock && ` · ${l.clock}`}
        </span>
      ))}
    </div>
  );
}

function VisitsCell({ visits }) {
  if (!visits.length) return <span title="No visit to come">—</span>;
  return (
    <div className="stack gap-1">
      {visits.map((v) => <span key={v.key}><span className="maint-nowrap">{formatDate(v.due)}</span>{v.text && <span className="text-muted sm">: {v.text}</span>}</span>)}
    </div>
  );
}

export default function ExplorerStrategy({ row, version = 0 }) {
  const phone = usePhone();
  const { pathname, search } = useLocation();
  const navigate = useNavigate();
  const scope = strategyScope(row);
  const positionId = scope === "position" ? row.key : null;
  const [state, setState] = useState({ id: null, read: null, error: null });
  const [tries, setTries] = useState(0);

  useEffect(() => {
    if (!positionId) return undefined;
    let live = true;
    setState((s) => (s.id === positionId ? { ...s, error: null } : { id: positionId, read: null, error: null }));
    getPackageStrategy(positionId)
      .then((read) => live && setState({ id: positionId, read, error: null }))
      .catch((e) => live && setState({ id: positionId, read: null, error: e }));
    return () => { live = false; };
  }, [positionId, version, tries]);

  // A package's details, beside the Tasks table (the row picked stays picked).
  const to = (id) => explorerHere(pathname, search, { sel: row.key, tab: "maintenance", mpkg: id });
  const tasksHere = explorerHere(pathname, search, { sel: row.key, tab: "maintenance" });

  if (scope !== "position") {
    return (
      <EmptyState className="explorer-strategy" card={false} title="No packages at a place"
                  body="Packages belong to an asset's positions. Pick a position in the tree to see the packages on its asset."
                  guide={GUIDE.guide} />
    );
  }
  const mine = state.id === positionId ? state : { read: null, error: null };
  if (mine.error) {
    return <LoadFailed what="The packages on this asset didn't load." error={mine.error} onRetry={() => setTries((n) => n + 1)} />;
  }
  if (!mine.read) return <Loading label="Loading the packages…" />;

  const read = mine.read;
  const rows = strategyRows(read);
  if (!rows.length) {
    return (
      <div className="stack gap-4 explorer-strategy">
        <EmptyState title="No package on this asset yet" level={2}
                    body="Packages are made from the tasks on Tasks: choose Package the tasks… on a row's menu there."
                    actions={[{ id: "to-tasks", label: "Package the tasks here…", primary: true, onSelect: () => navigate(tasksHere) }]}
                    guide={GUIDE.guide} />
      </div>
    );
  }
  return (
    <div className="stack gap-4 explorer-strategy">
      <Card as="section" aria-label={strategyHeading(read)}>
        <CardHeader title={strategyHeading(read)} subtitle={strategySubtitle(read, row)}
                    actions={<><Link className="link" to={planPath(positionId)}>Open the plan</Link><ShowMe help={GUIDE} asHelp /></>} />
        <div className="table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Package</th>
                {!phone && <th scope="col">How often</th>}
                {!phone && <th scope="col">Window</th>}
                <th scope="col">When visits meet</th>
                {!phone && <th scope="col">Next visits</th>}
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <Fragment key={p.id}>
                  <tr>
                    <th scope="row">
                      <div className="stack gap-1 items-start">
                        <Link className="lib-name" to={to(p.id)}>{p.name}</Link>
                        {(p.status !== "active" || p.shutdown) && (
                          <span className="cluster gap-1">
                            {p.status === "paused" && <Chip tone="warning">Paused</Chip>}
                            {p.status === "retired" && <Chip>Retired</Chip>}
                            {p.shutdown && <Chip>Shutdown</Chip>}
                          </span>
                        )}
                        {/* On a phone, under the name, and the next visits under the links: five columns ran off the screen. */}
                        {phone && <span className="text-muted sm">{p.every}<br />{p.window}</span>}
                      </div>
                    </th>
                    {!phone && <td>{p.every}</td>}
                    {!phone && <td>{p.window}</td>}
                    {phone ? (
                      <td>
                        <div className="stack gap-2">
                          <MeetCell lines={p.lines} to={to} />
                          <div><span className="text-muted sm">Next visits</span><VisitsCell visits={p.visits} /></div>
                        </div>
                      </td>
                    ) : <td><MeetCell lines={p.lines} to={to} /></td>}
                    {!phone && <td><VisitsCell visits={p.visits} /></td>}
                  </tr>
                  {p.notes.length > 0 && (
                    <tr>
                      <td colSpan={phone ? 2 : 5}>
                        <div className="stack gap-2">
                          {p.notes.map((text) => (
                            <Callout key={text} tone="warning" role={null} className="mt-0">{text}</Callout>
                          ))}
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-muted sm mt-3 mb-0">What the visits take, in hours and cost, is on its plan.</p>
      </Card>
    </div>
  );
}
