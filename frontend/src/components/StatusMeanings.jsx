import SegmentedControl from "./ui/SegmentedControl.jsx";
import { BLANK_LABEL, readCounts, setStatusMeaning, statusMeaning, statusValues, statusValuesWithBlank } from "../lifeData.js";
import { formatCount } from "../format.js";

// What each value of a status column means, failed or still running: one row
// per value with its count. The fit wizard's Data step and Compare groups
// both read a status column this way, so a sheet of "Failed" / "Removed, OK"
// works in both. ``mapping`` holds ``c_invert`` / ``c_map`` (lifeData.js);
// ``values`` is the column's {value: rows}, ``blanks`` its empty cells (a
// "(blank)" row, so a failure-mode column's blanks can mean still running);
// ``onChange`` gets the new mapping. ``found``: offer the third meaning, found
// failed at a check (-1, failed some time before), where the fit takes it.
const MEANINGS = [
  { value: 0, label: "Failed" },
  { value: 1, label: "Still running" },
];
const FIXED = { "-1": "Found failed (left-censored)", 2: "Failed between the two times (interval)" };

// ``compact``: one short line, "F 30 rows → 0 failed · S 18 rows → 1 running"
// and the reading counted, each value's
// code a two-way switch (the Data step's c row). The code carries its meaning
// in words: a bare 0 / 1 was read the wrong way round (1 taken as "failed").
const CODES = [
  { value: 0, label: "0 failed", title: "0 = failed" },
  { value: 1, label: "1 running", title: "1 = still running" },
];

const FOUND = { value: -1, label: "−1 found failed", title: "−1 = found failed at a check: it failed some time before" };

const rowsText = (n) => `${formatCount(n)} ${n === 1 ? "row" : "rows"}`;

export default function StatusMeanings({ column, values, blanks = 0, mapping, onChange, compact = false, found = false }) {
  const all = statusValuesWithBlank(values, blanks);
  const rows = statusValues(all);
  if (!rows.length) return null;
  if (compact) {
    const read = readCounts(rows, mapping);
    const codes = found ? [...CODES, FOUND] : CODES;
    const fixed = (m) => FIXED[m] && !(found && m === -1);
    return (
      <div className="ds-status-compact" role="group" aria-label={`How each value in ${column} is read`}>
        {rows.map((v) => {
          const m = statusMeaning(v.label, mapping);
          return (
            <span className="ds-status-pair" key={v.label}>
              <span className="ds-status-value">
                {v.label === "" ? <i>{BLANK_LABEL}</i> : v.label}
                <span className="ds-status-rows text-muted xs">{rowsText(v.rows)}</span>
              </span>
              <span aria-hidden="true">→</span>
              {fixed(m) ? (
                <span className="text-muted sm">{FIXED[m]}</span>
              ) : (
                <SegmentedControl size="sm" label={`${v.label || BLANK_LABEL} is read as`} options={codes} value={m}
                                  onChange={(meaning) => onChange(setStatusMeaning(mapping, all, v.label, meaning))} />
              )}
            </span>
          );
        })}
        {read && <span className="ds-status-rows text-muted xs" role="status">{read}</span>}
        {found && (
          <span className="ds-status-rows text-muted xs">
            Found failed: at a check, so it failed some time before that row&apos;s value.
          </span>
        )}
      </div>
    );
  }
  return (
    <div className="ds-status" role="group" aria-label={`What each value in ${column} means`}>
      {rows.map((v) => {
        const m = statusMeaning(v.label, mapping);
        return (
          <div className="ds-status-row" key={v.label}>
            <span className="ds-status-value">
              {v.label === "" ? <i>{BLANK_LABEL}</i> : v.label}
              <span className="ds-status-rows text-muted xs">{formatCount(v.rows)} {v.rows === 1 ? "row" : "rows"}</span>
            </span>
            {FIXED[m] ? (
              <span className="text-muted sm">{FIXED[m]}</span>
            ) : (
              <SegmentedControl
                size="sm"
                label={`${v.label || BLANK_LABEL} means`}
                options={MEANINGS}
                value={m}
                onChange={(meaning) => onChange(setStatusMeaning(mapping, all, v.label, meaning))}
              />
            )}
          </div>
        );
      })}
    </div>
  );
}
