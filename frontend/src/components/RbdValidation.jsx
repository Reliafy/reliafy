// Shared RBD validation feedback, used on both the Builder and Calculator tabs.
import { NO_BLOCKS, modelsToAdd } from "../rbdReadiness.js";
import Fold from "./ui/Fold.jsx";
import "./RbdValidation.css";
import { allNeededFor, foldWarnings } from "../rbdWarnings.js";
import { voteFixFor } from "../rbdVotes.js";
import { repeatFixFor } from "../rbdRepeats.js";
import Button from "./ui/Button.jsx";

// A structural signature of the diagram (ignoring node positions): rbdSignature.js.
export { graphSignature } from "../rbdSignature.js";

// The words (and icon) for "nothing to check" (#271), shared by the panel and
// the Builder's Validate button so they never disagree: no blocks yet ("+",
// add some), or blocks with no path from Input to Output.
export function emptyStatus(validation) {
  return validation?.empty === NO_BLOCKS
    ? { icon: "+", text: "Nothing to check yet" }
    : { icon: "!", text: "Not connected yet" };
}

// "Make it 1 of 2" beside a warning that a voting node needs all of its inputs: the same
// fix the node and its dialog offer, wherever the warning shows (the Calculator too). ``onFix(id,
// n)`` is the builder's; without it, or for any other warning, nothing.
export function VoteFix({ message, voteNodes, onFix }) {
  const fix = onFix ? voteFixFor(message, voteNodes) : null;
  if (!fix) return null;
  return (
    <Button variant="secondary" size="sm" className="rbd-vote-fix" onClick={() => onFix(fix.id, 1)}>
      Make it 1 of {fix.inputs}
    </Button>
  );
}

// "Make it a Repeat block" beside a warning that two like blocks on parallel paths may be one part
// drawn twice: the second becomes a repeat of the first. "They're separate units" answers the
// question the other way: the pair is two real units and isn't asked about again.
// ``onFix(originalId, copyId)`` and ``onSeparate(originalId, copyId)`` are the builder's; without
// them, or for any other warning, nothing.
export function RepeatFix({ message, copies, onFix, onSeparate = null }) {
  const fix = onFix || onSeparate ? repeatFixFor(message, copies) : null;
  if (!fix) return null;
  const [first, second] = [fix.labels?.[0] || "the first", fix.labels?.[1] || "The second block"];
  return (
    <>
      {onFix && (
        <Button variant="secondary" size="sm" className="rbd-vote-fix" onClick={() => onFix(fix.ids[0], fix.ids[1])}
                title={`${second} becomes the same unit as ${first}`}>
          Make it a Repeat block
        </Button>
      )}
      {onSeparate && (
        <Button variant="ghost" size="sm" className="rbd-vote-fix" onClick={() => onSeparate(fix.ids[0], fix.ids[1])}
                title={`${second} and ${first} stay two units, each failing on its own`}>
          They're separate units
        </Button>
      )}
    </>
  );
}

// "Both needed" ("All needed" for a run) beside a like-blocks-in-series hint: the blocks really are
// all needed, so the check stops asking. ``onAllNeeded(ids)`` is the builder's; without it, or for
// any other warning, nothing.
export function AllNeededFix({ message, runs, onAllNeeded }) {
  const run = onAllNeeded ? allNeededFor(message, runs) : null;
  if (!run) return null;
  return (
    <Button variant="ghost" size="sm" className="rbd-vote-fix" onClick={() => onAllNeeded(run.ids)}
            title="They stay in series, each needed for the system to work, and this isn't asked again">
      {run.ids.length === 2 ? "Both needed" : "All needed"}
    </Button>
  );
}

// A result's warnings: each on its own line, the "like blocks in series" hints
// folded into one line that opens to the list when there are several
// (rbdWarnings.js), so they never bury the answer.
function Warnings({ validation, onFixVote = null, onMakeRepeat = null, onSeparate = null, onAllNeeded = null }) {
  const { plain, hints, summary } = foldWarnings(validation);
  if (!plain.length && !hints.length) return null;
  const list = (items) => (
    <ul className="rbd-check-list rbd-check-warn">
      {items.map((w, i) => (
        <li key={i}>⚠ {w} <VoteFix message={w} voteNodes={validation.vote_nodes} onFix={onFixVote} />
          <RepeatFix message={w} copies={validation.parallel_copies} onFix={onMakeRepeat} onSeparate={onSeparate} />
          <AllNeededFix message={w} runs={validation.series_runs} onAllNeeded={onAllNeeded} /></li>
      ))}
    </ul>
  );
  return (
    <>
      {plain.length > 0 && list(plain)}
      {hints.length > 0 && (
        <Fold className="rbd-check-fold rbd-check-warn" title={`⚠ ${summary}`}>
          {list(hints)}
        </Fold>
      )}
    </>
  );
}

