import ScrollCue from "./ui/ScrollCue.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";
import { lessWords } from "../rbdCompareSides.js";
import { compareOutput } from "../rbdCompareOutput.js";
import { hoursPerUnit } from "./rbdModelText.js";
import usePhone from "../usePhone.js";

// Compare with…, for diagrams whose blocks have capacities: what each design delivers, beside the
// availability (which counts any output as up). Nothing where neither has any.
export default function RbdCompareOutput({ comparison, nameA, nameB, unit, windowText }) {
  const t = compareOutput(comparison, { hoursPerUnit: hoursPerUnit(unit), windowText });
  const phone = usePhone();
  if (!t) return null;
  // A phone has no room for a column a figure: there a figure is a row, so both designs and the difference show at once.
  const cell = (c) => <>{c.value}{c.note && <> <span className="text-muted sm">{c.note}</span></>}</>;
  if (phone) {
    return (
      <div className="stack">
        <p className="m-0 sm"><span className="rbd-compare-tag">A</span> {nameA} · <span className="rbd-compare-tag">B</span> {nameB}</p>
        <div className="rbd-compare-figures">
        <table className="table table-numbers">
          <thead><tr><th>By output</th><th>A</th><th>B</th><th>A less B</th></tr></thead>
          <tbody>
            {t.columns.map((c, i) => (
              <tr key={c.label}>
                <td className="rbd-compare-name">{c.label} <ColumnTip about={c.label}>{c.tip}</ColumnTip></td>
                {[t.a, t.b, t.diff].map((cells, k) => (
                  <td key={k}>{cells[i].value}{cells[i].note && <span className="cell-range text-muted sm">{cells[i].note}</span>}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        </div>
        <CompareNotes notes={t.notes} />
      </div>
    );
  }
  return (
    <div className="stack">
      <ScrollCue className="rbd-avail-imp-scroll" arrows arrowLabel="Scroll the comparison">
        <table className="table table-numbers">
          <thead>
            <tr>
              <th>Design</th>
              {t.columns.map((c) => <th key={c.label}>{c.label} <ColumnTip about={c.label}>{c.tip}</ColumnTip></th>)}
            </tr>
          </thead>
          <tbody>
            {[["A", nameA, t.a], ["B", nameB, t.b], [null, lessWords(nameA, nameB), t.diff]].map(([tag, name, cells]) => (
              <tr key={name + tag} className={tag ? undefined : "rbd-compare-diff"}>
                <td className="rbd-compare-name">{tag && <span className="rbd-compare-tag">{tag}</span>}{name}</td>
                {cells.map((c, i) => (
                  <td key={t.columns[i].label}>{cell(c)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
      <CompareNotes notes={t.notes} />
    </div>
  );
}

function CompareNotes({ notes }) {
  return (
    <p className="text-muted m-0">
      By output: an hour at half output counts as half. The tables below count time with any output at all.
      {notes.map((n) => ` ${n}`)}
    </p>
  );
}
