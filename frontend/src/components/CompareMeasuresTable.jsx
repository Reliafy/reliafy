import Select from "./Select.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import Swatch from "./ui/Swatch.jsx";
import { groupsAcross } from "../compareMeasures.js";

const short = (group) => (String(group).length <= 16 ? "cg-name" : undefined);

function Value({ value, range, quiet }) {
  if (quiet) return <span className="text-muted sm">{value}</span>;
  return <>{value}{range && <span className="text-muted sm cell-range">({range})</span>}</>;
}

// A figure's name and what its range is, for a column's head or a row's. A difference's own reference group is
// chosen in its name when there are more than two to choose from.
function Name({ m, groups, reference, onReference }) {
  return (
    <>
      {m.against && onReference && groups.length > 2 ? (
        <span className="cg-ref cluster inline-flex gap-1">
          Average life vs
          <Select className="cg-ref-sel" title="Measure differences from" value={reference} onChange={onReference} options={groups.map((g) => g.group)} />
        </span>
      ) : m.head}
      {m.sub && <span className="th-unit">{m.sub}</span>}
    </>
  );
}

// A comparison's figures (compareMeasures.js): two or three groups stand side by side with a figure on each row, so
// they are read across and none is off a phone's edge; more groups take a row each, and the table scrolls.
export default function CompareMeasuresTable({ result, measures, colorOf, reference = null, onReference = null }) {
  const { groups } = result;
  const across = groupsAcross(result);
  const name = (m) => <Name m={m} groups={groups} reference={reference} onReference={onReference} />;
  const swatch = (g) => <Swatch color={colorOf[g.group]}>{g.group}</Swatch>;
  return (
    <ScrollCue className={"demo-table-wrap" + (across ? " cg-across" : measures.length > 5 ? " cg-wide" : "")}>
      <table className="table table-numbers">
        <thead>
          <tr>
            <th>{result.group_column || "Group"}</th>
            {across ? groups.map((g) => <th key={g.group} className={short(g.group)}>{swatch(g)}</th>)
              : measures.map((m) => <th key={m.key}>{name(m)}</th>)}
          </tr>
        </thead>
        <tbody>
          {across ? measures.map((m) => (
            <tr key={m.key}>
              <th scope="row">{name(m)}</th>
              {groups.map((g) => <td key={g.group}><Value {...m.cell(g)} /></td>)}
            </tr>
          )) : groups.map((g) => (
            <tr key={g.group}>
              <td className={short(g.group)}>{swatch(g)}</td>
              {measures.map((m) => <td key={m.key}><Value {...m.cell(g)} /></td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </ScrollCue>
  );
}
