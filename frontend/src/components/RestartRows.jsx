import { useId } from "react";
import Field from "./ui/Field.jsx";
import { Checkbox, Radio } from "./ui/Controls.jsx";
import { comingVisits, jobKey, moveOf, openJobLabel, visitChoice } from "../restarts.js";
import "./Restarts.css";

// What a restart moves (restarts.js), one row a task or package: its name and where it is, the date
// it had and the one it takes. A package adds its next visits; a task in a package adds which visits
// it's left off and goes on, and the choice when no visit is on time for it. Shared by the close form
// (CloseRestarts.jsx) and the restart dialog (RestartDialog.jsx).
//
//   rows       a preview's `restarted`
//   choices    {task id: "wait" | "visit" | "own_job"}; onChoice(id, value)
export default function RestartRows({ rows, choices = {}, onChoice, label = "What moves" }) {
  return (
    <ul className="rst-list" aria-label={label}>
      {rows.map((r) => <Row key={`${r.kind}:${r.id}`} row={r} choice={choices[r.id]} onChoice={onChoice} />)}
    </ul>
  );
}

function Row({ row, choice, onChoice }) {
  const { from, to, same } = moveOf(row);
  const coming = comingVisits(row);
  const pick = visitChoice(row.visits);
  const varied = new Set(coming.map((v) => v.tasks)).size > 1;
  return (
    <li className="rst-row">
      <div className="cluster justify-between items-baseline">
        <span>
          {row.name}
          {row.subject && <span className="text-muted sm"> · {row.subject.name}</span>}
          {row.how === "done" && <span className="text-muted sm"> · done by this job</span>}
        </span>
        <span className="rst-move">
          {to === "" ? <span className="text-muted">no date yet</span>
            : same ? <>stays <strong>{to}</strong></>
              : <>{from && <><span className="sr-only">from </span><span className="text-muted">{from}</span><span aria-hidden="true"> → </span><span className="sr-only"> to </span></>}<strong>{to}</strong></>}
        </span>
      </div>
      {coming.length > 1 && (
        <p className="text-muted sm m-0">
          {varied ? coming.map((v) => `${v.when}: ${v.tasks || "nothing due"}`).join(" · ") : `Then ${coming.slice(1).map((v) => v.when).join(", ")}`}
        </p>
      )}
      {row.visits && !pick && <p className="text-muted sm m-0">{row.visits.words}</p>}
      {pick && <VisitChoice pick={{ ...pick, value: choice || pick.value }} onPick={(v) => onChoice(row.id, v)} />}
    </li>
  );
}

function VisitChoice({ pick, onPick }) {
  const name = useId();
  return (
    <Field as="fieldset" label={`${pick.label}. When is it done next?`}>
      <div className="stack gap-1">
        {pick.options.map((o) => (
          <Radio key={o.value} name={name} value={o.value} checked={pick.value === o.value} onChange={() => onPick(o.value)} label={o.label} />
        ))}
      </div>
    </Field>
  );
}

// The open jobs of what's restarted, to cancel at the same time: a tick each, none to start with.
export function OpenJobs({ jobs, cancel, onTick }) {
  if (!jobs?.length) return null;
  const ticked = new Set(cancel.map(jobKey));
  return (
    <Field as="fieldset" label={jobs.length === 1 ? "It has an open job already" : "They have open jobs already"}
           help="Left unticked, a job stays open. The restart is kept as the reason.">
      <div className="stack gap-1">
        {jobs.map((o) => (
          <Checkbox key={jobKey(o)} checked={ticked.has(jobKey(o))} onChange={(e) => onTick(o, e.target.checked)} label={openJobLabel(o)} />
        ))}
      </div>
    </Field>
  );
}
