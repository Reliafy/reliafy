import { needText, personText } from "../../approvals.js";
import { dayText } from "../../dates.js";
import Chip from "../ui/Chip.jsx";

const STATES = { done: ["Approved", "success"], now: ["Waiting", "neutral"], rejected: ["Rejected", "danger"], sent_back: ["Sent back", "warning"],
  withdrawn: ["Withdrawn", "neutral"], stopped: ["Not asked", "neutral"] };

// The steps of a request (or of a made-up one, "Try it"), in order: who each
// asks, how many must approve, and how each person stands.
//   steps    from the server ({step, state, since, asks: [{name, need, people, second, …}]})
//   preview  nothing is sent yet: no states, only who would be asked
export default function ApprovalSteps({ steps, preview = false }) {
  return (
    <ol className="appr-steps">
      {steps.map((s) => {
        const [word, tone] = STATES[s.state] || [];
        return (
          <li key={s.step}>
            {!preview && word && (
              <span className="cluster gap-2">
                <Chip tone={tone}>{word}</Chip>
                {s.state === "now" && s.since && <span className="text-muted sm">since {dayText(s.since)}</span>}
              </span>
            )}
            {s.asks.map((a) => (
              <div key={a.name} className="appr-ask">
                <p className="appr-ask-name"><strong>{a.name}</strong>
                  {a.people.length > 1 && <span className="text-muted"> · {needText(a)}</span>}</p>
                {(a.people.length > 1 || a.people[0]?.name !== a.name || a.people[0]?.state !== "asked") && (
                  <ul className="appr-ask-people text-muted sm">
                    {a.people.map((p) => <li key={p.uid}>{personText(p)}</li>)}
                  </ul>
                )}
                {a.second.map((w) => (
                  <p key={w.name} className="text-muted sm m-0">
                    {w.answered_by ? `${w.answered_by} answered for them (${w.name}).`
                      : preview ? `No answer: a reminder after ${a.remind_days} ${a.remind_days === 1 ? "day" : "days"}, then ${w.name} after ${a.remind_days} more.`
                        : w.from ? `No answer by ${dayText(w.from)}: ${w.name} can answer for them.` : ""}
                  </p>
                ))}
              </div>
            ))}
          </li>
        );
      })}
    </ol>
  );
}
