import { isNumeric } from "../datasetGuess.js";
import { useEffect, useRef } from "react";
import Select from "./Select.jsx";
import { ResultDetails } from "./ui/ResultSummary.jsx";
import StatusMeanings from "./StatusMeanings.jsx";
import { COMMON_UNITS } from "./Units.jsx";
import { flagHeaderMeaning, unitAfter } from "../datasetGuess.js";
import {
  UNITLESS, codeReading, countProblem, isUnitless, issueRow, lateEntryWords, setMappingField, statusCodesOnly, unitColumnWords,
} from "../lifeData.js";
import { TVC_STATUS } from "./TvcColumns.jsx";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import { roleLetter, roleName, rolePlainName } from "../roleNames.js";
import Button from "./ui/Button.jsx";

// The Data step's selectors, one per SurPyval input, each led by its plain name with SurPyval's
// letter after it (roleNames.js) and a few words of help, for every flow that maps columns:
// non-repairable life, repairable, accelerated life, condition and life (both tables) and
// degradation. ``kind`` (roleNames.js) says what the rows hold, so x is called what it is.
//
//   Item (i)                     [column]
//   Time to failure (x)          [column]                              unit [hours]
//       where that's blank, a range: Last seen working (xl) [column]  Found failed (xr) [column]
//   Reading (m)                  [column]                              unit [mm]
//   Failed or still running (c)  [column]  0 = failed, 1 = running   [ ] my column uses 1 = failed
//   How many units (n)           [column]
//   Observed from (tl)           [column]  late entry
//   Observed up to (tr)          [column]
//   Failure mode                 [column]
//   Second clock                 [column]                              unit [cycles]
//
// ``rows``: which rows a flow shows, in order (LIFE_ROWS by default); a fit
// that doesn't take an input never shows its row. ``range``: x's range
// (xl to xr) inside the x row. ``keys``: the mapping field behind a row where
// a flow names it differently ({ i: "id", x: "age", m: "value", e: "mode" }).
// ``words``: a flow's own plain words for a row; ``none``: its "— none —".
// x and the range are read per row: x filled is an exact value, x blank its
// range (only a range, with no x, is inspection data). ``issues`` / ``notes``:
// [{ col, text, row?, action? }], each shown by the row it concerns (``row``, or
// lifeData.issueRow); ``action`` ({ label, onClick }) is a small button after it. ``asides``: { row: [node] }, a question to answer
// there; ``warning``: a node shown loud on the x row. ``facts`` (column →
// dtype, values…) lets c show its codes and how words were read
// (``meanings``: false where the fit takes 0/1 codes only; ``invertible``:
// false where it can't flip a 1 = failed column). ``lifeRules``: false for a
// flow whose mapping isn't a life mapping (lifeData's rules don't apply).
// ``timeVarying`` ("intervals" | "timeline", #60): an item column and each
// row's times take x's place, with no count or late entry. ``more``: rows
// folded under "More columns" after ``rows`` (the less common roles); the fold
// opens by itself while any of them has a column or a note. ``foldRange``: false where the range
// always shows; otherwise it's a line on the x row, opened by itself while it's in use, while x has
// no column in a file that has numbers, and while some rows of x are blank (a range can stand in for those). ``x2Unit`` /
// ``onX2UnitChange``: the second clock's unit, typed beside its column.
export const LIFE_ROWS = ["x", "c", "n", "tl", "tr", "e"];

const WORDS = {
  i: "which item each row belongs to",
  m: "the measured value",
  c: "how each row ended",
  n: "each row stands for",
  tl: "late entry: watched only from this value",
  tr: "watched only up to this value",
  e: "optional, competing risks",
  s: "optional: the state the unit was in during this row",
  x2: "optional: a second measure of use, e.g. starts, cycles, landings, shots, km",
};
// x, by what the rows hold.
const X_WORDS = {
  life: "or the time so far, if it's still running. Hours, cycles, km or any other measure of use",
  events: "counted from new, in hours, cycles, km or any other measure of use",
  items: "hours, cycles, km or any other measure of use",
  readings: "hours, cycles, days or any other measure of use",
  value: "or the value it survived, if it didn't fail",
};
// What the "More columns" fold holds, in a few words.
const MORE_WORDS = { tl: "late entry" };

