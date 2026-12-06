import { useEffect, useState } from "react";
import { createRedundancyGroup, getRedundancyInside, retireRedundancyGroup, updateRedundancyGroup } from "../api.js";
import { saveErrorText } from "../confirm.js";
import { STANDBY_KINDS, blankDraft, draftBody, draftFrom, draftProblems, setWords } from "../redundancy.js";
import { useConfirm } from "./ConfirmProvider.jsx";
import TablePane from "./TablePane.jsx";
import "./RedundancyPane.css";
import { Checkbox, Select, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import Loading from "./ui/Loading.jsx";
import ChoiceTile from "./ui/ChoiceTile.jsx";
import { RowMore } from "./LibRows.jsx";
import { rowOpenProps } from "../rowLinks.js";

// Redundancy inside a position, in the Explorer's table area beside the tree (Derryn, 12 Nov 2026;
// no modal): the positions inside it that back each other up, as sets. Each set is either "any k of
// them can do the job" (all running) or duty and standby (the others wait: cold, warm or hot, with
// the chance a waiting one starts, and how fast a warm one ages). Build from what's inside wires
// them as redundancy; a diagram still in series is rewired by Rebuild. Saved as events
// (group.created / updated / member_added / member_removed / standby_set / retired).
//
//   position {id, name}    phone, headingRef, onClose, onDirty: TablePane's
//   onChanged(text)        a set was saved or removed (the tree's badges are read again)
//   onRebuild              where the position has a built RBD: rebuild it with the sets (else null)
//   readOnly               the reason it can't be changed (view only), or null

export default function RedundancyPane({ position, phone = false, headingRef = null, onClose, onDirty, onChanged,
  onRebuild = null, readOnly = null }) {
  const confirm = useConfirm();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [draft, setDraft] = useState(null);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(null);
  const [n, setN] = useState(0);

  useEffect(() => {
    getRedundancyInside(position.id).then((d) => {
      setData(d);
      // Nothing marked yet: the form is open, so the first set is a few ticks away.
      if (!d.sets.length && !readOnly) setDraft((x) => x || blankDraft());
    }, (e) => setError(e));
  }, [position.id, n]); // eslint-disable-line react-hooks/exhaustive-deps

  const edit = (d) => {
    setDraft(d);
    setFailed(null);
    onDirty?.(!!d);
  };
  const was = draft?.id ? data?.sets.find((s) => s.id === draft.id) : null;
  const problems = draft ? draftProblems(draft) : [];
  const save = async () => {
    setSaving(true);
    setFailed(null);
    try {
      const made = was ? await updateRedundancyGroup(was.id, draftBody(draft, was))
        : await createRedundancyGroup(draftBody(draft));
      edit(null);
      setN((x) => x + 1);
      onChanged?.(`${was ? "Saved" : "Marked"} ${made.name}: ${setWords(made)}.`);
    } catch (e) {
      setFailed(saveErrorText(e, { offline: navigator.onLine === false }));
    } finally {
      setSaving(false);
    }
  };
  const remove = async (set) => {
    const ok = await confirm({ title: `Remove the set ${set.name}?`, body: "Its positions stop backing each other up in RBDs " +
      "built from the tree from now on. The set stays in the history.", confirmLabel: "Remove the set" });
    if (!ok) return;
    try {
      await retireRedundancyGroup(set.id);
      if (draft?.id === set.id) edit(null);
      setN((x) => x + 1);
      onChanged?.(`Removed the set ${set.name}.`);
    } catch (e) {
      setFailed(saveErrorText(e, { offline: navigator.onLine === false }));
    }
  };

  const kids = data?.children || [];
  const inOther = (c) => c.set_id && c.set_id !== draft?.id;
  const setName = (id) => data?.sets.find((s) => s.id === id)?.name || "another set";
  const toggle = (id) => {
    const members = draft.members.includes(id) ? draft.members.filter((x) => x !== id) : [...draft.members, id];
    edit({ ...draft, members, k: Math.min(Number(draft.k) || 1, Math.max(members.length - (draft.mode === "standby" ? 1 : 0), 1)) });
  };
  const set = (key) => (e) => edit({ ...draft, [key]: e.target.value });

  return (
    <TablePane title="Redundancy" subject={position.name} phone={phone} busy={saving} headingRef={headingRef}
               onClose={onClose} className="redundancy-pane">
      <div className="redundancy">
        <p className="text-muted sm redundancy-intro wrap-anywhere">
          Mark the positions inside {position.name} that back each other up. An RBD built from what&apos;s inside wires
          each set as redundancy (any k of n, or duty and standby), never in series.
        </p>
        {error && <p className="field-error" role="alert">The positions inside didn&apos;t load: {error.message}</p>}
        {!data && !error && <Loading inline as="p" label="Reading the positions inside…" />}
        {data && kids.length < 2 && (
          <p className="text-muted sm wrap-anywhere m-0">{position.name} has {kids.length ? "one position" : "no positions"} inside: a set needs two or more.</p>
        )}
        {data && data.sets.length > 0 && (
          <ul className="redundancy-sets" aria-label="Redundancy sets">
            {data.sets.map((s) => (
              <li key={s.id} className={"redundancy-set" + (draft?.id === s.id ? " is-editing" : "")}
                  {...(readOnly || saving ? {} : rowOpenProps(() => edit(draftFrom(s))))}>
                <div className="redundancy-set-main">
                  <b className="redundancy-set-name">{s.name}</b>
                  <span className="redundancy-set-how">{setWords(s)}</span>
                  <span className="text-muted xs redundancy-set-members wrap-anywhere">{s.members.map((m) => m.name).join(" · ")}
                    {s.outside?.length ? ` (and ${s.outside.map((m) => m.name).join(", ")}, elsewhere)` : ""}</span>
                </div>
                {!readOnly && (
                  <div className="redundancy-set-tools cluster inline-flex items-stretch gap-1-5">
                    <RowMore name={s.name} deleteLabel="Remove…" deleteReason={saving ? "Saving…" : undefined} onDelete={() => remove(s)}
                             actions={[{ id: "edit", label: "Edit…", disabled: saving, reason: saving ? "Saving…" : undefined, onSelect: () => edit(draftFrom(s)) }]} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
        {data && !draft && !readOnly && kids.length >= 2 && (
          <div className="actions items-stretch">
            <button type="button" className="secondary" onClick={() => edit(blankDraft())}>New set</button>
            {onRebuild && data.sets.length > 0 && (
              <button type="button" className="ghost" onClick={onRebuild}>Rebuild the RBD with these sets…</button>
            )}
          </div>
        )}
        {data && draft && kids.length >= 2 && (
          <section className="redundancy-form" aria-label={was ? `Edit ${was.name}` : "New redundancy set"}>
            <h3 className="redundancy-form-title">{was ? `Edit ${was.name}` : "New set"}</h3>
            <fieldset className="redundancy-members">
              <legend>Which positions back each other up</legend>
              {kids.map((c) => (
                <Checkbox key={c.id} className="redundancy-member"
                          checked={draft.members.includes(c.id)} disabled={!!inOther(c)}
                          onChange={() => toggle(c.id)}
                          label={<>
                            <span>{c.name}</span>
                            {inOther(c) && <small className="text-muted sm wrap-anywhere">in {setName(c.set_id)}</small>}
                          </>} />
              ))}
            </fieldset>
            <div className="redundancy-mode">
              <p className="redundancy-mode-h" id="redundancy-mode-h">How they back each other up</p>
              <ChoiceTile size="sm" labelledBy="redundancy-mode-h" value={draft.mode}
                          onChange={(mode) => edit({ ...draft, mode })}
                          options={[
                            { value: "active", title: "Any of them can do the job", body: "all running at once" },
                            { value: "standby", title: "Duty and standby", body: "the others wait to take over" },
                          ]} />
            </div>
            <div className="redundancy-fields">
              <Field label={draft.mode === "standby" ? "Running at once" : "Needed at once"} className="redundancy-field"
                     help={`of the ${draft.members.length || "ticked"} (${draft.mode === "standby" ? "the rest wait"
                       : draft.members.length && Number(draft.k) >= draft.members.length ? "every one needed" : "the rest are spare capacity"})`}>
                <TextInput type="number" inputMode="numeric" min="1" step="1" max={Math.max(draft.members.length - (draft.mode === "standby" ? 1 : 0), 1)}
                           className="redundancy-k" value={draft.k} onChange={set("k")} />
              </Field>
              {draft.mode === "standby" && (
                <>
                  <Field label="While it waits" className="redundancy-field"
                         help={STANDBY_KINDS.find((k) => k.value === draft.standby)?.help}>
                    <Select value={draft.standby} onChange={set("standby")}>
                      {STANDBY_KINDS.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
                    </Select>
                  </Field>
                  {draft.standby === "cold" && (
                    <Field label="Starts when switched in" className="redundancy-field"
                           help="The chance a waiting one starts. Blank: it always does.">
                      <QuantityInput type="text" unit="%" chars={4} value={draft.start} placeholder="100"
                                     onChange={(v) => edit({ ...draft, start: v })} />
                    </Field>
                  )}
                  {draft.standby === "warm" && (
                    <Field label="Ages while waiting" className="redundancy-field"
                           help={`Blank: the RBD draws the set as any ${draft.k} of ${draft.members.length || "n"}, taking turns.`}>
                      <QuantityInput type="text" unit="% of running" chars={6} value={draft.ages} placeholder="needed"
                                     onChange={(v) => edit({ ...draft, ages: v })} />
                    </Field>
                  )}
                </>
              )}
              <Field label="Name" optional className="redundancy-field">
                <TextInput value={draft.name} maxLength={200} placeholder="e.g. Duty / standby pumps" onChange={set("name")} />
              </Field>
            </div>
            {problems.length > 0 && draft.members.length > 0 && <p className="text-muted sm wrap-anywhere m-0" role="status">{problems[0]}</p>}
            {failed && <p className="field-error" role="alert">{failed}</p>}
            <div className="actions items-stretch">
              <button type="button" className="primary" onClick={save} disabled={saving || problems.length > 0}>
                {saving ? "Saving…" : was ? "Save the set" : "Mark the set"}
              </button>
              <button type="button" className="ghost" onClick={() => edit(null)} disabled={saving}>Cancel</button>
            </div>
          </section>
        )}
        {readOnly && <p className="text-muted sm wrap-anywhere m-0">{readOnly}</p>}
      </div>
    </TablePane>
  );
}
