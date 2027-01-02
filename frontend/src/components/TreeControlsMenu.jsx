import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { portalHost } from "../fullScreen.js";
import { EDGE } from "../menuPlace.js";
import { menuMove } from "../treeControls.js";
import { formatCount } from "../format.js";
import { TextInput } from "./ui/Controls.jsx";

// The tree pane's ⋯ menu, beside the filter box: how far the tree is open
// (the levels, Close everything), what it shows (the Show only filters, ticked
// when on), and the pane's other actions (Import, Export), if any.
// Positions or Locations is the switch in the pane's heading. It stays open
// while several things are changed, and closes on Esc, Tab, a click outside or
// Done; Esc and Done put the focus back on the ⋯ button. The menu pattern:
// the first item takes the focus; ↑ ↓ go from row to row, ← → along a row of
// choices, Home End, and Enter or Space chooses.
//
// When anything isn't as usual (`changed`) the button shows how many, and the
// menu has Reset, so a filter tucked away in here can never hide rows unseen.
// Drawn in the shared portal host (so it shows in full screen, and isn't cut
// off by the pane), under the button, kept on screen at phone width.
//
//   pinned   {name, onUnpin} while a branch is pinned: "Show whole tree" heads
//            the menu; or null
//   focused  {name, onClear} while a row's Focus is on: "Clear focus" after it; or null
//   levels   {value (1..4, Infinity, 0, or null), onLevel(n), onCloseAll} or null
//   chips    [{id, label, title, on, mark}]; onChip(id) turns one on or off;
//            mark {kind, text}: the tree's marker the filter matches, drawn
//            beside it so the menu is the markers' key too
//            count: how many it would keep (shown beside it, so turning one on is never a surprise)
//   floor    {label, value, max, count, onChange(raw)}: a "show only at or above" number under the
//            filters (the FME(C)A's "RPN at least"), or null; blank turns it off
//   markNote a line under the filters about the markers, or null
//   changed  [{id, label}]: what isn't as usual; onReset puts it back
//   actions  [{id, label, onSelect}]: they close the menu first

const LEVELS = [1, 2, 3, 4];

const Dots = () => (
  <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true">
    <circle cx="5" cy="12" r="1.8" /><circle cx="12" cy="12" r="1.8" /><circle cx="19" cy="12" r="1.8" />
  </svg>
);

const Tick = ({ on }) => (
  <span className={"tm-tick" + (on ? " on" : "")} aria-hidden="true">
    {on && <svg viewBox="0 0 16 16" width="12" height="12"><path d="m3.5 8.5 3 3 6-7" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>}
  </span>
);

