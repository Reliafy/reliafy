import Button from "./ui/Button.jsx";
import IconButton from "./ui/IconButton.jsx";
import { CloseIcon } from "./icons.jsx";
import { askChoices, askText } from "../treeAsk.js";
import "./TreeAsk.css";

// The tree's question under a new position that looks like a sibling (treeAsk.js): its words, the
// three answers as small buttons, Redundancy… where more than two are alike (to say how many are
// needed), and × to leave it unanswered. Drawn by TreePane in a gap under the row (`ask`).
//   others [{id, name}]   onAnswer(how)   onMore()   onDismiss()   busy
export default function TreeAsk({ name, others, onAnswer, onMore = null, onDismiss, busy = false }) {
  const text = askText(others);
  return (
    <div className="tp-ask-in" role="group" aria-label={`${name}: ${text}`}>
      <span className="tp-ask-q">{text}</span>
      <span className="tp-ask-btns cluster gap-1-5">
        {askChoices(others.length + 1).map((c) => (
          <Button key={c.how} variant="secondary" size="sm" disabled={busy} onClick={() => onAnswer(c.how)}>{c.label}</Button>
        ))}
        {onMore && others.length > 1 && <Button variant="ghost" size="sm" disabled={busy} onClick={onMore}>Redundancy…</Button>}
      </span>
      <IconButton size="sm" className="tp-ask-x" label="Not now" disabled={busy} onClick={onDismiss}><CloseIcon /></IconButton>
    </div>
  );
}
