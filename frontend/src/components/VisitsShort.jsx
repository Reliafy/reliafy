import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getVisitsShort } from "../api.js";
import { formatDate } from "../dates.js";
import { formatCount } from "../format.js";
import { shortByVisit, storesPath, visitShortWhere } from "../stores.js";
import Callout from "./ui/Callout.jsx";
import Chip from "./ui/Chip.jsx";

// The visits that will find a part short: beside each of a plan's Next visits, and on a package's page. The
// page works without the answer, so one that doesn't come says nothing.
export function useVisitsShort({ subjectId = null, packageId = null, version = 0 }) {
  const [data, setData] = useState(null);
  useEffect(() => {
    let live = true;
    setData(null);
    getVisitsShort({ subjectId, packageId }).then((d) => live && setData(d)).catch(() => {});
    return () => { live = false; };
  }, [subjectId, packageId, version]);
  return data;
}

// {"<package or task id>:<date>": the chip for that visit}
export const shortChips = (data) =>
  Object.fromEntries(Object.entries(shortByVisit(data)).map(([key, text]) => [key, <Chip key={key} tone="danger">{text}</Chip>]));

const SHOWN = 3;
// On a package's page: its next few visits that will be short, and where to do something about it.
export function PackageShort({ packageId, version = 0 }) {
  const data = useVisitsShort({ packageId, version }), visits = data?.visits || [];
  if (!visits.length) return null;
  return (
    <Callout tone="warning" role={null} title={visits.length === 1 ? "A visit will be short of parts" : `${formatCount(visits.length)} visits in the next year will be short of parts`}>
      <ul className="maint-list">
        {visits.slice(0, SHOWN).map((v) => <li key={`${v.on}:${v.job?.id || ""}`}>{v.on ? formatDate(v.on) : "No date"}: {visitShortWhere(v, data.stores)}</li>)}
        {visits.length > SHOWN && <li>and {formatCount(visits.length - SHOWN)} more</li>}
      </ul>
      <p className="m-0"><Link className="link" to={storesPath("short", { days: 365 })}>See what runs out</Link></p>
    </Callout>
  );
}