// Blocks on no life model (the check's ``needs_model``: [{id, label}]): the system isn't worked out
// until each has one, and no life is invented in its place. Each name opens the block's model
// (``onOpenBlock(id)``) where the page can; otherwise it's plain text.
export function NeedsModels({ blocks, onOpenBlock = null }) {
  if (!blocks?.length) return null;
  const one = blocks.length === 1;
  return (
    <div className="rbd-needs-models">
      <p>{one ? "This block needs" : "These blocks need"} a life model before the system can be worked out:</p>
      <ul className="rbd-check-list">
        {blocks.map((b) => (
          <li key={b.id}>
            {onOpenBlock ? (
              <button type="button" className="link" onClick={() => onOpenBlock(b.id)}
                title={`Give ${b.label} a life model`}>
                {b.label}: add a model
              </button>
            ) : b.label}
          </li>
        ))}
      </ul>
      <p className="rbd-check-note">
        A block that never fails (a frame, a pipe) can be marked Working under Status instead.
      </p>
    </div>
  );
}

// Blocks whose model counts in another kind of unit from the diagram's (cycles in hours), counted by
// no phase and with no usage rate (the check's ``needs_rate``: [{id, label, from, to}], #904): nothing
// is worked out from them yet. Usage counts are phase behaviour (Derryn, 1 Dec 2026), so the phases'
// counts come first and the block's rate is the fallback. Each name opens the block where the page can.
export function NeedsRates({ blocks, onOpenBlock = null }) {
  if (!blocks?.length) return null;
  const per = (b) => (b.to || "").replace(/s$/, "") || "unit";
  return (
    <div className="rbd-needs-models">
      <p>{blocks.length === 1 ? "This block's model counts" : "These blocks' models count"} in another unit from the
        diagram's, so no number is worked out yet. Count {blocks.length === 1 ? `its ${blocks[0].from}` : "them"} on a
        mission's phases (Phases: a box for each measure):</p>
      <ul className="rbd-check-list">
        {blocks.map((b) => (
          <li key={b.id}>
            {onOpenBlock ? (
              <button type="button" className="link" onClick={() => onOpenBlock(b.id)}
                title={`Open ${b.label}: as a fallback for answers over time, give how many ${b.from} it uses per ${per(b)}`}>
                {b.label} ({b.from})
              </button>
            ) : `${b.label} (${b.from})`}
          </li>
        ))}
      </ul>
      <p className="rbd-check-note">As a fallback for answers over time, open the block and give its usage rate
        ({blocks[0].from} per {per(blocks[0])}), or give it a model in {blocks[0].to}.</p>
    </div>
  );
}

