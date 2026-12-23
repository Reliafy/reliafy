import ScrollCue from "./ui/ScrollCue.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";
import { compareOutput } from "../rbdCompareOutput.js";
import { hoursPerUnit } from "./rbdModelText.js";

// Compare with…, for diagrams whose blocks have capacities: what each design delivers, beside the
// availability (which counts any output as up). Nothing where neither has any.
export default function RbdCompareOutput({ comparison, nameA, nameB, unit, windowText }) {
  const t = compareOutput(comparison, { hoursPerUnit: hoursPerUnit(unit), windowText });
  if (!t) return null;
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
            {[["A", nameA, t.a], ["B", nameB, t.b], [null, "Difference (B − A)", t.diff]].map(([tag, name, cells]) => (
              <tr key={name + tag} className={tag ? undefined : "rbd-compare-diff"}>
                <td className="rbd-compare-name">{tag && <span className="rbd-compare-tag">{tag}</span>}{name}</td>
                {cells.map((c, i) => (
                  <td key={t.columns[i].label}>{c.value}{c.note && <> <span className="text-muted sm">{c.note}</span></>}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
      <p className="text-muted m-0">
        By output: an hour at half output counts as half. The tables below count time with any output at all.
        {t.notes.map((n) => ` ${n}`)}
      </p>
    </div>
  );
}
