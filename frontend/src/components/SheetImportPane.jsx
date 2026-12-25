import { useEffect, useRef, useState } from "react";
import ImportPane from "./ImportPane.jsx";
import Select from "./Select.jsx";
import SheetColumnMapper from "./SheetColumnMapper.jsx";
import { importMaintenanceSheet, removeImportMapping, saveImportMapping, sheetColumns } from "../api.js";
import {
  ACCEPT, ANY, DATE_ORDERS, MAX_ROWS, changesSomething, codesToExplain, doneText, fittingProfile, kindOf, kindsShown, mappingOf, notReady,
  problemsTitle, rowsText, startFrom, unlisted, unsettledDate,
} from "../sheetImport.js";
import { formatCount } from "../format.js";
import { useWorkManagementOn } from "../ConfigProvider.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import { useViewOnly } from "./MaintenanceDoor.jsx";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import { TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import Fold from "./ui/Fold.jsx";
import Loading from "./ui/Loading.jsx";
import Section from "./ui/Section.jsx";
import "../views/Maintenance.css";
import "./SheetImportPane.css";

// Another system's sheet into Maintenance (ImportPane: a TablePane, not a dialog; `phone`: it takes
// the screen). Three steps:
//   file     what the sheet holds, and the file
//   columns  which column feeds which field, what its codes mean, how its dates are written: suggested
//            from the headings, or a mapping saved before; and keeping it by name for next time
//   check    every row checked by the server, nothing written: what it adds and what's already here, or
//            each problem by row and column. Then Import, all of it or nothing.
//
//   start      the kind of sheet to begin with (sheetImport.js KINDS)
//   subject    the heading's second part (the page's name, an asset's)
//   onDone(text, report)   it went in
const NEW = ""; // the mapping select's "suggested from the headings"

export default function SheetImportPane({ start = "history", subject, phone = false, onClose, onDone }) {
  const confirm = useConfirm();
  const viewOnly = useViewOnly(); // why nothing can come in here (a view-only team, a plan that ended), or null
  const [kind, setKind] = useState(start);
  const [file, setFile] = useState(null);
  const [step, setStep] = useState("file"); // file | columns | check
  const [reading, setReading] = useState(false);
  const [readError, setReadError] = useState(null);
  const [sheet, setSheet] = useState(null);
  const [form, setForm] = useState({ columns: {}, values: {}, dateFormat: "auto" });
  const [profileId, setProfileId] = useState(NEW);
  const [report, setReport] = useState(null); // the check's answer, or null when it found problems
  const [problems, setProblems] = useState(null); // {list, count}
  const what = kindOf(kind);

  const read = async (f) => {
    if (!f || reading) return;
    setReadError(null);
    setReading(true);
    try {
      const found = await sheetColumns(f, kind);
      const saved = fittingProfile(found);
      setFile(f);
      setSheet(found);
      setProfileId(saved?.id || NEW);
      setForm(startFrom(found, saved));
      setStep("columns");
    } catch (e) {
      setReadError(e.message);
    } finally {
      setReading(false);
    }
  };
  const useProfile = (id) => {
    setProfileId(id);
    setForm(startFrom(sheet, (sheet.profiles || []).find((p) => p.id === id) || null));
  };
  const profiles = sheet?.profiles || [];
  const setProfiles = (next) => setSheet((s) => ({ ...s, profiles: next }));
  const removeProfile = async () => {
    const p = profiles.find((x) => x.id === profileId);
    const gone = await confirm({
      title: `Remove the mapping “${p.name}”?`, body: "What was imported with it stays.",
      confirmLabel: "Remove the mapping", pendingLabel: "Removing…", failedWhat: "remove it", run: () => removeImportMapping(p.id),
    });
    if (!gone) return;
    setProfiles(profiles.filter((x) => x.id !== p.id));
    setProfileId(NEW);
  };

  const mapping = () => mappingOf(sheet, form);
  const check = async () => {
    setReport(null);
    setProblems(null);
    try {
      setReport(await importMaintenanceSheet(file, { kind, mapping: mapping(), dryRun: true }));
    } catch (e) {
      if (!e.data?.problems) throw e;
      setProblems({ list: e.data.problems, count: e.data.count });
    }
    setStep("check");
  };
  const send = async () => {
    const done = await importMaintenanceSheet(file, { kind, mapping: mapping(), dryRun: false });
    onDone(doneText(done), done);
  };

  const missing = step === "columns" ? notReady(sheet, form) : "";
  const steps = {
    file: { submitLabel: "Next", canSubmit: false, missing: viewOnly || (reading ? "Reading the file…" : "Choose the file to import."), onSubmit: async () => {} },
    columns: {
      submitLabel: "Check every row", pendingLabel: "Checking…", canSubmit: !missing, missing, onSubmit: check,
      note: "Nothing is imported yet.",
      onBack: () => { setFile(null); setSheet(null); setStep("file"); },
    },
    check: {
      submitLabel: "Import", pendingLabel: "Importing…", canSubmit: changesSomething(report),
      missing: problems ? "Fix the problems listed, then choose the file again." : "Nothing to import: it's all here already.",
      note: report ? "All of it goes in, or none of it." : null,
      onSubmit: send, onBack: () => setStep("columns"),
    },
  };

  return (
    <ImportPane title="Import a sheet" subject={subject} phone={phone} dirty={!!file} step={step} className="sheet-import"
                onClose={onClose} {...steps[step]}>
      {step === "file" && <FileStep kind={kind} setKind={setKind} what={what} reading={reading} error={readError} onFile={viewOnly ? null : read} />}
      {step === "columns" && sheet && (
        <ColumnsStep file={file} kind={kind} sheet={sheet} form={form} setForm={setForm} profileId={profileId} onProfile={useProfile}
                     onRemove={removeProfile} mapping={mapping}
                     onSaved={(p) => {
                       setProfiles([...profiles.filter((x) => x.id !== p.id), { ...p, fits: true, missing: [] }]
                         .sort((a, b) => a.name.localeCompare(b.name)));
                       setProfileId(p.id);
                     }} />
      )}
      {step === "check" && <CheckStep file={file} report={report} problems={problems} />}
    </ImportPane>
  );
}