// Renders the outcome of a validate call: a green pass, a neutral pass that
// carries amber warnings (never green), or a red panel that explains what
// makes the RBD invalid, and notes which nodes are simulated.
// ``stale`` means the diagram has changed since this result was produced.
export default function ValidationPanel({ validation, stale, onOpenBlock = null, onFixVote = null, onMakeRepeat = null,
                                          onSeparate = null, onAllNeeded = null }) {
  if (!validation) return null;

  if (stale) {
    return (
      <div className="rbd-check rbd-check-bad">
        <span className="rbd-check-icon">⟳</span>
        <div>
          <strong>The diagram has changed since the last check.</strong>
          <p className="rbd-check-note">Validate again to refresh the result.</p>
        </div>
      </div>
    );
  }

  // Nothing to check yet (#271): only Input and Output, or no block on a
  // path between them. A next step, not an error.
  if (validation.empty) {
    const { icon, text } = emptyStatus(validation);
    return (
      <div className="rbd-check rbd-check-todo">
        <span className="rbd-check-icon">{icon}</span>
        <div>
          <strong>{text}.</strong>
          <p className="rbd-check-note">{validation.errors?.[0]}</p>
        </div>
      </div>
    );
  }

  const {
    valid,
    analytic,
    errors,
    warnings,
    non_analytic_nodes: nonAnalytic,
  } = validation;
  const nonAnalyticList = Object.entries(nonAnalytic || {});
  const hasWarnings = !!warnings && warnings.length > 0;
  const okClass = "rbd-check " + (hasWarnings ? "rbd-check-caveat" : "rbd-check-ok");
  // The pass is a ✓ either way; with warnings the box is neutral and the
  // warnings below it are amber, so a success never reads as a warning.
  const okIcon = "✓";

  // "exact", "numerical (no simulation)" or "simulated": a route in words (#313:
// the method is said in a sentence, not a badge per figure).
const ROUTE_WORDS = { exact: "exact", numerical: "numerical", simulated: "simulated", refused: "simulated" };
function routesSentence(routes) {
  const parts = [
    ["Long-run figures", routes.long_run?.route],
    ["availability over time", routes.over_time?.route],
    ["expected failures and downtime", routes.window?.route],
  ].filter(([, r]) => r);
  return parts.map(([what, r]) => `${what} ${ROUTE_WORDS[r] || r}`).join("; ") + ".";
}

// A repairable diagram (#154): how each availability figure is computed.
  const routes = validation.availability_routes;
  if (valid && routes) {
    const overTime = routes.over_time?.route;
    const exactOverTime = overTime === "exact" || overTime === "numerical";
    return (
      <div className={okClass}>
        <span className="rbd-check-icon">{okIcon}</span>
        <div>
          <strong>
            {exactOverTime
              ? "Valid — availability computed with no simulation."
              : "Valid — availability over time needs the simulation."}
          </strong>
          <p className="rbd-check-note">
            {routesSentence(routes)}{" "}
            {exactOverTime
              ? "The simulation adds the spread of outcomes (distributions, criticality)."
              : routes.over_time?.reason || ""}
          </p>
          <Warnings validation={validation} onFixVote={onFixVote} onMakeRepeat={onMakeRepeat} onSeparate={onSeparate} onAllNeeded={onAllNeeded} />
        </div>
      </div>
    );
  }

  // A valid diagram is always calculable. Closed-form when every node is
  // analytic; otherwise the standby / load-sharing nodes are simulated, which
  // is worth saying but is not a problem.
  if (valid) {
    return (
      <div className={okClass}>
        <span className="rbd-check-icon">{okIcon}</span>
        <div>
          <strong>
            {analytic ? "Valid and analytically solvable." : "Valid — estimated by simulation."}
          </strong>
          {nonAnalyticList.length > 0 && (
            <p className="rbd-check-note">
              These nodes have no closed-form solution, so the system curve is
              estimated by simulation:{" "}
              {nonAnalyticList.map(([label, type]) => `${label} (${type})`).join(", ")}.
            </p>
          )}
          <Warnings validation={validation} onFixVote={onFixVote} onMakeRepeat={onMakeRepeat} onSeparate={onSeparate} onAllNeeded={onAllNeeded} />
        </div>
      </div>
    );
  }

  // The blocks on no life model are listed once, with links (their sentence is errors[0]); the blocks
  // needing a usage rate likewise (their sentence is the last error).
  const needs = validation.needs_model || [];
  const rates = validation.needs_rate || [];
  const toAdd = modelsToAdd(validation) > 0;
  const others = (needs.length ? (errors || []).slice(1) : errors || []).slice(0, rates.length ? -1 : undefined);
  return (
    <div className={"rbd-check " + (toAdd ? "rbd-check-todo" : "rbd-check-bad")}>
      <span className="rbd-check-icon">{toAdd ? "+" : "✕"}</span>
      <div>
        {!valid && (
          <>
            <strong>
              {toAdd
                ? "Not calculated yet: some blocks have no life model."
                : rates.length && !needs.length && others.length === 0
                  ? "Not calculated yet: a model counts in another unit."
                  : "This isn’t a valid reliability block diagram yet."}
            </strong>
            <NeedsModels blocks={needs} onOpenBlock={onOpenBlock} />
            <NeedsRates blocks={rates} onOpenBlock={onOpenBlock} />
            {others.length > 0 && (
              <ul className="rbd-check-list">
                {others.map((e, i) => (
                  <li key={i}>{e}</li>
                ))}
              </ul>
            )}
          </>
        )}
        <Warnings validation={validation} onFixVote={onFixVote} onMakeRepeat={onMakeRepeat} onSeparate={onSeparate} onAllNeeded={onAllNeeded} />
      </div>
    </div>
  );
}
