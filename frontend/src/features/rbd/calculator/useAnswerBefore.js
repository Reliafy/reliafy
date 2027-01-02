// The one answer kept from before the diagram was last changed (rbdBefore.js), in this browser tab.
import { useEffect, useMemo, useState } from "react";
import { answerBefore, diagramFacts, keepAnswer, lastAnswer } from "../../../rbdBefore.js";
import { keepTyped, lastTyped } from "../../../typedMemory.js";

const placeOf = (rbdId, view) => (rbdId ? `rbd-before:${rbdId}:${view}` : null);

// ``sig``: the diagram's signature, so its facts are read again only when it changes. ``view``: a repairable
// diagram's availability and its reliability are two answers, each with its own. ``shown``: the answer on
// screen (shownAnswer), null while there is none or it's for the diagram as it was.
// Returns { before, last }: ``before`` the answer to show beside this diagram's own, ``last`` the latest one
// with what has changed since, for a diagram changed and not calculated again.
export function useAnswerBefore({ graph, sig, rbdId, view, shown }) {
  const facts = useMemo(() => diagramFacts(graph), [sig]); // eslint-disable-line react-hooks/exhaustive-deps
  const [held, setHeld] = useState({}); // {view: {place, kept}}
  const place = placeOf(rbdId, view);
  const mine = held[view];
  // A diagram just saved for the first time keeps what it had; another diagram opened here has its own.
  const kept = useMemo(
    () => (mine && (mine.place === place || !mine.place) ? mine.kept : place ? lastTyped(place) : {}),
    [mine, place]
  );
  const said = shown ? JSON.stringify(shown) : null;
  useEffect(() => {
    if (!said) return;
    const next = keepAnswer(kept, facts, JSON.parse(said));
    setHeld((h) => ({ ...h, [view]: { place, kept: next } }));
    if (place) keepTyped(place, next);
  }, [said, facts, place, view]); // eslint-disable-line react-hooks/exhaustive-deps
  return { before: answerBefore(kept, facts), last: lastAnswer(kept, facts) };
}
