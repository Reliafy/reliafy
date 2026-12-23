import { NO_BLOCKS } from "../rbdReadiness.js";
import { ShowMeHow } from "./Walkthrough.jsx";
import EmptyState from "./ui/EmptyState.jsx";

// What a builder tab shows while the diagram has nothing to analyse (#271):
// only Input and Output, or blocks not yet on a path between them. A next
// step, not an error — and the tab doesn't call the API meanwhile. The words
// and the small diagram are RBD-specific; the look is the shared EmptyState.
// ``goal`` finishes "Add blocks between Input and Output to …"; ``note`` is a sentence of the tab's own first.
export default function RbdEmptyState({ gap, goal, note = null, onBuild }) {
  const empty = gap === NO_BLOCKS;
  return (
    <EmptyState
      status
      className="rbd-gap"
      art={(
        <svg viewBox="0 0 220 56">
          <circle cx="16" cy="28" r="9" className="rbd-gap-end" />
          <path d="M27 28 H74" className={empty ? "rbd-gap-wire missing" : "rbd-gap-wire"} />
          <rect x="78" y="10" width="64" height="36" rx="7" className={empty ? "rbd-gap-block missing" : "rbd-gap-block"} />
          <path d="M146 28 H193" className="rbd-gap-wire missing" />
          <circle cx="204" cy="28" r="9" className="rbd-gap-end" />
        </svg>
      )}
      title={empty
        ? `Add blocks between Input and Output to ${goal}`
        : `Connect the blocks from Input to Output to ${goal}`}
      body={empty ? (
        <>
          {note && <>{note} </>}Right-click the canvas to add a component, then drag from Input to it and from it to Output.{" "}
          <ShowMeHow id="rbd">Take the tour, on a sample</ShowMeHow>
        </>
      ) : (
        <>
          {note && <>{note} </>}Drag between the handles — Input to the first block, the last block to Output — or select the
          blocks and press <kbd>C</kbd> to wire them in a row.
        </>
      )}
      actions={onBuild ? [{ id: "rbd-builder", label: "Go to the Builder", onSelect: onBuild }] : []}
    />
  );
}