function FileStep({ kind, setKind, what, reading, error, onFile }) {
  const input = useRef(null);
  const kinds = kindsShown(useWorkManagementOn());
  return (
    <div className="fit-step">
      <Field label="What the sheet holds" as="fieldset">
        <ChoiceChips label="What the sheet holds" options={kinds.map((k) => ({ value: k.id, label: k.label }))} value={kind} onChange={setKind} />
      </Field>
      <p className="text-muted import-pane-intro">{what.row} {what.note}</p>
      <p className="text-muted import-pane-intro">
        An export from another system works as it is: you say what its columns and codes mean. Every row is checked before
        anything is written, and the same sheet can be imported again: it adds only what&apos;s new. At most {formatCount(MAX_ROWS)} rows at a time.
      </p>
      {reading && <Loading inline as="p" label="Reading the file…" />}
      {error && <Callout tone="danger">{error}</Callout>}
      {onFile && <div className="dropzone" onClick={() => input.current?.click()} onDragOver={(e) => e.preventDefault()}
           onDrop={(e) => { e.preventDefault(); onFile(e.dataTransfer.files?.[0]); }}>
        <span className="dz-big">Drop an Excel workbook or a CSV file here or <strong>click to browse</strong></span>
        <span className="dz-hint">.xlsx (its first sheet) or .csv</span>
        <input ref={input} type="file" accept={ACCEPT} hidden aria-label="The sheet to import"
               onChange={(e) => { onFile(e.target.files?.[0]); e.target.value = ""; }} />
      </div>}
    </div>
  );
}

function ColumnsStep({ file, kind, sheet, form, setForm, profileId, onProfile, onRemove, mapping, onSaved }) {
  const set = (more) => setForm((f) => ({ ...f, ...more }));
  const fields = sheet.fields.map((f) => ({ id: f.name, label: f.label, help: f.help, group: f.group, required: (sheet.also_needs || []).includes(f.name) }));
  const headings = sheet.headings.map((h) => h.name);
  const rows = sheet.first_rows.map((r) => headings.map((h) => r[h] ?? ""));
  const groups = codesToExplain(sheet, form);
  const twoWays = unsettledDate(sheet, form);
  const dated = sheet.fields.some((f) => f.type === "date" && form.columns[f.name]);
  const profiles = sheet.profiles || [];
  return (
    <div className="fit-step">
      <p className="text-muted import-pane-lead">
        <b>{file?.name}</b> · {formatCount(sheet.rows)} row{sheet.rows === 1 ? "" : "s"}. Say which column holds what. A column no field uses is left out.
      </p>
      {profiles.length > 0 && (
        <div className="sheet-import-saved cluster items-start">
          <Field label="How to read it">
            <Select value={profileId} onChange={onProfile} options={[
              { value: NEW, label: "Suggested from the headings" },
              ...profiles.map((p) => ({ value: p.id, label: p.name, hint: p.fits ? "" : `The sheet has no ${p.missing.slice(0, 2).map((h) => `“${h}”`).join(" or ")}` })),
            ]} />
          </Field>
          {profileId !== NEW && <Button variant="ghost" onClick={onRemove}>Remove this mapping</Button>}
        </div>
      )}
      <SheetColumnMapper fields={fields} columns={headings} mapping={form.columns} requireOneOf={sheet.needs}
                         onChange={(columns) => set({ columns })} rows={rows} />
      {dated && (
        <Field label="How its dates are written" className="sheet-import-date"
               error={twoWays ? `“${twoWays}” could be two days. Say which way round they are.` : null}
               help="A date is the day in this workspace's time zone.">
          <Select value={form.dateFormat} onChange={(dateFormat) => set({ dateFormat })} options={DATE_ORDERS} />
        </Field>
      )}
      {groups.map((g) => (
        <Codes key={g.field.name} group={g}
               onMeaning={(code, meaning) => set({ values: withMeaning(form.values, g.field.name, code, meaning) })} />
      ))}
      <KeepMapping key={profileId} kind={kind} saved={profiles.find((p) => p.id === profileId) || null} mapping={mapping} onSaved={onSaved} />
    </div>
  );
}

