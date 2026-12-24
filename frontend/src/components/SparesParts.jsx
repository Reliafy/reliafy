// The parts on the quick Spares forecast, one row each (sparesParts.js): what each needs, what's in stock and the
// chance of running out with it, so several parts are read together instead of one answer at a time. Each Calculate
// adds the form's part; a list pasted from Excel adds them all (SparesPaste.jsx). It leads the page, empty or not, so
// that it takes many parts is seen before the form is filled in.
import { useState } from "react";
import { Link } from "react-router-dom";
import Card, { CardHeader } from "./ui/Card.jsx";
import Button from "./ui/Button.jsx";
import Chip from "./ui/Chip.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import IconButton from "./ui/IconButton.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import SparesPaste from "./SparesPaste.jsx";
import { downloadCsv } from "../csv.js";
import { formatCount, formatNumber } from "../format.js";
import { demandText, riskText } from "../sparesPlan.js";
import { byRisk, partName, partsCsv, shortCount } from "../sparesParts.js";

//   rows       the parts (sparesParts.js); `current` the name of the one in the form
//   like       the form, whose running and service level a pasted list takes; `start` today, an ISO date
//   onAdd      rows worked out from a pasted list
//   onOpen     a row's inputs back in the form; `onRemove` takes a row away; `onNext` empties the form for another
export default function SparesParts({ rows, current = null, like, start, onAdd, onOpen, onRemove, onNext }) {
  const [pasting, setPasting] = useState(false);
  const short = shortCount(rows);
  return (
    <Card className="ft-parts" data-testid="spares-parts">
      <CardHeader title="Parts worked out here" subtitle={rows.length ? "Highest chance of running out first. Kept until this tab is closed; not saved." : null}
                  actions={rows.length > 0 && <div className="actions gap-2">
                    {!pasting && <Button size="sm" variant="secondary" onClick={() => setPasting(true)}>Paste a list</Button>}
                    <Button size="sm" variant="secondary" onClick={onNext}>+ Another part</Button>
                    <Button size="sm" variant="secondary" onClick={() => downloadCsv(partsCsv(rows), "spares-parts.csv")}>Export CSV</Button>
                  </div>} />
      {!rows.length && !pasting && (
        <EmptyState card={false} body="None yet. Paste your list of parts to see how many of each to hold, all at once; or fill in one part below, and each Calculate adds it here."
                    actions={[{ id: "paste", label: "Paste a list of parts", onSelect: () => setPasting(true) }]} />
      )}
      {pasting && <SparesPaste like={like} start={start} onAdd={onAdd} onClose={() => setPasting(false)} />}
      {short && <p className="ft-short" role="status">Short: <b>{formatCount(short.short)} of {formatCount(short.of)} part{short.of === 1 ? "" : "s"}</b>
        {short.unknown > 0 && <span className="text-muted"> · {formatCount(short.unknown)} with no stock given</span>}</p>}
      {rows.length > 0 && (
        <ScrollCue className="maint-scroll ft-scroll spares-parts">
          <table className="table">
            <caption className="sr-only">Parts worked out here, highest chance of running out first</caption>
            <thead><tr>
              <th scope="col">Part</th><th scope="col" className="num">Short by</th>
              <th scope="col" className="num">Runs out <ColumnTip about="Runs out">The chance of running out over the lead time (or the repair) with what&apos;s in stock now</ColumnTip></th>
              <th scope="col" className="num">Hold</th><th scope="col" className="num">In stock</th>
              <th scope="col" className="num">Expected use</th><th scope="col" className="num">Units</th><th scope="col">Lead time</th><th scope="col"><span className="sr-only">Remove</span></th>
            </tr></thead>
            <tbody>{byRisk(rows).map((r) => (
              <tr key={r.name.toLowerCase()} aria-current={r.name === current ? "true" : undefined}>
                <th scope="row"><Button variant="link" size="sm" onClick={() => onOpen(r)}>{partName(r)}</Button></th>
                <td className="num">{r.short == null ? "—" : r.short > 0 ? <Chip tone="danger">{formatNumber(r.short)}</Chip> : formatNumber(r.short)}</td>
                <td className="num">{r.risk == null ? "—" : riskText(r.risk)}</td>
                <td className="num"><b>{formatNumber(r.hold)}</b></td>
                <td className="num">{r.stock == null ? "—" : formatNumber(r.stock)}</td>
                <td className="num">{demandText(r.expected)}</td>
                <td className="num">{formatCount(r.units)}</td>
                <td>{r.wait}{r.repairable ? " to repair" : ""}</td>
                <td><IconButton size="sm" label={`Remove ${partName(r)}`} onClick={() => onRemove(r)}>×</IconButton></td>
              </tr>
            ))}</tbody>
          </table>
        </ScrollCue>
      )}
      <p className="text-muted sm mt-3 mb-0">Parts that keep one line running between them: a diagram works out the line&apos;s availability with the spares held for each. <Link to="/guides/repairable-availability">How to draw it</Link></p>
    </Card>
  );
}
