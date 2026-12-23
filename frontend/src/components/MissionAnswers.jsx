import { useState } from "react";
import { Link } from "react-router-dom";
import Button from "./ui/Button.jsx";
import Fold from "./ui/Fold.jsx";
import Card, { CardHeader } from "./ui/Card.jsx";
import Chip from "./ui/Chip.jsx";
import { fmt, lengthText, missionHref, pct } from "../explorerMissions.js";
import { assumedLines, assumedShort, boundText, calendarText, chanceOf, lengthLine, missionLength, rangeShort, startLine, takenAsNewText } from "../missionSetup.js";
import { noAgeParts, noAgeWords, readingBoxes } from "../startingReadings.js";
import StartingReadings from "./StartingReadings.jsx";
import CovariateMethod from "./CovariateMethod.jsx";
import { heldSaidBeside } from "../covariateMethod.js";
import { expectedTitle, formatCount, formatExpected } from "../format.js";
import { intervalWords } from "../levels.js";
import { ProLink } from "./ui/ProPrompt.jsx";

// A mission's two answers as plain cards (the Missions tab, 23 Nov 2026): the chance of completing
// the whole phased mission, with its 90% one-sided lower bound, and the part failures to expect
// during it, with a 90% two-sided range. Under them, the picture given (`children`: which part the chance
// comes from), then what it assumed (its calendar, starting state, the plan not counted yet), folded. A block whose covariates change
// by phase says how the change is applied (CovariateMethod, as beside the RBD Calculator's answer). Blocks with no model, or
// only a placeholder, stop both and are named (nothing is worked out on a guess).
//
//   answers   POST …/answers' payload (null: not worked out yet)   busy   error
//   onOpenRbd() to give the blocks their models   onUpgrade (the range is Pro)
//   quiet: a design's from-new figure under its items' own (MissionPane's Built items): written smaller
//   position {id, name}: the mission's; onReadings(text) (can write): readings were entered here, so the caller works it out again

// A mission built from a position's tree is a copy: after a position's model in use changes it says so,
// with Refresh, and its figure isn't called exact until it's refreshed (#987).
export function OutOfDate({ stale, onRefresh = null, busy = false }) {
  if (!stale?.blocks?.length) return null;
  return (
    <Card className="mission-card mission-blocked" role="note" aria-label="Out of date">
      <CardHeader title="Out of date" level={3}
                  subtitle="A position's model in use changed since this mission was built, so its figures are from the models it was built with." />
      <ul className="mission-blocked-list">
        {stale.blocks.map((b) => <li key={b.id}><b>{b.label}</b> now uses {b.now}; this mission still uses {b.was}.</li>)}
      </ul>
      {stale.added?.length > 0 && <p className="text-muted sm wrap-anywhere m-0">Added since, and not drawn in this mission: {stale.added.join(", ")}.</p>}
      {onRefresh && <button type="button" className="secondary sm" onClick={onRefresh} disabled={busy}>{busy ? "Refreshing…" : "Refresh"}</button>}
    </Card>
  );
}

// As today: each block's age and where it came from (its counter, its fitting date, 24 h a day with no
// counter), or why it starts new. Open when a block starts new, so the reason is seen. `onEnter`: opens
// Enter readings.
export function StartingAges({ answers, onEnter = null }) {
  const rows = answers?.setup?.from === "today" ? answers.start_ages || [] : [];
  if (!rows.length) return null;
  const fresh = rows.filter((r) => r.age == null).length;
  return (
    <Fold className="mission-plan" defaultOpen={fresh > 0}
          title={`Starting ages (${rows.length} block${rows.length === 1 ? "" : "s"}${fresh ? `, ${fresh} with no age to read` : ""})`}>
      <ul>
        {rows.map((r) => (
          <li key={r.block}>
            <b>{r.label}</b>: {r.age == null ? <>starts new, because {r.reason}.</> : r.renewed ? <>starts new, renewed before the mission (a what-if; {fmt(r.age)} {r.unit} today).</> : <>{fmt(r.age)} {r.unit}{r.note ? `, ${r.note}` : ""}
              {/* A life on two clocks: its starts now as well, from its starts counter. */}
              {r.count ? `; and ${fmt(r.count.value)} ${r.count.unit}${r.count.note ? `, ${r.count.note}` : ""}` : ""}.</>}
          </li>
        ))}
      </ul>
      {onEnter && <div className="actions"><Button variant="secondary" size="sm" onClick={onEnter}>Enter readings…</Button></div>}
    </Fold>
  );
}