// One code's meaning changed; "" takes it away (whatever case it was saved in).
function withMeaning(values, field, code, meaning) {
  const rest = Object.fromEntries(Object.entries(values[field] || {}).filter(([c]) => c.trim().toLowerCase() !== code.trim().toLowerCase()));
  return { ...values, [field]: meaning ? { ...rest, [code]: meaning } : rest };
}

// What a column's codes mean, a row each, and what any other code would mean.
function Codes({ group, onMeaning }) {
  const { field, heading, codes, more, any } = group;
  const answers = Object.entries(field.answers).map(([value, label]) => ({ value, label }));
  return (
    <Section title={`${field.label}: what the codes in “${heading}” mean`} className="xl-valuemap">
      <div className="xl-valuemap-grid">
        {codes.map((c) => (
          <div key={c.code} className={"xl-value" + (c.meaning ? "" : " unset")}>
            <span className="xl-value-raw" title={c.code}>{c.code} <span className="text-muted sm">×{formatCount(c.count)}</span></span>
            <Select value={c.meaning} onChange={(v) => onMeaning(c.code, v)} ariaLabel={`What ${c.code} means`}
                    options={[{ value: "", label: any ? "As any other code" : "Say what it means" }, ...answers]} />
            {c.auto && <span className="xl-auto">Auto</span>}
          </div>
        ))}
        <div className="xl-value">
          <span className="xl-value-raw">{more ? "Every code (too many to list)" : "Any other code"}</span>
          <Select value={any} onChange={(v) => onMeaning(ANY, v)} ariaLabel="What any other code means"
                  options={[{ value: "", label: "Refuse it, and say so" }, ...answers]} />
        </div>
      </div>
    </Section>
  );
}

// Keep how this sheet is read, by name, for the next one from the same system.
function KeepMapping({ kind, saved, mapping, onSaved }) {
  const [name, setName] = useState(saved?.name || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [mark, setMark] = useState(0);
  const live = useRef(true);
  useEffect(() => () => { live.current = false; }, []);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      onSaved(await saveImportMapping({ name, kind, ...mapping() }));
      if (live.current) setMark((x) => x + 1);
    } catch (e) {
      if (live.current) setError(e.message);
    } finally {
      if (live.current) setBusy(false);
    }
  };
  return (
    <div className="sheet-import-saved cluster items-start">
      <Field label="Keep this mapping as" optional saved={mark} error={error}
             help={saved ? "The same name changes the one saved; another name keeps both." : "Then the next export from the same system needs none of this."}>
        <TextInput value={name} maxLength={100} placeholder="Plant system, monthly export" onChange={(e) => setName(e.target.value)} />
      </Field>
      <Button variant="secondary" onClick={save} disabled={!name.trim() || busy}>{busy ? "Saving…" : "Save the mapping"}</Button>
    </div>
  );
}

function CheckStep({ file, report, problems }) {
  if (problems) {
    const rest = unlisted(problems.list, problems.count);
    return (
      <div className="fit-step">
        <p className="import-pane-lead" role="alert"><b>{file?.name}</b> · {problemsTitle(problems.count)}</p>
        <div className="maint-scroll sheet-import-problems">
          <table className="table">
            <thead><tr><th scope="col">Where</th><th scope="col">Column</th><th scope="col">What to fix</th></tr></thead>
            <tbody>
              {problems.list.map((p, i) => (
                <tr key={i}><td>{rowsText(p.rows)}</td><td>{p.column || "–"}</td><td>{p.text}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
        {rest > 0 && <p className="text-muted sm">And {formatCount(rest)} more. Fix these and check the sheet again.</p>}
        <p className="text-muted sm">If the rows are right and it&apos;s the reading that&apos;s wrong, go Back and change the columns, codes or dates.</p>
      </div>
    );
  }
  if (!report) return null;
  const notes = report.notes || [];
  const unused = report.read_as?.unused || [];
  return (
    <div className="fit-step">
      <p className="import-pane-lead" role="status"><b>{file?.name}</b> · every row checked.</p>
      <p className="sheet-import-sum"><b>{report.summary}</b></p>
      {report.needs_approval && <Callout tone="info" role={null}>Bringing it in needs approval: {report.needs_approval.who}. Nothing goes in until then.</Callout>}
      {notes.length > 0 && (
        <Fold title={notes.length === 1 ? "1 thing to know" : `${formatCount(notes.length)} things to know`} defaultOpen={notes.length <= 8}>
          <ul className="sheet-import-notes">{notes.map((t, i) => <li key={i}>{t}</li>)}</ul>
        </Fold>
      )}
      {unused.length > 0 && <p className="text-muted sm">Not read: {unused.join(", ")}.</p>}
    </div>
  );
}
