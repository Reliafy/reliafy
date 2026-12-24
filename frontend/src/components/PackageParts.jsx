import { useEffect, useState } from "react";
import { getPackageParts } from "../api.js";
import { formatNumber } from "../format.js";
import { riskText } from "../sparesPlan.js";
import { countedText, dayText, usableWhere } from "../sparesYear.js";
import { ResultDetails } from "./ui/ResultSummary.jsx";
import { Checkbox } from "./ui/Controls.jsx";
import LoadFailed from "./LoadFailed.jsx";
import Loading from "./ui/Loading.jsx";
import Section from "./ui/Section.jsx";
import "./LsaPanel.css";

// A package's next visit against stock (maintenance get.package_parts): each part its tasks use,
// how many the visit needs and how many are usable now, when an order placed today lands (before
// the visit or after), and the chance a part runs out before that order lands, counting the
// visit's jobs and failures wherever the part is used. Untick a task to see the answer without it
// (a what-if: nothing changes until you take the task out of the package). The Packages page and
// the Explorer's Packages view both show it; built from the shared .table and ResultDetails.
export default function PackageParts({ packageId, version = 0, className = "" }) {
  const [leave, setLeave] = useState([]);
  const [state, setState] = useState({ key: null, data: null, error: null });
  const key = `${packageId}:${version}:${leave.join(",")}`;
  useEffect(() => {
    let live = true;
    getPackageParts(packageId, { leaveOut: leave })
      .then((data) => live && setState({ key, data, error: null }))
      .catch((e) => live && setState({ key, data: null, error: e.message }));
    return () => { live = false; };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  const data = state.data; // the last answer stays while a what-if is worked out
  const flip = (id) => setLeave((l) => (l.includes(id) ? l.filter((x) => x !== id) : [...l, id]));
  if (state.error) return <LoadFailed error={state.error} what="Couldn't check the parts." />;
  if (!data) return <Loading inline as="p" label="Checking the parts against stock…" />;
  if (!data.visit || !data.parts.length) return null;
  return (
    <Section className={`pk-parts ${className}`.trim()} data-testid="package-parts" headingLevel={4} label="Parts for the next visit" title={`Parts for the visit on ${dayText(data.visit.on)}`}>
      <div className="maint-scroll">
        <table className="table">
          <thead>
            <tr><th scope="col">Part</th><th scope="col">Needed</th><th scope="col">Usable now</th>
              <th scope="col">Ordered today, lands</th><th scope="col">Chance it runs out first</th></tr>
          </thead>
          <tbody>
            {data.parts.map((r) => (
              <tr key={r.part.id}>
                <td><b>{r.part.part_number}</b> {r.part.name}</td>
                <td className={r.short ? "maint-overdue num" : "num"}>{formatNumber(r.needed_most)}{r.short ? " ! short" : ""}
                  {r.needed < r.needed_most - 0.005 && <div className="text-muted sm">≈ {formatNumber(r.needed, { sig: 2 })} expected</div>}</td>
                <td className="num">{formatNumber(r.usable_now)}
                  {usableWhere(r, data.stores) && <div className="text-muted sm maint-words">{usableWhere(r, data.stores)}</div>}
                  <div className="text-muted sm">{countedText(r, data.today)}</div></td>
                <td>{dayText(r.order_today_arrives)}
                  <div className={r.arrives_before_visit ? "text-muted sm" : "maint-overdue"}>{r.arrives_before_visit ? "before the visit" : "after the visit"}</div></td>
                <td className="num">{riskText(r.chance_short_before_arrival)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ResultDetails summary="Which jobs to do at this visit" open={leave.length > 0}>
        <p className="text-muted">Untick a job to see the parts without it. This only shows the answer: take the task out of the
          package to change the plan.</p>
        <ul className="pk-members">
          {data.parts.flatMap((r) => r.jobs.map((j) => ({ ...j, part: r.part }))).map((j) => (
            <li key={`${j.task.id}-${j.part.id}`} className="pk-member">
              <Checkbox className="pk-member-main" checked={!j.left_out} disabled={j.too_young} onChange={() => flip(j.task.id)}
                        label={<>
                          <span>{j.task.name} · {j.position.name}</span>{" "}
                          <span className="text-muted sm pk-sub">{j.part.part_number} × {formatNumber(j.qty)}
                            {j.too_young ? " · skipped: the item is younger than its shutdown age" : j.older_than
                              ? ` · only if older than ${j.older_than.value} ${j.older_than.unit} (${Math.round(j.chance_done * 100)}% likely)` : ""}</span>
                        </>} />
            </li>
          ))}
        </ul>
        <p className="text-muted">{data.rule}</p>
      </ResultDetails>
    </Section>
  );
}
