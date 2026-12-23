import { useId, useMemo, useRef, useState } from "react";
import Modal from "./Modal.jsx";
import { PlusIcon } from "./icons.jsx";
import { saveErrorText } from "../confirm.js";
import { filterChoices, linkChoices, linkSectionTitle, newFailureAt } from "../explorerRcm.js";
import { FUNCTION_MAX } from "../rcmWorksheet.js";
import "./FailureLinks.css";
import { Checkbox, Select, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import { formatCount } from "../format.js";
import ListSearch from "./ListSearch.jsx";
import { InlineError } from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import { RowMore } from "./LibRows.jsx";

// A functional failure caused by others on its tree, in the Explorer's RCM tab:
// the two sections of its details panel (Caused by; Causes), each row naming the
// position it is on, and the picker that links failures from either end. The
// panel's two sections are self-contained blocks, so they can sit beside the
// function panel's own without the two meeting.

const plural = (count, one, many = `${one}s`) => `${formatCount(count)} ${count === 1 ? one : many}`;
const shorter = (t, n = 70) => (t.length > n ? `${t.slice(0, n - 1)}…` : t);

// "Caused by": the failures that cause this one (usually on positions inside
// it, but beside it or on the same position too), each a link that goes to it,
// with its position and Unlink; the way to add one.
// `links`: {onLink(r, "cause" | "effect"), onUnlink(effectId, causeId)}.
export function CausedBySection({ r, where, readOnly, links, onSelect }) {
  const causes = r.ref.causes || [];
  const b = r.ref.below;
  const own = r.sum.modes > 0;
  const summary = [
    plural(causes.length, "cause"),
    b?.modes ? `${plural(b.modes, "failure mode")} under them` : null,
    b?.modes ? (b.undecided ? `${formatCount(b.undecided)} to decide` : "all decided") : null,
  ].filter(Boolean).join(" · ");
  return (
    <section className="fl-sec" aria-label="Caused by">
      <div className="psec-head"><h3 className="psec-title">Caused by</h3><span className="psec-count">{causes.length}</span></div>
      {causes.length > 0 && <p className="fl-sum text-muted sm">{summary}</p>}
      {r.ref.explained_below && !own && (
        <p className="fl-note text-muted sm">
          Explained by its causes: the failure-mode questions for this failure are answered where they are.
          Add failure modes here only for causes that belong to {where || "this position"} itself.
        </p>
      )}
      {causes.length === 0 && <p className="fl-sum text-muted sm">Nothing linked yet. A failure on a position inside {where || "this one"}, beside it or on it can be its cause.</p>}
      <ul className="fl-list">
        {causes.map((c) => (
          <li key={c.id}>
            <span className="fl-main">
              <button type="button" className="link fl-go" onClick={() => onSelect(c.id)} title={`${c.text}: go to it`}>{c.text}</button>
              <span className="text-muted xs">on {c.position?.name}</span>
              {c.inside === false ? (
                <span className="fl-warn">On another tree now, so it doesn&apos;t count.</span>
              ) : !c.covered && <span className="rw-todo fl-chip">{c.chain?.undecided ? `${c.chain.undecided} to decide` : "not finished"}</span>}
            </span>
            <RowMore name={c.text} actions={[{ id: "open", label: "Open", onSelect: () => onSelect(c.id) }]}
                     deleteLabel="Unlink" onDelete={readOnly ? undefined : () => links.onUnlink(r.ref.id, c.id)} />
          </li>
        ))}
      </ul>
      {!readOnly && (
        <button type="button" className="add-row fl-add" onClick={(e) => { if (e.detail < 2) links.onLink(r, "cause"); }}><PlusIcon />Link to a cause…</button>
      )}
    </section>
  );
}

// "Causes": the failures this one causes (usually on positions above it).
export function CausesSection({ r, where, readOnly, links, onSelect }) {
  const effects = r.ref.effects || [];
  return (
    <section className="fl-sec" aria-label="Causes">
      <div className="psec-head"><h3 className="psec-title">Causes</h3><span className="psec-count">{effects.length}</span></div>
      {effects.length === 0 && (
        <p className="fl-sum text-muted sm">Not linked to an effect yet. A failure above {where || "it"}, beside it or on it can be one.</p>
      )}
      <ul className="fl-list">
        {effects.map((e) => (
          <li key={e.id}>
            <span className="fl-main">
              <button type="button" className="link fl-go" onClick={() => onSelect(e.id)} title={`${e.text}: go to it`}>{e.text}</button>
              <span className="text-muted xs">on {e.position?.name}</span>
              {e.inside === false && <span className="fl-warn">On another tree now, so it doesn&apos;t count.</span>}
            </span>
            <RowMore name={e.text} actions={[{ id: "open", label: "Open", onSelect: () => onSelect(e.id) }]}
                     deleteLabel="Unlink" onDelete={readOnly ? undefined : () => links.onUnlink(e.id, r.ref.id)} />
          </li>
        ))}
      </ul>
      {!readOnly && (
        <button type="button" className="add-row fl-add" onClick={(e) => { if (e.detail < 2) links.onLink(r, "effect"); }}><PlusIcon />Link to an effect…</button>
      )}
    </section>
  );
}

// "“Seal faces worn (leak)” isn't under one": a position's failure modes under no functional failure.
const looseWords = (loose) => (loose.length === 1 ? `its failure mode “${shorter(loose[0].text, 60)}” isn't under one`
  : `its ${plural(loose.length, "failure mode")} aren't under one`);

// The picker. `direction` "cause": tick the failures that cause it; "effect":
// tick the ones it causes. Anywhere on its tree: grouped by position, its own
// position and those inside it (or above it, for effects) first, then the rest
// of the tree, under a heading each; the filter box searches the whole tree.
// Failures not written yet are added from the foot ("New functional failure…") and
// written, with their function, when Link is pressed. `onLink(items, made)`
// writes them (useTreeRcm's linkMany) and resolves once the RCM is read again;
// until then the dialog says "Linking…" and sends nothing more, and a refusal
// shows in it with the ticks kept.
export default function LinkFailurePicker({ direction, row, whole, onLink, onClose }) {
  const up = direction === "effect";
  const id = useId();
  const groups = useMemo(() => linkChoices(whole, row.key, direction), [whole, row.key, direction]);
  const [query, setQuery] = useState("");
  const [ticked, setTicked] = useState(() => new Set());
  const [made, setMade] = useState([]); // failures to write: {id, position_id, position, function_id, function_text, text}
  const [form, setForm] = useState(null); // the "New functional failure…" form
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const list = useRef(null);
  const filterBox = useRef(null);
  const sent = useRef(false);
  const memo = useRef({}); // what was written already, if a refusal means trying again
  const shown = filterChoices(groups, query);
  const word = up ? "effect" : "cause";
  const count = [...ticked].filter((k) => !made.some((m) => m.id === k)).length + made.length;
  const where = row.ref.position_name || whole.rows.get(row.ref.position_id)?.ref.name || "this position";

  const tick = (key, on) => setTicked((s) => {
    const next = new Set(s);
    if (on) next.add(key);
    else next.delete(key);
    return next;
  });

  const submit = async () => {
    if (!count || sent.current) return;
    sent.current = true;
    setBusy(true);
    setError(null);
    const here = row.key;
    const items = [
      ...[...ticked].filter((k) => !made.some((m) => m.id === k)).map((k) => (up ? { effect: k, cause: here } : { effect: here, cause: k })),
      ...made.map((m) => ({ id: m.id, effect: up ? undefined : here, cause: up ? here : undefined,
        make: { position_id: m.position_id, function_id: m.function_id, function_text: m.function_text, text: m.text, take: m.take } })),
    ];
    try {
      await onLink(items, memo.current);
      onClose(count);
    } catch (e) {
      sent.current = false;
      setBusy(false);
      setError(saveErrorText(e, { what: "link them", offline: navigator.onLine === false }));
    }
  };

  const boxes = () => [...(list.current?.querySelectorAll("input[type=checkbox]:not(:disabled)") || [])];
  const onKeyDown = (e) => {
    if (e.target.closest(".fl-new")) return;
    if (e.key === "Enter" && !e.target.closest("button, textarea, select, .sel-trigger, .sel-menu")) {
      e.preventDefault();
      submit();
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      const all = e.target === filterBox.current ? [filterBox.current, ...boxes()] : [filterBox.current, ...boxes()];
      const at = all.indexOf(e.target);
      if (at < 0) return;
      e.preventDefault();
      all[Math.max(0, Math.min(all.length - 1, at + (e.key === "ArrowDown" ? 1 : -1)))]?.focus();
    }
  };

  const openForm = (positionId) => {
    const g = groups.find((x) => x.id === positionId) || groups[0];
    if (!g) return;
    setForm({ position_id: g.id, function_id: g.functions[0]?.id || "", function_text: "", text: "", take: true });
  };
  const formGroup = form && groups.find((g) => g.id === form.position_id);
  // The position's failure modes under no functional failure, less the ones a new one takes already.
  const free = (formGroup?.loose || []).filter((m) => !made.some((x) => x.take.includes(m.id)));
  const newFunction = form && (!form.function_id || !formGroup?.functions.some((f) => f.id === form.function_id));
  const formOk = form && form.text.trim() && (!newFunction || form.function_text.trim());
  const addNew = () => {
    if (!formOk) return;
    const fn = formGroup.functions.find((f) => f.id === form.function_id);
    const entry = {
      id: `new:${made.length + 1}:${form.text.trim()}`, position_id: form.position_id, position: formGroup.name,
      function_id: newFunction ? null : form.function_id, function_text: newFunction ? form.function_text.trim() : fn.text,
      text: form.text.trim(), take: form.take ? free.map((m) => m.id) : [],
    };
    setMade((m) => [...m, entry]);
    tick(entry.id, true);
    setForm(null);
  };
  const drop = (key) => {
    setMade((m) => m.filter((x) => x.id !== key));
    tick(key, false);
  };

  return (
    <Modal title={`Link ${up ? "an effect" : "a cause"} of “${shorter(row.ref.text || "this functional failure")}”`} onClose={() => onClose(0)} locked={busy}
           className="link-picker"
           footer={(
             <>
               <span className="lp-keys text-muted xs">↑↓ move · Space ticks · Enter links</span>
               <div className="lp-foot">
                 {error && <InlineError id={`${id}-err`} className="lp-msg">{error}</InlineError>}
                 <button type="button" className="secondary" onClick={() => onClose(0)} disabled={busy}>Cancel</button>
                 <button type="button" onClick={submit} disabled={!count || busy} aria-busy={busy || undefined}
                         aria-describedby={error ? `${id}-err` : undefined}>
                   {busy ? "Linking…" : count ? `Link ${plural(count, word)}` : "Link"}
                 </button>
               </div>
             </>
           )}>
      <div onKeyDown={onKeyDown}>
        <p className="lp-sub text-muted sm">
          {up
            ? `Functional failures on ${where} and the positions above it first, then the rest of the tree. Tick the ones it causes.`
            : `Functional failures on ${where} and the positions inside it first, then the rest of the tree. Tick the ones that cause it.`}
        </p>
        <ListSearch inputRef={filterBox} className="lp-filter" value={query} onChange={setQuery}
                    placeholder="Search the tree: position, function or failure" label="Search the tree" autoFocus />
        <div className="lp-list" ref={list} role="group" aria-label="Functional failures on this tree">
          {shown.map((g, i) => (
            <div key={g.id} className="lp-group">
              {linkSectionTitle(g, shown[i - 1], where) && <h4 className="lp-sec">{linkSectionTitle(g, shown[i - 1], where)}</h4>}
              <h4 className="lp-pos" style={{ paddingLeft: 12 + g.depth * 14 }}>{g.name}</h4>
              {g.items.map((it) => (
                <Checkbox key={it.id} className={"lp-item" + (it.linked ? " linked" : "")} style={{ paddingLeft: 12 + g.depth * 14 }}
                          checked={it.linked || ticked.has(it.id)} disabled={it.linked || busy}
                          onChange={(e) => tick(it.id, e.target.checked)}
                          label={<>
                            <span className="lp-t"><span className="text-muted sm">{shorter(it.function, 40)} ›</span> {it.text}</span>
                            <span className="lp-s text-muted xs">{it.linked ? "linked" : it.summary}</span>
                          </>} />
              ))}
            </div>
          ))}
          {!query && groups.filter((g) => g.items.length === 0 && g.section !== "rest").map((g) => (
            <div key={g.id} className="lp-group">
              <h4 className="lp-pos" style={{ paddingLeft: 12 + g.depth * 14 }}>{g.name}</h4>
              <EmptyState inline className="lp-note" style={{ paddingLeft: 12 + g.depth * 14 }}>
                No functional failures yet{g.loose.length ? `; ${looseWords(g.loose)}` : ""} · <button type="button" className="link" onClick={() => openForm(g.id)} disabled={busy}>New…</button>
              </EmptyState>
            </div>
          ))}
          {made.length > 0 && (
            <div className="lp-group">
              <h4 className="lp-pos">To be written</h4>
              {made.map((m) => (
                <Checkbox key={m.id} className="lp-item" checked={ticked.has(m.id)} disabled={busy} onChange={(e) => tick(m.id, e.target.checked)}
                          label={<>
                            <span className="lp-t"><span className="text-muted sm">{m.position} › {shorter(m.function_text, 40)} ›</span> {m.text}</span>
                            <span className="lp-s text-muted xs">new <button type="button" className="link" onClick={(e) => { e.preventDefault(); drop(m.id); }}
                                                                disabled={busy} aria-label={`Don't add ${m.text}`}>Remove</button></span>
                          </>} />
              ))}
            </div>
          )}
          {!groups.length && (
            <EmptyState inline className="lp-note lp-alone">There are no other functional failures on this tree yet.</EmptyState>
          )}
          {groups.length > 0 && query && !shown.length && <EmptyState inline className="lp-note lp-alone">Nothing matches “{query}”.</EmptyState>}
        </div>
        {groups.length > 0 && (form ? (
          <div className="fl-new" role="group" aria-label="New functional failure"
               onKeyDown={(e) => {
                 if (e.key === "Enter" && !e.target.closest("button")) { e.preventDefault(); e.stopPropagation(); addNew(); }
                 if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); setForm(null); }
               }}>
            <h4>New functional failure</h4>
            <Field size="compact" label="Position">
              <Select value={form.position_id} disabled={busy}
                      onChange={(e) => setForm({ ...form, position_id: e.target.value,
                        function_id: groups.find((g) => g.id === e.target.value)?.functions[0]?.id || "" })}>
                {groups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
              </Select>
            </Field>
            <Field size="compact" label="Function">
              <Select value={newFunction ? "" : form.function_id} disabled={busy}
                      onChange={(e) => setForm({ ...form, function_id: e.target.value })}>
                {formGroup?.functions.map((f) => <option key={f.id} value={f.id}>{shorter(f.text, 60)}</option>)}
                <option value="">New function…</option>
              </Select>
            </Field>
            {newFunction && (
              <Field size="compact" label="What must it do?">
                <TextInput value={form.function_text} maxLength={FUNCTION_MAX} disabled={busy}
                           onChange={(e) => setForm({ ...form, function_text: e.target.value })} autoFocus />
              </Field>
            )}
            <Field size="compact" label="How does it fail to do it?">
              <TextInput value={form.text} disabled={busy} onChange={(e) => setForm({ ...form, text: e.target.value })}
                         autoFocus={!newFunction} />
            </Field>
            {free.length > 0 && (
              <Checkbox checked={form.take} disabled={busy} onChange={(e) => setForm({ ...form, take: e.target.checked })}
                        label={free.length === 1 ? `Put its failure mode “${shorter(free[0].text, 60)}” under it`
                          : `Put its ${plural(free.length, "failure mode")} not under one yet under it`} />
            )}
            <div className="cluster flex-nowrap items-stretch justify-end">
              <button type="button" className="secondary" onClick={() => setForm(null)} disabled={busy}>Cancel</button>
              <button type="button" onClick={addNew} disabled={!formOk || busy}>Add to the list</button>
            </div>
            <p className="lp-sub text-muted sm">It is written, with its function, when you press Link.</p>
          </div>
        ) : (
          <div className="lp-newrow">
            <button type="button" className="link lp-newbtn" onClick={() => openForm(newFailureAt(shown.length ? shown : groups, direction))} disabled={busy}>
              New functional failure…
            </button>
          </div>
        ))}
      </div>
    </Modal>
  );
}
