// The answer a diagram had before its last change: its number, what it was over, how it was found, and what
// changed. Numbers and settings only, nothing said about which answer is better.
import MethodTag from "../../../components/MethodTag.jsx";
import { AnswerCard } from "./AvailabilityAnswers.jsx";

const overOf = (answer) => [answer.over, answer.range].filter(Boolean).join(" · ");

// The row of an answer card (AnswerCard's ``rows``), or null with nothing before.
export function beforeRow(before, label = "Before") {
  if (!before) return null;
  const { answer, changed } = before;
  return {
    label,
    value: (
      <>
        <span className="cluster inline-flex items-baseline">
          <b>{answer.value}</b>
          <MethodTag method={answer.method} />
          <span className="text-muted sm">{overOf(answer)}</span>
        </span>
        {changed && <div className="text-muted sm">Changed since: {changed}</div>}
      </>
    ),
  };
}

// The same as a key figure of a reliability (rbdKeyFigures' ``before``).
export function beforeFigure(before) {
  if (!before) return null;
  const { answer, changed } = before;
  return { label: `Before${answer.over ? `, ${answer.over}` : ""}`, value: answer.value, hint: changed ? `Changed since: ${changed}` : null };
}

// A diagram changed and not calculated again: the answer it had, still there to read.
export function LastAnswer({ last }) {
  return (
    <AnswerCard
      className="rbd-last-answer"
      rows={[beforeRow(last, "Before the change")]}
      note="Calculate again for the diagram as it is now. This answer stays beside the new one."
    />
  );
}
