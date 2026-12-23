import { useId, useState } from "react";
import useShowAnswer from "../useShowAnswer.js";
import { openGuide } from "./HelpButton.jsx";

// "What do these mean?" beside a panel of figures: opens a short list of what each one is, in the
// panel (figureMeanings.js), and a link to the guide's section for the rest.
//   const meanings = useMeanings();
//   <Panel aside={<MeaningsButton state={meanings} />}>{meanings.open && <Meanings state={meanings} terms={...} guide="..." anchor="..." />}</Panel>
export function useMeanings() {
  const id = useId();
  const [open, setOpen] = useState(false);
  return { id, open, toggle: () => setOpen((o) => !o) };
}

export function MeaningsButton({ state, children = "What do these mean?" }) {
  return (
    <button type="button" className="link life-help" aria-expanded={state.open} aria-controls={state.open ? state.id : undefined}
            onClick={state.toggle}>
      {state.open ? "Hide what these mean" : children}
    </button>
  );
}

export function Meanings({ state, terms, guide, anchor }) {
  const ref = useShowAnswer(state.open); // the side panel scrolls inside itself
  return (
    <div id={state.id} className="figure-meanings stack" ref={ref}>
      <dl className="stack m-0">
        {terms.map(([term, text]) => <div key={term}><dt>{term}</dt><dd className="text-muted">{text}</dd></div>)}
      </dl>
      <button type="button" className="link quiet sm" onClick={() => openGuide(guide, anchor)}>Read the guide</button>
    </div>
  );
}