export default function TreeControlsMenu({
  pinned = null, focused = null, levels = null, chips = [], onChip, changed = [], onReset, actions = [], markNote = null, floor = null,
}) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState(null);
  const btn = useRef(null);
  const menu = useRef(null);
  const last = useRef(null); // the item that had the focus, kept when the items change
  const id = useId().replace(/:/g, "");

  const close = useCallback((focusBack) => {
    last.current = null;
    setOpen(false);
    setPos(null);
    if (focusBack) btn.current?.focus({ preventScroll: true });
  }, []);

  // Under the button, moved in from the edges; as tall as the window allows
  // (it scrolls inside when it's taller).
  const place = useCallback(() => {
    const b = btn.current?.getBoundingClientRect();
    const el = menu.current;
    if (!b || !el) return;
    const w = el.offsetWidth;
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const left = Math.round(Math.max(EDGE, Math.min(b.left, vw - w - EDGE)));
    const top = Math.round(b.bottom + 4);
    const maxHeight = Math.max(160, vh - top - EDGE);
    setPos((p) => (p && p.left === left && p.top === top && p.maxHeight === maxHeight ? p : { left, top, maxHeight }));
  }, []);
  useLayoutEffect(() => {
    if (open) place();
  });

  useEffect(() => {
    if (!open) return undefined;
    const away = (e) => {
      if (menu.current?.contains(e.target) || btn.current?.contains(e.target)) return;
      close(false);
    };
    // In the capture phase: a row or the pane that handles Esc itself (and stops it there) never
    // keeps the menu open.
    const esc = (e) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      close(true);
    };
    const move = () => place();
    document.addEventListener("mousedown", away);
    document.addEventListener("touchstart", away);
    document.addEventListener("keydown", esc, true);
    window.addEventListener("resize", move);
    window.addEventListener("scroll", move, true);
    return () => {
      document.removeEventListener("mousedown", away);
      document.removeEventListener("touchstart", away);
      document.removeEventListener("keydown", esc, true);
      window.removeEventListener("resize", move);
      window.removeEventListener("scroll", move, true);
    };
  }, [open, close, place]);

  const items = () => [...(menu.current?.querySelectorAll("[data-id]") || [])];
  const focusId = (key) => {
    const el = items().find((x) => x.dataset.id === key);
    el?.focus({ preventScroll: false });
    return !!el;
  };
  // Opened: the first item takes the focus. After a change that removes the
  // item with the focus (Reset), the focus
  // goes back into the menu rather than being lost.
  useEffect(() => {
    if (!open || !pos) return;
    const a = document.activeElement;
    if (menu.current?.contains(a)) return;
    if (a && a !== document.body && a !== btn.current) return;
    if (!(last.current && focusId(last.current))) items()[0]?.focus({ preventScroll: true });
  });

  const onKeyDown = (e) => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      close(true);
      return;
    }
    // In the number box, ← → move the caret, as in any text box.
    if (e.target?.tagName === "INPUT" && (e.key === "ArrowLeft" || e.key === "ArrowRight" || e.key === "Home" || e.key === "End")) return;
    if (e.key === "Tab") {
      e.preventDefault();
      close(true);
      return;
    }
    const all = items();
    const rows = [];
    for (const el of all) {
      const row = el.dataset.row;
      if (row && rows.length && rows[rows.length - 1].row === row) rows[rows.length - 1].ids.push(el.dataset.id);
      else rows.push({ row, ids: [el.dataset.id] });
    }
    const at = document.activeElement?.dataset?.id ?? null;
    const checked = (x) => all.find((el) => el.dataset.id === x)?.getAttribute("aria-checked") === "true";
    const to = menuMove(rows.map((r) => r.ids), at, e.key, checked);
    if (to == null) return;
    e.preventDefault();
    e.stopPropagation();
    focusId(to);
  };

  const levelOn = (n) => levels && levels.value === n;
  const menuEl = open && createPortal(
    <div ref={menu} id={`${id}-menu`} className="ovm-menu tm-menu" role="menu" aria-label="Tree options" tabIndex={-1}
         style={pos ? { left: pos.left, top: pos.top, maxHeight: pos.maxHeight } : { left: 0, top: 0, visibility: "hidden" }}
         onKeyDown={onKeyDown} onFocus={(e) => { if (e.target.dataset?.id) last.current = e.target.dataset.id; }}
         onContextMenu={(e) => e.preventDefault()}>
      {pinned && (
        <button type="button" role="menuitem" tabIndex={-1} data-id="unpin" className="ovm-item tm-item tm-plain"
                title={`Showing only ${pinned.name}: show the whole tree again`}
                onClick={() => { close(true); pinned.onUnpin(); }}>Show whole tree</button>
      )}
      {focused && (
        <button type="button" role="menuitem" tabIndex={-1} data-id="focus-clear" className="ovm-item tm-item tm-plain"
                title={`Focused on ${focused.name}: open the tree as it was before`}
                onClick={() => { close(true); focused.onClear(); }}>Clear focus</button>
      )}
      {(pinned || focused) && <div className="tm-sep" role="separator" />}
      {levels && (
        <div className="tm-sec" role="group" aria-labelledby={`${id}-lvl`}>
          <div className="tm-label" id={`${id}-lvl`}>Open to level</div>
          <div className="seg seg-sm seg-fill tm-seg">
            {LEVELS.map((n) => (
              <button key={n} type="button" role="menuitemradio" aria-checked={levelOn(n)} tabIndex={-1}
                      data-id={`lvl:${n}`} data-row="lvl" aria-label={`Open to level ${n}`} title={`Open to level ${n}`}
                      className={"seg-btn" + (levelOn(n) ? " active" : "")} onClick={() => levels.onLevel(n)}>{n}</button>
            ))}
            <button type="button" role="menuitemradio" aria-checked={levelOn(Infinity)} tabIndex={-1}
                    data-id="lvl:all" data-row="lvl" aria-label="Open everything" title="Open everything"
                    className={"seg-btn" + (levelOn(Infinity) ? " active" : "")} onClick={() => levels.onLevel(Infinity)}>All</button>
          </div>
          <button type="button" role="menuitemradio" aria-checked={levelOn(0)} tabIndex={-1} data-id="lvl:0"
                  className="ovm-item tm-item" onClick={levels.onCloseAll}>
            <Tick on={levelOn(0)} />Close everything
          </button>
        </div>
      )}
      {chips.length > 0 && (
        <div className="tm-sec" role="group" aria-labelledby={`${id}-only`}>
          <div className="tm-label" id={`${id}-only`}>Show only</div>
          {chips.map((c) => (
            <button key={c.id} type="button" role="menuitemcheckbox" aria-checked={!!c.on} tabIndex={-1} data-id={`chip:${c.id}`}
                    title={c.title} className={"ovm-item tm-item" + (c.on ? " on" : "")} onClick={() => onChip(c.id)}>
              <Tick on={c.on} />{c.label}
              {c.mark && <span className={`tp-mini tm-mark ${c.mark.kind}`} aria-hidden="true">{c.mark.text}</span>}
              {c.count != null && !c.mark && <span className="tm-n">{formatCount(c.count)}<span className="sr-only"> {c.count === 1 ? "row" : "rows"}</span></span>}
            </button>
          ))}
          {floor && (
            <label className="tm-item tm-floor">
              <span className="tm-floor-l">{floor.label}</span>
              <TextInput size="compact" type="number" inputMode="numeric" min={1} max={floor.max} step={1} data-id="floor" tabIndex={-1}
                     value={floor.value ?? ""} placeholder="any" aria-describedby={`${id}-floor`}
                     onChange={(e) => floor.onChange(e.target.value)}
                     onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); close(true); } }} />
              <span className="tm-n" id={`${id}-floor`}>
                {floor.count != null ? `${formatCount(floor.count)} ${floor.count === 1 ? "row" : "rows"}` : ""}
              </span>
            </label>
          )}
          {markNote && chips.some((c) => c.mark) && <p className="tm-note text-muted xs">{markNote}</p>}
        </div>
      )}
      {actions.length > 0 && (
        <>
          <div className="tm-sep" role="separator" />
          {actions.map((a) => (
            <button key={a.id} type="button" role="menuitem" tabIndex={-1} data-id={`act:${a.id}`} className="ovm-item tm-item tm-plain"
                    onClick={() => { close(false); a.onSelect(); }}>{a.label}</button>
          ))}
        </>
      )}
      <div className="tm-sep" role="separator" />
      <div className="actions flex-nowrap items-stretch gap-1">
        {changed.length > 0 && (
          <button type="button" role="menuitem" tabIndex={-1} data-id="reset" data-row="foot" className="ovm-item tm-item tm-reset"
                  title={`Back to the whole tree, level 2 and no filters (now: ${changed.map((c) => c.label).join(", ")})`} onClick={onReset}>
            Reset to the usual view
          </button>
        )}
        <button type="button" role="menuitem" tabIndex={-1} data-id="done" data-row="foot" className="ovm-item tm-item tm-done"
                onClick={() => close(true)}>Done</button>
      </div>
    </div>,
    portalHost(),
  );

  return (
    <>
      <button ref={btn} type="button" className={"secondary ovm-trigger tm-trigger" + (changed.length ? " changed" : "")}
              aria-haspopup="menu" aria-expanded={open} aria-controls={open ? `${id}-menu` : undefined}
              aria-label={changed.length ? `Tree options: ${changed.length} changed` : "Tree options"}
              title={changed.length ? `Levels and filters (${changed.map((c) => c.label).join(", ")})` : "Levels and filters"}
              onClick={() => (open ? close(false) : setOpen(true))}
              onKeyDown={(e) => {
                if (e.key === "ArrowDown" && !open) {
                  e.preventDefault();
                  setOpen(true);
                }
              }}>
        <Dots />
        {changed.length > 0 && <span className="tm-count" aria-hidden="true">{changed.length}</span>}
      </button>
      {menuEl}
    </>
  );
}