export default function ColumnMapper({
  columns, mapping, onChange, unit, onUnitChange, facts = {}, timeVarying = null, failureMode = false,
  issues = [], notes = [], asides = {}, warning = null,
  rows = null, range = true, keys = {}, words = {}, none = {}, meanings: showMeanings = true,
  mUnit, onMUnitChange, codeWords = "0 = failed, 1 = running", invertible = true, lifeRules = null,
  more = [], foldRange = true, x2Unit = "", onX2UnitChange = null, kind = "life",
}) {
  const shown = rows || (failureMode ? LIFE_ROWS : LIFE_ROWS.filter((r) => r !== "e"));
  // The fold opens by itself while one of its rows is in use or has a note (never hides a role in use).
  const lifeRows = lifeRules ?? !Object.keys(keys).length;
  const moreInUse = more.some((r) => mapping[keys[r] || r])
    || [...issues, ...notes].some((x) => more.includes(x.row || (lifeRows ? issueRow(x, mapping) : "x")));
  const names = timeVarying || kind;
  const k = (role) => keys[role] || role;
  const val = (role) => mapping[k(role)] || "";
  const options = (label) => [{ value: "", label }, ...columns];
  const hasRange = range && !!(val("xl") || val("xr"));
  // The life rules (status meanings guessed, issueRow) unless a flow says otherwise.
  const lifeKeys = lifeRules ?? !Object.keys(keys).length;

  // A column picked and refused: the note under its row comes into view (on a phone it can sit
  // behind the dialog's footer). Only after a pick, never while the form is being read or typed in.
  const rootRef = useRef(null);
  const pickedRow = useRef(null);
  useEffect(() => {
    const row = pickedRow.current;
    pickedRow.current = null;
    if (row) rootRef.current?.querySelector(`[data-xcn-row="${row}"] .xcn-issue:not(.xcn-note)`)?.scrollIntoView?.({ block: "nearest" });
  }, [mapping]);

  const setField = (role, value) => {
    const field = k(role);
    pickedRow.current = role === "xl" || role === "xr" || timeVarying && role === "i" ? "x" : role;
    // Life mappings: status meanings guessed afresh, no groups without modes (lifeData).
    const next = lifeKeys ? setMappingField(mapping, field, value, facts) : { ...mapping, [field]: value };
    // A unit guessed from the old value column follows the new one.
    const first = role === "x" || (role === "xl" && !val("x"));
    const moved = first ? unitAfter(unit, val(role), value) : unit;
    if (onUnitChange && moved !== unit) onUnitChange(moved);
    onChange(next);
  };

  // A count holds whole numbers (#434): a column of text or decimals is
  // shown, but can't be picked, with the reason beside it.
  const countOptions = (label) => [
    { value: "", label },
    ...columns.map((col) => {
      const why = countProblem(facts[col]);
      return why ? { value: col, label: col, hint: why === "text" ? "text" : "has decimals", disabled: col !== val("n") } : col;
    }),
  ];

  const named = (role) => roleName(role, names);
  const pick = (role, noneLabel) => (
    <Select value={val(role)} onChange={(v) => setField(role, v)} ariaLabel={named(role)}
            className="xcn-pick" options={role === "n" && facts[columns[0]] ? countOptions(noneLabel) : options(noneLabel)} />
  );

  // What a row says beneath it: problems (stop the fit), notes, questions.
  const rowOf = (x) => x.row || (lifeKeys ? issueRow(x, mapping) : "x");
  const below = (row) => {
    const out = [];
    for (const i of issues.filter((x) => rowOf(x) === row)) {
      out.push(
        <p key={`i${i.text}`} className="xcn-issue" role="status">
          {i.text}
          {i.action && <Button variant="secondary" size="sm" className="xcn-issue-action" onClick={i.action.onClick}>{i.action.label}</Button>}
        </p>
      );
    }
    for (const n of notes.filter((x) => rowOf(x) === row)) {
      out.push(
        <p key={`n${n.text}`} className="xcn-issue xcn-note" role="status">
          {n.text}
          {n.action && <Button variant="secondary" size="sm" className="xcn-issue-action" onClick={n.action.onClick}>{n.action.label}</Button>}
        </p>
      );
    }
    for (const a of asides[row] || []) out.push(a);
    return out.length ? <div className="xcn-below" data-xcn-row={row}>{out}</div> : null;
  };

  const unitBox = (value, onSet, id, aria, placeholder) => onSet && (
    <Field label="Unit" className="xcn-end">
      <div className="xcn-inline cluster">
        <TextInput list={id} aria-label={aria}
                   value={isUnitless(value) ? "" : value || ""} disabled={isUnitless(value)}
                   placeholder={isUnitless(value) ? "No unit" : placeholder}
                   onChange={(e) => onSet(e.target.value)} />
        <datalist id={id}>{COMMON_UNITS.map((u) => <option value={u} key={u} />)}</datalist>
        <Checkbox className="ds-unitless" checked={isUnitless(value)} onChange={(e) => onSet(e.target.checked ? UNITLESS : "")}
                  label="no unit" />
      </div>
    </Field>
  );
  const xUnit = unitBox(unit, onUnitChange, "xcn-units", "Unit of the values", "hours, cycles, km…");
  // A column of per-row units (hrs / days), guessed or picked from a question.
  const perRow = !timeVarying && mapping.u ? unitColumnWords(mapping, facts, unit) : null;

  // The plain name first, then its letter, quieter (the letter is what the API and an analyst use).
  const label = (role) => (
    <>{rolePlainName(role, names)}{roleLetter(role) && <> <code className="xcn-letter text-muted">({roleLetter(role)})</code></>}</>
  );
  const key = (role, text) => (
    <span className="xcn-key">
      <span className="xcn-name">{label(role)}</span>
      {text && <span className="text-muted sm">{text}</span>}
    </span>
  );
  const say = (role) => words[role] ?? (role === "x" ? X_WORDS[kind] ?? X_WORDS.life : WORDS[role]);

  // c: 0 = failed, 1 = still running, with the flip for a 1 = failed column.
  const cCol = val("c");
  const codesOnly = cCol && statusCodesOnly(facts[cCol]?.values);
  const codes = () => {
    // Read from the failure modes (blank = still running, as the selector says): there are no codes to explain.
    if (!cCol && val("e")) return null;
    if (!cCol || !codesOnly || !invertible) {
      return cCol && showMeanings && !codesOnly ? null : <span className="text-muted sm">{codeWords}</span>;
    }
    // The reading in effect, with each code's rows (so a flipped column shows
    // in the counts), and a nudge when the header doesn't say which way round.
    // With a count column, each code's units (its total of the count), not just its rows.
    const read = codeReading(facts[cCol]?.values, !!mapping.c_invert,
      mapping.n && !facts[cCol]?.blanks ? facts[cCol]?.totals?.[mapping.n] : null);
    const unsure = flagHeaderMeaning(cCol) === null;
    return (
      <>
        <span className="text-muted sm" role="status">
          {read || (mapping.c_invert ? "1 = failed, 0 = running" : codeWords)}
          {unsure && <> · “{cCol}” doesn&apos;t say which way round: check the counts</>}
        </span>
        <Checkbox className="xcn-tick" checked={!!mapping.c_invert}
                  onChange={(e) => onChange({ ...mapping, c_invert: e.target.checked, c_map: null }, { meanings: true })}
                  label="my column uses 1 = failed" />
      </>
    );
  };
  // A status column of words: how each was read, one short line.
  const meanings = () => {
    if (!cCol || codesOnly || !showMeanings || !facts[cCol]) return null;
    return (
      <div className="xcn-sub">
        <span className="text-muted sm">How each value is read:</span>
        <StatusMeanings compact column={cCol} values={facts[cCol]?.values} blanks={facts[cCol]?.blanks || 0}
                        mapping={mapping} onChange={(m) => onChange(m, { meanings: true })}
                        found={range && (names === "life" || names === "value")} />
      </div>
    );
  };

  if (timeVarying) {
    // Covariates that change over time (#60): the item, each row's times, the status.
    return (
      <div className="xcn" ref={rootRef}>
        <div className="xcn-row">
          {key("i", "the pump, motor or unit each row belongs to")}
          <div className="xcn-fields">{pick("i", "— pick a column —")}{xUnit}</div>
          {below("x")}
        </div>
        <div className="xcn-row">
          {timeVarying === "intervals" ? (
            <>
              {key("xl", "and where it ends")}
              <div className="xcn-fields">
                {pick("xl", "— pick a column —")}
                <Field label={label("xr")}>{pick("xr", "— pick a column —")}</Field>
              </div>
            </>
          ) : (
            <>
              {key("x", "each row")}
              <div className="xcn-fields">{pick("x", "— pick a column —")}</div>
            </>
          )}
        </div>
        <div className="xcn-row">
          {key("c", TVC_STATUS[timeVarying])}
          <div className="xcn-fields">{pick("c", "— none: every item failed —")}{codes()}</div>
          {meanings()}
          {below("c")}
        </div>
      </div>
    );
  }

  // The range: two more columns, read on the rows where x is blank. Most files have none.
  // A repairable fit takes each failure's own time, so no range is suggested there.
  // With no time column yet it's opened only when the file has numbers: a list of dates has none to give.
  const numbers = columns.some((c) => isNumeric(facts[c]?.dtype));
  const rangeOpen = hasRange || (names !== "events" && (val("x") ? facts[val("x")]?.blanks > 0 : numbers));
  const rangePickers = (
    <div className="xcn-pairs">
      <Field label={label("xl")} className="xcn-pair">{pick("xl", "— none —")}</Field>
      <Field label={label("xr")} className="xcn-pair" help={names === "items" ? null : "Blank: still running"}>{pick("xr", "— none —")}</Field>
    </div>
  );

  const ROW = {
    i: () => (
      <div className="xcn-row" key="i">
        {key("i", say("i"))}
        <div className="xcn-fields">{pick("i", none.i || "— pick a column —")}</div>
        {below("i")}
      </div>
    ),
    x: () => (
      <div className="xcn-row" key="x">
        {key("x", say("x"))}
        <div className="xcn-fields">
          {pick("x", hasRange ? "— none: every row is a range —" : none.x || "— pick a column —")}
          {xUnit}
        </div>
        {range && (
          <div className="xcn-sub xcn-range">
            {foldRange ? (
              <ResultDetails open={rangeOpen} summary={names === "items" ? "Or each row from a start to an end" : "Or a range, if found at an inspection"}>
                <span className="xcn-hint text-muted sm">Read on the rows where {rolePlainName("x", names)} is blank.</span>
                {rangePickers}
              </ResultDetails>
            ) : (
              <>
                <span className="xcn-hint text-muted sm">
                  {names === "items" ? "Or each row from a start to an end:" : "Where that's blank, a range (found failed at an inspection):"}
                </span>
                {rangePickers}
              </>
            )}
          </div>
        )}
        {perRow?.note && (
          <p className="xcn-note-line text-muted sm">
            {perRow.note}{" "}
            <button type="button" className="link" onClick={() => onChange({ ...mapping, u: "" })}>Don't convert</button>
          </p>
        )}
        {warning}
        {below("x")}
      </div>
    ),
    m: () => (
      <div className="xcn-row" key="m">
        {key("m", say("m"))}
        <div className="xcn-fields">
          {pick("m", none.m || "— pick a column —")}
          {unitBox(mUnit, onMUnitChange, "xcn-m-units", "Unit of the reading", "mm, %, mm/s…")}
        </div>
        {below("m")}
      </div>
    ),
    c: () => (
      <div className="xcn-row" key="c">
        {key("c", say("c"))}
        <div className="xcn-fields">
          {pick("c", hasRange ? "— none: read from the values —" : none.c || "— none: every row failed —")}
          {codes()}
        </div>
        {meanings()}
        {below("c")}
      </div>
    ),
    n: () => (
      <div className="xcn-row" key="n">
        {key("n", say("n"))}
        <div className="xcn-fields">{pick("n", none.n || "— none —")}</div>
        {below("n")}
      </div>
    ),
    tl: () => (
      <div className="xcn-row" key="tl">
        {key("tl", say("tl"))}
        <div className="xcn-fields">
          {pick("tl", none.tl || "— none —")}
          {val("tl") && facts[val("tl")] && <span className="text-muted sm">{lateEntryWords(val("tl"), facts)}</span>}
        </div>
        {below("tl")}
      </div>
    ),
    tr: () => (
      <div className="xcn-row" key="tr">
        {key("tr", say("tr"))}
        <div className="xcn-fields">
          {pick("tr", none.tr || "— none —")}
          {val("tr") && <span className="text-muted sm">same unit as {rolePlainName("x", names)}; a blank is no limit on that row</span>}
        </div>
        {below("tr")}
      </div>
    ),
    e: () => (
      <div className="xcn-row" key="e">
        {key("e", say("e"))}
        <div className="xcn-fields">
          {pick("e", none.e || "— none —")}
          {val("e") && facts[val("e")]?.blanks > 0 && (
            <span className="text-muted sm">a blank mode is a unit still running</span>
          )}
        </div>
        {below("e")}
      </div>
    ),
  };

  // x2: a second clock (a second measure of use beside x: starts, cycles, landings), with its unit:
  // fits a life worn by both (two clocks).
  ROW.x2 = () => (
    <div className="xcn-row" key="x2">
      {key("x2", say("x2"))}
      <div className="xcn-fields">
        {pick("x2", none.x2 || "— none —")}
        {val("x2") && onX2UnitChange && (
          <Field label="Unit" className="xcn-end">
            <TextInput aria-label="Unit of the second clock"
                       value={x2Unit || ""} placeholder="cycles, landings, starts…"
                       onChange={(e) => onX2UnitChange(e.target.value)} />
          </Field>
        )}
      </div>
      {below("x2")}
    </div>
  );
  // s: the state a row starts from (multi-state data); shown where a flow asks for it.
  ROW.s = () => (
    <div className="xcn-row" key="s">
      {key("s", say("s"))}
      <div className="xcn-fields">{pick("s", none.s || "— none: every row starts working —")}</div>
      {below("s")}
    </div>
  );
  return (
    <div className="xcn" ref={rootRef}>
      {shown.map((r) => ROW[r]())}
      {more.length > 0 && (
        <ResultDetails open={moreInUse}
                       summary={<>More columns <span className="text-muted sm">{more.map((r) => MORE_WORDS[r] || rolePlainName(r, names).toLowerCase()).join(", ")}</span></>}>
          <div className="xcn">{more.map((r) => ROW[r]())}</div>
        </ResultDetails>
      )}
    </div>
  );
}
