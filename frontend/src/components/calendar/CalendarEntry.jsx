import { useState } from "react";
import { LEGAL_MARK, MOVE_LABEL, SHORT_OF_PARTS, entryHint, entryMeta, entryName, entryPath, entryWhen, stuckText } from "../../maintenanceCalendar.js";
import { RowLink, RowMore, rowMenuItems } from "../LibRows.jsx";
import { PriorityChip } from "../PeopleParts.jsx";
import RowMenu from "../RowMenu.jsx";
import Chip from "../ui/Chip.jsx";

// One job or visit on the calendar: its name (a link to it), what it's on, and its actions behind ⋯ or a
// right-click. A job is solid with its number, a visit nobody has raised a job for is dashed. Where it can be
// moved it can be dragged, or picked up from the keyboard (Space on its name; useCalendar.js).
//
//   board     what the page does with one: {today, viewOnly, open(e), move(e): its dialog, skip(e), carry, drag}
//   line      on a list (a phone, or the whole of a day) rather than the grid: nothing cut short
//   small     in a month's cell, where a line is cut short and there's no room for its chips (its priority,
//             required by law, short of parts): pointing at it says it all, and the urgent ones come first
export default function CalendarEntry({ entry: e, board, line = false, small = false }) {
  const [at, setAt] = useState(null);
  const name = entryName(e);
  const short = e.short_parts?.length > 0;
  const stuck = board.viewOnly || stuckText(e);
  const free = !stuck;
  const actions = rowMenuItems({
    open: () => board.open(entryPath(e)),
    actions: [{ id: "move", label: MOVE_LABEL[e.kind], onSelect: () => board.move(e), disabled: !!stuck, reason: stuck || undefined },
              e.kind === "visit" && { id: "skip", label: "Skip…", onSelect: () => board.skip(e), disabled: !!stuck, reason: board.viewOnly || stuckText(e, "skipped") || undefined }],
  });
  const carry = board.carry;
  const when = entryWhen(e, board.today);
  const id = `cal-${e.kind}-${e.id}-${e.on || "none"}`;
  return (
    <li id={id} className={["cal-entry", `cal-${e.kind}`, line && "cal-line", carry?.is(e) && "is-carried", board.drag?.is(e) && "is-dragged"].filter(Boolean).join(" ")}
        draggable={free && !!board.drag}
        onDragStart={(ev) => { ev.dataTransfer.effectAllowed = "move"; ev.dataTransfer.setData("text/plain", name); board.drag.start(e); }}
        onDragEnd={() => board.drag?.end()}
        onContextMenu={(ev) => { ev.preventDefault(); setAt({ x: ev.clientX, y: ev.clientY }); }}>
      <div className="cal-entry-text">
        <RowLink to={entryPath(e)} className="cal-entry-name" title={small ? entryHint(e) : name} draggable={false}
              aria-describedby={free && carry ? carry.help : undefined}
              onKeyDown={free && carry ? (ev) => carry.key(ev, e) : undefined} onBlur={() => carry?.is(e) && carry.drop()}>{name}</RowLink>
        {when && <span className={e.late ? "cal-entry-when is-late" : "cal-entry-when text-muted xs"}>{when}</span>}
        <span className="cal-entry-meta text-muted xs">{entryMeta(e)}</span>
        {!small && (e.priority || e.by_law || short) && (
          <span className="cal-entry-chips"><PriorityChip priority={e.priority} />{e.by_law && <Chip>{LEGAL_MARK}</Chip>}{short && <Chip tone="danger">{SHORT_OF_PARTS}</Chip>}</span>
        )}
      </div>
      <RowMore name={name} actions={actions} />
      {at && (
        <RowMenu items={actions} at={at} label={`Actions for ${name}`} anchorId={id} onClose={() => setAt(null)}
                 onChoose={(chosen) => actions.find((a) => a.id === chosen)?.onSelect?.()} />
      )}
    </li>
  );
}
