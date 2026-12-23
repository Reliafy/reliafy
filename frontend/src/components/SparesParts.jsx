// The parts worked out so far on the quick Spares forecast, one row each (sparesParts.js): what each needs, what's
// in stock and the chance of running out with it, so several parts are read together instead of one answer at a time.
import Card, { CardHeader } from "./ui/Card.jsx";
import Button from "./ui/Button.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";
import IconButton from "./ui/IconButton.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import { downloadCsv } from "../csv.js";
import { formatCount, formatNumber } from "../format.js";
import { demandText, riskText } from "../sparesPlan.js";
import { byRisk, partName, partsCsv } from "../sparesParts.js";

//   rows       the parts (sparesParts.js); `current` the name of the one in the form
//   onOpen     a row's inputs back in the form; `onRemove` takes a row away; `onNext` empties the form for another
export default function SparesParts({ rows, current = null, onOpen, onRemove, onNext }) {
  if (!rows.length) return null;
  return (
    <Card className="ft-result" data-testid="spares-parts">
      <CardHeader title="Parts worked out here" subtitle="Highest chance of running out first. Kept until this tab is closed; not saved."
                  actions={<div className="actions gap-2">
                    <Button size="sm" variant="secondary" onClick={onNext}>+ Another part</Button>
                    <Button size="sm" variant="secondary" onClick={() => downloadCsv(partsCsv(rows), "spares-parts.csv")}>Export CSV</Button>
                  </div>} />
      <ScrollCue className="maint-scroll ft-scroll spares-parts">
        <table className="table">
          <caption className="sr-only">Parts worked out here, highest chance of running out first</caption>
          <thead><tr>
            <th scope="col">Part</th><th scope="col" className="num">Hold</th><th scope="col" className="num">In stock</th>
            <th scope="col" className="num">Short by</th>
            <th scope="col" className="num">Runs out <ColumnTip about="Runs out">The chance of running out over the lead time (or the repair) with what&apos;s in stock now</ColumnTip></th>
            <th scope="col" className="num">Expected use</th><th scope="col" className="num">Units</th><th scope="col">Lead time</th><th scope="col"><span className="sr-only">Remove</span></th>
          </tr></thead>
          <tbody>{byRisk(rows).map((r) => (
            <tr key={r.name.toLowerCase()} aria-current={r.name === current ? "true" : undefined}>
              <th scope="row"><Button variant="link" size="sm" onClick={() => onOpen(r)}>{partName(r)}</Button></th>
              <td className="num"><b>{formatNumber(r.hold)}</b></td>
              <td className="num">{r.stock == null ? "—" : formatNumber(r.stock)}</td>
              <td className="num">{r.short == null ? "—" : <b>{formatNumber(r.short)}</b>}</td>
              <td className="num">{r.risk == null ? "—" : riskText(r.risk)}</td>
              <td className="num">{demandText(r.expected)}</td>
              <td className="num">{formatCount(r.units)}</td>
              <td>{r.wait}{r.repairable ? " to repair" : ""}</td>
              <td><IconButton size="sm" label={`Remove ${partName(r)}`} onClick={() => onRemove(r)}>×</IconButton></td>
            </tr>
          ))}</tbody>
        </table>
      </ScrollCue>
    </Card>
  );
}
