import Callout from "./ui/Callout.jsx";
import { formatNumber } from "../format.js";

// Readings that look wrong on upload (readingChecks.suspectReadings, CMA-J06): exact repeated rows and
// readings far out of scale for their item, each named, with the fixes offered (``onFix``: "duplicates",
// "scale" or "inches"). Nothing changes until one is pressed.
// ``note``: one more line under the list. ``duplicatesLabel``: the repeated rows' button (the dataset page saves a copy without them rather
// than changing the dataset: "Save a copy without the repeated rows").
export default function SuspectReadingsNotice({ suspects, m, busy = false, onFix, duplicatesLabel = "Leave out the repeated rows", note = null }) {
  if (!suspects || (!suspects.duplicates.length && !suspects.scale.length)) return null;
  const dup = suspects.duplicates;
  const items = suspects.repeated || [];
  const names = items.length ? ` (${items.slice(0, 6).join(", ")}${items.length > 6 ? ", …" : ""})` : "";
  return (
    <Callout tone="warning" role={null} title="Some rows look wrong"
             actions={<span className="chip-row">
               {dup.length > 0 && onFix && (
                 <button type="button" className="secondary" disabled={busy} onClick={() => onFix("duplicates")}>
                   {duplicatesLabel}</button>
               )}
               {suspects.scale.length > 0 && suspects.scale.every((x) => x.inches) && (
                 <button type="button" className="secondary" disabled={busy} onClick={() => onFix("inches")}>
                   Convert from inches (× 25.4)</button>
               )}
               {suspects.scale.length > 0 && (
                 <button type="button" className="secondary" disabled={busy} onClick={() => onFix("scale")}>
                   Leave out the out-of-scale readings</button>
               )}
             </span>}>
      <ul className="m-0">
        {dup.length > 0 && (
          <li>{dup.length === 1 ? `Row ${dup[0]} repeats` : `Rows ${dup.slice(0, 6).join(", ")}${dup.length > 6 ? ", …" : ""} repeat`} an earlier row exactly{names}, so {dup.length === 1 ? "it is" : "they are"} counted twice.</li>
        )}
        {note && <li>{note}</li>}
        {suspects.scale.slice(0, 6).map((x) => (
          <li key={x.row}>
            Row {x.row}{x.item ? ` (${x.item})` : ""}: {formatNumber(x.value)} in “{m}”, about {formatNumber(x.factor, { sig: 2 })}× off
            its other readings (typically {formatNumber(x.typical)}){x.inches ? "; × 25.4 puts it in line, as if it were in inches" : ""}.
          </li>
        ))}
      </ul>
    </Callout>
  );
}
