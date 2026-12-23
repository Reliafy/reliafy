import { useMemo, useState } from "react";
import { addSeveralPositions, createModelFromParams, deleteModel, linkPositionModel, listModels, undoAddSeveral } from "../api.js";
import { saveErrorText } from "../confirm.js";
import { sameNamed } from "../explorerModels.js";
import { markFresh } from "../freshRows.js";
import { LIFE_UNITS, unitChoices, unitWordsOf } from "../lifeUnits.js";
import { addLabel, isBlank, partsDoneText, pastedParts, readParts, startRows, withRoom } from "../partsList.js";
import Button from "./ui/Button.jsx";
import { InlineError } from "./ui/Callout.jsx";
import { Select, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import Reason from "./ui/Reason.jsx";

const COLUMNS = [["name", "Part"], ["alpha", "Scale η"], ["beta", "Shape β"]];

// Add several… as a list: every part of a truck and its life in one table, typed or pasted, where each took a
// form of its own and its life another. One Add makes the positions, then a Weibull model for each row that has
// a scale and a shape, attached to it (the same calls as doing them one at a time). A life that can't be saved is
// named, and its part stays.
//   parent {id, name}   onDone({text, undo})   onChanged() the tree is read again   onClose()
export default function PartsList({ parent, onDone, onChanged, onClose }) {
  const [rows, setRows] = useState(startRows);
  const [unit, setUnit] = useState("hours");
  const [tried, setTried] = useState(false);
  const [busy, setBusy] = useState(null); // what it's doing, in words
  const [said, setSaid] = useState(null);
  const [error, setError] = useState(null);
  const { parts, problems } = useMemo(() => readParts(rows), [rows]);
  const wrong = Object.keys(problems).length;
  const type = (at, col, value) => {
    setRows((rs) => withRoom(rs.map((r, i) => (i === at ? { ...r, [col]: value } : r))));
    setSaid(null);
  };
  const paste = (at, col) => (e) => {
    const got = pastedParts(rows, e.clipboardData?.getData("text"), at, col);
    if (!got) return;
    e.preventDefault();
    setRows(got.rows);
    setSaid(got.left ? `${got.left} pasted ${got.left === 1 ? "cell" : "cells"} had no box to go in: past the third column, or the 100th part.` : null);
  };
  const undo = (ids, modelIds) => async () => {
    const out = await undoAddSeveral(ids);
    // The models went in with the parts, so they go with them; one used elsewhere since stays.
    await Promise.all(modelIds.map((id) => deleteModel(id).catch(() => null)));
    onChanged?.();
    return out.undone;
  };
  const submit = async (e) => {
    e.preventDefault();
    setTried(true);
    if (!parts.length || wrong || busy) return;
    setBusy("Adding the parts…");
    setError(null);
    try {
      const out = await addSeveralPositions({ parent_id: parent.id, names: parts.map((p) => p.name), dry_run: false });
      const made = new Map(out.positions.map((p) => [p.name.toLowerCase(), p.id]));
      markFresh(out.position_ids);
      const lives = parts.filter((p) => p.life && made.has(p.name.toLowerCase()));
      const saved = lives.length ? (await listModels().catch(() => ({}))).models || [] : [];
      const failed = [], modelIds = [];
      for (const [i, p] of lives.entries()) {
        setBusy(`Saving life ${i + 1} of ${lives.length}…`);
        try {
          const name = sameNamed(saved, p.name) ? `${p.name} (${parent.name})` : p.name;
          const model = await createModelFromParams(name, "weibull", [{ name: "alpha", value: p.life.alpha }, { name: "beta", value: p.life.beta }], { unit });
          modelIds.push(model.id);
          await linkPositionModel(made.get(p.name.toLowerCase()), { model_id: model.id, model_type: "model" });
        } catch (err) {
          failed.push({ name: p.name, why: saveErrorText(err, { offline: navigator.onLine === false }) });
        }
      }
      onDone({ text: partsDoneText({ added: out.position_ids.length, lives: lives.length - failed.length, skipped: out.skipped, failed }, parent.name),
               undo: undo(out.position_ids, modelIds) });
      onChanged?.();
    } catch (err) {
      setError(saveErrorText(err, { offline: navigator.onLine === false }));
      setBusy(null);
    }
  };
  return (
    <form className="td-fit-form stack gap-3" onSubmit={submit} aria-label={`Add a list of parts inside ${parent.name}`}>
      <p className="text-muted sm m-0">
        One part a row, typed or pasted from a spreadsheet. With a scale and a shape it gets that Weibull life (a constant rate: its
        MTBF and a shape of 1); leave them blank to add a life later.
      </p>
      <Field label="Lives in" size="compact">
        <Select value={unit} onChange={(e) => setUnit(e.target.value)} disabled={!!busy}>
          {unitChoices(LIFE_UNITS).map((u) => <option key={u.value} value={u.value}>{u.label}</option>)}
        </Select>
      </Field>
      <div className="maint-scroll parts-list">
        <table className="table">
          <thead>
            <tr>{COLUMNS.map(([c, label]) => (
              <th key={c} scope="col">{label}{c === "alpha" && <span className="th-unit">{unitWordsOf(unit)}</span>}</th>
            ))}</tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                {COLUMNS.map(([c, label]) => (
                  <td key={c}>
                    <TextInput size="compact" className="cell-input" inputMode={c === "name" ? undefined : "decimal"} value={r[c]} disabled={!!busy}
                               maxLength={c === "name" ? 200 : 40} aria-label={`${label}, row ${i + 1}`}
                               aria-invalid={(tried && problems[i]) ? true : undefined}
                               onChange={(e) => type(i, c, e.target.value)} onPaste={paste(i, c)} />
                    {c === "name" && tried && problems[i] && <span className="field-error td-sub">{problems[i]}</span>}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {said && <p className="text-muted sm m-0" role="status">{said}</p>}
      {error && <InlineError>{error}</InlineError>}
      <div className="actions items-stretch">
        <Button type="submit" size="sm" variant="primary" disabled={!parts.length || !!busy}>{busy || addLabel(parts)}</Button>
        <Button variant="secondary" size="sm" onClick={onClose} disabled={!!busy}>Cancel</Button>
      </div>
      {rows.every(isBlank) && <Reason>Name a part to add.</Reason>}
      {tried && wrong > 0 && <Reason>Put right the {wrong === 1 ? "row" : `${wrong} rows`} marked in the list.</Reason>}
    </form>
  );
}