export default function MissionAnswers({ answers, busy = false, error = null, onOpenRbd = null, onRefresh = null, refreshing = false, builtCopies = null, waiting = "phases", onReadings = null, position = null, quiet = false, children = null }) {
  const [entering, setEntering] = useState(false);
  if (error) return <p className="field-error" role="alert">{error}</p>;
  // Changed and not saved: the answers worked out before the change aren't shown, and it says so
  // plainly, so an old one-phase figure is never read as final.
  if (!answers) {
    return busy ? <p className="text-muted sm mission-wait wrap-anywhere" role="status">Working out the answers…</p> : (
      <p className="text-muted sm mission-wait wrap-anywhere" role="status">
        {waiting === "starting"
          ? <><Chip tone="warning">Not yet worked out with your Starting state</Chip> Calculate to work it out (nothing is saved).</>
          : <><Chip tone="warning">Not yet worked out with your phases</Chip> Save to work its answers out with your changes.</>}
      </p>
    );
  }
  if (answers.blocked?.length) {
    return (
      <>
      <OutOfDate stale={answers.out_of_date} onRefresh={onRefresh} busy={refreshing} />
      <Card className="mission-card mission-blocked" role="note" aria-label="Blocks with no model">
        <CardHeader title="No answers yet" level={3}
                    subtitle={`${answers.blocked.length === 1 ? "This block has" : "These blocks have"} no model, or only a placeholder, so nothing is worked out on a guess.`} />
        <ul className="mission-blocked-list">
          {answers.blocked.map((b) => <li key={b.id}><b>{b.label}</b>: {b.why}</li>)}
        </ul>
        {onOpenRbd && <button type="button" className="secondary sm" onClick={onOpenRbd}>Open its RBD to give them models</button>}
      </Card>
      </>
    );
  }
  const { chance, failures, unit, length } = answers;
  const lb = chance?.lower_bound;
  // As today with parts whose age can't be read: said over the figure, which counts them as new.
  const noAge = noAgeParts(answers);
  const design = builtCopies != null;
  const enter = onReadings && !design && !entering && readingBoxes(answers.start_ages).length > 0 ? () => setEntering(true) : null;
  return (
    <div className={"mission-answers" + (quiet ? " is-quiet" : "")} aria-busy={busy || undefined}>
      <OutOfDate stale={answers.out_of_date} onRefresh={onRefresh} busy={refreshing} />
      <div className="mission-cards">
        <Card className="mission-card">
          <CardHeader title="Chance of completing" level={3} subtitle={chance?.value != null ? lengthLine(answers.clock, length, unit) : "Waiting for the values the phases need."} />
          {chance?.value != null && noAge.length > 0 && (
            <div className="cluster"><Chip tone="warning">{noAgeWords(noAge.length, answers.start_ages.length)}</Chip></div>
          )}
          {chance?.value != null && (
            <p className="mission-figure">
              <b>{pct(chance.value)}</b>
              <span className="text-muted sm">{chanceOf(answers.clock)}{lb ? `. ${boundText(chance)}` : ""}</span>
            </p>
          )}
          {/* As today with no age to read (a product's design has no items): said beside the figure (#990). */}
          {chance?.value != null && answers.setup?.from === "today" && answers.setup?.no_ages && (
            quiet ? <p className="text-muted sm m-0">A design has no ages: this is one just built. Its items&apos; own figures are above.</p>
            : <p className="text-muted sm wrap-anywhere m-0">No block has an age to read ({design ? "a product's design has no items" : "nothing fitted has a date or counter, and no counter above it has a reading"}), so this is the from-new figure. {takenAsNewText(answers)}{" "}
              {builtCopies?.length
                ? <>Each built item has its own figure, from its own ages: {builtCopies.map((r, i) => (
                    <span key={r.rbd_id}>{i ? ", " : ""}<Link to={missionHref({ top: r.top_position_id, position: r.position_id, rbdId: r.rbd_id })}>{r.serial || r.name}</Link></span>
                  ))}.</>
                : design ? "Build an item for one from its ages." : null}</p>
          )}
          {/* Some blocks had no age to read (nothing fitted, no counter): named beside the figure. */}
          {chance?.value != null && !answers.setup?.no_ages && takenAsNewText(answers) && (
            <p className="text-muted sm wrap-anywhere m-0" role="note">{takenAsNewText(answers)}</p>
          )}
          {enter && noAge.length > 0 && (
            <div className="actions"><Button variant="secondary" size="sm" onClick={enter}>Enter readings…</Button></div>
          )}
          {!lb && chance?.value != null && <div className="cluster"><Chip tone="neutral">No bound</Chip></div>}
          {chance?.method === "out_of_date" && <Chip tone="warning" title="From the models it was built with: Refresh to use the models in use now">Out of date</Chip>}
          {/* How each block's changing covariate is applied across the phases, and what is held (the RBD
              Calculator's lines): proportional hazards and cumulative wear give different answers. */}
          {chance?.value != null && <CovariateMethod schedules={answers.covariate_schedules} as="p" className="mission-method" />}
        </Card>
        <Card className="mission-card">
          <CardHeader title="Failures to expect" level={3} subtitle={failures?.expected != null ? lengthLine(answers.clock, length, unit) : failures?.note || ""} />
          {failures?.expected != null && (
            <p className="mission-figure">
              <b title={expectedTitle(failures.expected)}>{formatExpected(failures.expected)}</b>
              <span className="text-muted sm">
                part failures, each replaced like new{failures.range ? `. ${rangeShort(failures.range)}` : ""}
              </span>
            </p>
          )}
          {failures?.expected != null && <p className="text-muted sm m-0">Every part&apos;s failures are counted, whether or not they stop the mission.</p>}
          {failures?.method === "simulated" && <Chip tone="warning" title={`${formatCount(failures.range?.runs || 0)} simulated missions, seeded`}>Simulated</Chip>}
          {failures?.pro && failures?.expected != null && (
            <p className="text-muted sm wrap-anywhere m-0">The {intervalWords("range")} comes from simulated missions, which is Pro: it adds the range of outcomes. <ProLink /></p>
          )}
          {failures?.pro && failures?.expected == null && (
            <p className="text-muted sm wrap-anywhere m-0">{failures.note} <ProLink /></p>
          )}
        </Card>
      </div>
      {chance?.value != null && children}
      {entering && (
        <StartingReadings ages={answers.start_ages} whole={position} onCancel={() => setEntering(false)}
                          onSaved={(text, all) => { if (all) setEntering(false); onReadings?.(text); }} />
      )}
      {!(design && answers.setup?.no_ages) && <StartingAges answers={answers} onEnter={enter} />}
      <Fold className="mission-plan" title="How it's worked out" summary={assumedShort(answers)}>
      <ul className="mission-assumed text-muted sm" aria-label="What it assumed">
        <li>
          {answers.clock?.kind === "calendar" ? `Calendar time: ${answers.clock.words}` : `Operating time: ${answers.clock ? missionLength(answers.clock) : lengthText(length, unit)}, no calendar needed`}
          {` in ${answers.phases} phase${answers.phases === 1 ? "" : "s"}`}{answers.calendar ? ` · ${calendarText(answers.calendar)}` : ""}.
        </li>
        <li>{startLine(answers)}</li>
        {!lb && chance?.value != null && chance.bound_note && <li>{chance.bound_note}</li>}
        {assumedLines(answers).filter((a) => !heldSaidBeside(a, answers.covariate_schedules)).map((a) => <li key={a}>{a}</li>)}
      </ul>
      </Fold>
      {answers.plan?.length > 0 && (
        <Fold className="mission-plan" title={`The current maintenance plan on its positions (${answers.plan.length}, read only)`}>
          <ul>{answers.plan.map((p, i) => <li key={`${p.position}-${p.task}-${i}`}>{p.position}: {p.task}{p.every ? `, ${p.every}` : ""}</li>)}</ul>
        </Fold>
      )}
    </div>
  );
}
