import { useEffect, useState } from "react";
import { addBackup } from "../api.js";
import { saveErrorText } from "../confirm.js";
import { SHARE, backupProblem, backupStart } from "../backup.js";
import { setWords } from "../redundancy.js";
import TablePane from "./TablePane.jsx";
import "./RedundancyPane.css";
import { TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import ChoiceTile from "./ui/ChoiceTile.jsx";
import Button from "./ui/Button.jsx";
import Loading from "./ui/Loading.jsx";

// Add a backup… on a position's ⋯ menu (Dec 2026, record SYS-J02), in the Explorer's table area
// beside the tree (no modal), like the Redundancy pane: how many in all, how they share, and the
// new positions' names (asked of the server: bulk_setup.backup_names), then Add. Adding copies the
// position beside it (what's inside it, its class and life models) and saves the set they make with
// it, in one action; the page's toast has Undo. A position already in a set adds to that set
// instead (its mode and how many are needed are kept; change them in Redundancy inside…).
//
//   position {id, name}   mark: its set on the tree (row.redundancy) or null
//   onAdded(answer)       added (the answer has `undo`)   phone, headingRef, onClose: TablePane's
//   readOnly              the reason it can't be changed (view only), or null
export default function BackupPane({ position, mark = null, phone = false, headingRef = null, onClose, onAdded, readOnly = null }) {
  const start = backupStart(mark);
  const [total, setTotal] = useState(start.total);
  const [mode, setMode] = useState(start.mode);
  const [look, setLook] = useState(null); // the dry run: {names, copies_inside, set}
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);
  const have = mark?.n || 1;
  const problem = readOnly || backupProblem(total, have);

  // The names, asked again as how many or how they share changes (nothing is saved).
  useEffect(() => {
    if (backupProblem(total, have)) { setLook(null); return undefined; }
    let live = true;
    const t = setTimeout(() => {
      addBackup(position.id, { total: Number(total), mode, dryRun: true })
        .then((r) => { if (live) { setLook(r); setFailed(null); } },
              (e) => { if (live) { setLook(null); setFailed(saveErrorText(e, { offline: navigator.onLine === false })); } });
    }, 200);
    return () => { live = false; clearTimeout(t); };
  }, [position.id, total, mode, have]);

  const add = async () => {
    if (problem || busy) return;
    setBusy(true);
    setFailed(null);
    try {
      onAdded?.(await addBackup(position.id, { total: Number(total), mode, dryRun: false }));
    } catch (e) {
      setFailed(saveErrorText(e, { offline: navigator.onLine === false }));
      setBusy(false);
    }
  };

  return (
    <TablePane title="Add a backup" subject={position.name} phone={phone} busy={busy} headingRef={headingRef}
               onClose={onClose} className="redundancy-pane">
      <form className="redundancy" onSubmit={(e) => { e.preventDefault(); add(); }}>
        <p className="text-muted sm redundancy-intro wrap-anywhere">
          {mark
            ? `${position.name} is in ${mark.name || "a redundancy set"} (${setWords(mark)}). More copies join that set.`
            : `Copies of ${position.name} beside it, with the same class and life models, saved as a redundancy set with it.`}
        </p>
        <div className="redundancy-fields">
          <Field label="How many in all" className="redundancy-field"
                 help={mark ? `${have} in the set now` : `${position.name} and its backups`}>
            <TextInput type="number" inputMode="numeric" min={have + 1} max={12} step="1" className="redundancy-k"
                       value={total} disabled={busy} onChange={(e) => setTotal(e.target.value)} />
          </Field>
        </div>
        {!mark && (
          <div className="redundancy-mode">
            <p className="redundancy-mode-h" id="backup-mode-h">How they share</p>
            <ChoiceTile size="sm" labelledBy="backup-mode-h" value={mode} disabled={busy} onChange={setMode}
                        options={SHARE} />
          </div>
        )}
        <section aria-label="New positions">
          <p className="redundancy-mode-h">New positions</p>
          {look ? (
            <>
              <p className="m-0 wrap-anywhere">{look.names.join(", ")}</p>
              <p className="text-muted sm m-0 wrap-anywhere">
                {look.copies_inside ? `Each a copy of ${position.name} with everything inside it.` : `Each a copy of ${position.name}.`}
              </p>
            </>
          ) : !backupProblem(total, have) && !failed ? <Loading inline as="p" label="Naming them…" /> : null}
        </section>
        {failed && <p className="field-error" role="alert">{failed}</p>}
        <div className="actions items-stretch">
          <Button variant="secondary" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button type="submit" disabled={!!problem || busy || !look} reason={problem}>
            {busy ? "Adding…" : "Add"}
          </Button>
        </div>
      </form>
    </TablePane>
  );
}
