import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  addLibraryEntry, createLibrary, createModelFromLibrary, fitDatasetWithPrior, getDataset, getLibraryComponent, getLibraryRecord,
  listDatasets, listLibraries, updateLibrary,
} from "../api.js";
import { entryPath, libraryChoiceReady, libraryPath } from "../libraries.js";
import CovariateCalculator from "./CovariateCalculator.jsx";
import { covariatesToSave, missingInputs } from "../covariate.js";
import { useAppConfig } from "../ConfigProvider.jsx";
import Modal from "./Modal.jsx";
import FormModal from "./ui/FormModal.jsx";
import Button from "./ui/Button.jsx";
import ProTag from "./ProTag.jsx";
import { LibrariesProDialog, LIBRARIES_PRO_TITLE, useLibrariesLocked } from "./LibrariesPro.jsx";
import Field from "./ui/Field.jsx";
import { Checkbox, Select, TextArea, TextInput } from "./ui/Controls.jsx";
import {
  familyName, isComponentId, isLife, lifeWords, rangeText, sig,
} from "../libraryModels.js";
import Loading from "./ui/Loading.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import { ProLink } from "./ui/ProPrompt.jsx";

// The library's shared pieces: the two actions a handbook record has on its pages (Use as a model…
// and Use as a prior…), New library… / Edit…, and Add to library…. Picking a record inside a dialog is "Pick a library record" (LibraryRecordPicker.jsx), a modal of its own.

// The record's covariates (a pipe's length, the clock, the demands a year, a handbook part's
// environment...), read from its page: {inputs, values, setValues, ready, missing}. One state for the
// dialogs that use a record (Use as a model…, Use as a prior…, the Fit dialog's record prior).
export function useRecordCovariates(recordId, start = null) {
  const [inputs, setInputs] = useState(null);
  const [values, setValues] = useState({});
  useEffect(() => {
    let live = true;
    if (!recordId) { setInputs(null); return undefined; }
    setInputs(null);
    (isComponentId(recordId) ? getLibraryComponent(recordId) : getLibraryRecord(recordId)).then((d) => {
      if (!live) return;
      const ins = (isComponentId(recordId) ? d.inputs : d.covariates) || [];
      setInputs(ins);
      setValues(Object.fromEntries(ins.map((i) => [i.key, start?.[i.key] != null ? String(start[i.key]) : ""])));
    }, () => live && setInputs([]));
    return () => { live = false; };
  }, [recordId]); // eslint-disable-line react-hooks/exhaustive-deps
  const missing = inputs ? missingInputs(inputs, values) : [];
  return { inputs, values, setValues, ready: inputs !== null, missing, toSave: covariatesToSave(inputs || [], values) };
}

// A record's covariates with its rate under them, in a dialog: the shared calculator, or nothing when
// the record has none.
export function RecordCovariatesField({ recordId, cov, idPrefix = "rc" }) {
  if (!cov.ready) return <Loading inline as="p" label="Reading its covariates…" />;
  if (!cov.inputs.length) return null;
  return (
    <div className="lib-cov" role="group" aria-label="Its covariates">
      <p className="rw-fhelp text-muted xs">What it needs before it gives a rate. Left blank, a covariate takes its default; one with no default is needed.</p>
      <CovariateCalculator recordId={recordId} inputs={cov.inputs} values={cov.values} onChange={cov.setValues} idPrefix={idPrefix} stacked />
    </div>
  );
}

// Use as a model…: the record saved to the user's models (a rate → an exponential, cited), under its
// covariates (every one it needs: to fix some at a position and set the rest in an RBD, attach it
// from the Explorer's Life model › From the data library… instead).
export function UseAsModelDialog({ record, onClose }) {
  const navigate = useNavigate();
  const [name, setName] = useState(`${record.label} (${record.source})`);
  const cov = useRecordCovariates(isLife(record) ? null : record.id);
  const save = async () => {
    const model = await createModelFromLibrary(record.id, name.trim(), null, cov.toSave);
    navigate(`/models/m/${model.id}`);
  };
  const why = !isLife(record) && !cov.ready ? "Reading its covariates…"
    : !isLife(record) && cov.missing.length ? `Give ${cov.missing.map((i) => i.label).join(", ")}.`
      : !name.trim() ? "Give the model a name." : null;
  return (
    <FormModal title="Use as a model" onClose={onClose} className="cov-modal" submitLabel="Save the model"
               canSubmit={!why} missing={why} onSubmit={save}>
      {isComponentId(record.id) ? (
        <p className="rw-fhelp text-muted xs">
          Saves an exponential model at the component’s constant rate over the period below: its failure modes as
          competing risks, −ln(R) ÷ the calendar hours. The modes’ 5–95% range across plants is the interval. The
          component and the covariates are named on the model.
        </p>
      ) : isLife(record) ? (
        <p className="rw-fhelp text-muted xs">
          Saves a {familyName(record.family || record.distribution?.family)} model with the record’s parameters
          {record.params ? ` (${lifeWords({ family: record.family, params: record.params, level: record.level }, record.units)})` : ""},
          its bounds as the interval. The record and its library are named on the model.
        </p>
      ) : (
        <p className="rw-fhelp text-muted xs">
          Saves an exponential model at the record’s mean rate ({sig(record.mean)} {record.units}) under the covariates
          below. Where the source gives a spread (a gamma or lognormal across plants), the model keeps it, so its page
          shows the 5–95% range ({rangeText(record)}, scaled by the covariates): the source’s spread, not a fit’s
          confidence. The record and the covariates are named on the model.
        </p>
      )}
      {!isLife(record) && <RecordCovariatesField recordId={record.id} cov={cov} idPrefix="use" />}
      {cov.missing.length > 0 && <p className="field-error">Give {cov.missing.map((i) => i.label).join(", ")}.</p>}
      <Field label="Name"><TextInput value={name} onChange={(e) => setName(e.target.value)} /></Field>
    </FormModal>
  );
}

// Use as a prior…: which data to fit: a position (the Explorer's Fit dialog, prefilled) or one of
// the user's datasets (fitted here and saved as a model).
export function UseAsPriorDialog({ record, onClose }) {
  const navigate = useNavigate();
  const { maintenance } = useAppConfig();
  const [target, setTarget] = useState(maintenance ? "position" : "dataset");
  const [datasets, setDatasets] = useState(null);
  const [datasetId, setDatasetId] = useState("");
  const [columns, setColumns] = useState([]);
  const [timeCol, setTimeCol] = useState("");
  const [censorCol, setCensorCol] = useState("");
  const life = isLife(record);
  const family = record.family || record.distribution?.family;
  const [unit, setUnit] = useState(life && record.units ? String(record.units).toLowerCase() : "hours");
  const [distribution, setDistribution] = useState(life ? family : "exponential");
  const [result, setResult] = useState(null);
  useEffect(() => { listDatasets().then((d) => setDatasets(Array.isArray(d) ? d : d.datasets || []), () => setDatasets([])); }, []);
  useEffect(() => {
    if (!datasetId) return;
    getDataset(datasetId).then((d) => {
      const cols = (d.columns || d.preview?.columns || []).map((c) => (typeof c === "string" ? c : c.name)).filter(Boolean);
      setColumns(cols);
      setTimeCol(cols[0] || "");
      setCensorCol(cols[1] || "");
    }, () => setColumns([]));
  }, [datasetId]);
  const cov = useRecordCovariates(life ? null : record.id);
  const body = { dataset_id: datasetId, time_column: timeCol, censor_column: censorCol || null, unit, distribution,
    prior: { kind: "library", record_id: record.id, ...(Object.keys(cov.toSave).length ? { covariates: cov.toSave } : {}) } };
  const covSig = JSON.stringify(cov.toSave);
  useEffect(() => {
    if (target !== "dataset" || !datasetId || !timeCol) { setResult(null); return undefined; }
    let live = true;
    const t = setTimeout(() => fitDatasetWithPrior(body).then((d) => live && setResult(d), (e) => live && setResult({ refused: e.message })), 300);
    return () => { live = false; clearTimeout(t); };
  }, [target, datasetId, timeCol, censorCol, unit, distribution, covSig]); // eslint-disable-line react-hooks/exhaustive-deps
  const go = async () => {
    if (target === "position") {
      const c = Object.keys(cov.toSave).length ? `&fit_prior_cov=${encodeURIComponent(JSON.stringify(cov.toSave))}` : "";
      navigate(`/asset-register/explorer?arrange=positions&tab=models&fit_prior=${encodeURIComponent(record.id)}${c}`);
      return;
    }
    const model = await fitDatasetWithPrior({ ...body, save: true });
    navigate(`/models/m/${model.id}`);
  };
  const why = cov.missing.length ? `Give ${cov.missing.map((i) => i.label).join(", ")}.`
    : target !== "dataset" ? null
      : !datasetId ? "Pick one of your datasets to fit."
        : !result ? "Fitting it with the prior…"
          : !result.can_save ? "This fit can't be saved: see why above." : null;
  return (
    <FormModal title="Use as a prior" onClose={onClose} className="cov-modal" canSubmit={!why} missing={why} onSubmit={go}
               submitLabel={target === "position" ? "Pick the position…" : "Save as a model"}>
      <p className="rw-fhelp text-muted xs">
        {life
          ? `The record’s ${familyName(family)} is the prior (each parameter about its value${record.params?.some((p) => p.ci) ? ", between its bounds" : ", within about 30%"}); your own failures and running units move it.`
          : "The record’s distribution is the prior, under its covariates; your own failures and running units move it."}
      </p>
      {!life && <RecordCovariatesField recordId={record.id} cov={cov} idPrefix="prior" />}
      <Field label="Fit">
        <Select aria-label="Fit" value={target} onChange={(e) => setTarget(e.target.value)}>
          {maintenance && <option value="position">A position’s history (in the Explorer)</option>}
          <option value="dataset">One of my datasets</option>
        </Select>
      </Field>
      {target === "dataset" && (
        <>
          <Field label="Dataset">
            <Select aria-label="Dataset" value={datasetId} onChange={(e) => setDatasetId(e.target.value)}>
              <option value="">{datasets === null ? "Loading…" : "Pick a dataset"}</option>
              {(datasets || []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
            </Select>
          </Field>
          {columns.length > 0 && (
            <div className="fit2-pair">
              <Select aria-label="Time column" value={timeCol} onChange={(e) => setTimeCol(e.target.value)}>{columns.map((c) => <option key={c} value={c}>{c}</option>)}</Select>
              <Select aria-label="Censor column (0 failed, 1 still running)" value={censorCol} onChange={(e) => setCensorCol(e.target.value)}>
                <option value="">None: every row failed</option>{columns.map((c) => <option key={c} value={c}>{c}</option>)}
              </Select>
              <Select aria-label="The times' unit" value={unit} onChange={(e) => setUnit(e.target.value)}>
                {["hours", "days", "weeks", "months", "years"].map((x) => <option key={x} value={x}>{x}</option>)}
              </Select>
              {life ? (
                <Select aria-label="Distribution" value={family} disabled>
                  <option value={family}>{familyName(family)} (the record’s)</option>
                </Select>
              ) : (
                <Select aria-label="Distribution" value={distribution} onChange={(e) => setDistribution(e.target.value)}>
                  <option value="exponential">Exponential (the record's prior exactly)</option><option value="weibull">Weibull</option><option value="lognormal">Lognormal</option>
                </Select>
              )}
            </div>
          )}
          {result?.refused && <p className="field-error" role="alert">{result.refused}</p>}
          {result && !result.refused && <p className="ml-lead" role="status">{result.words}</p>}
        </>
      )}
    </FormModal>
  );
}


// New library… / Edit…: a name, one line on what it holds, where its contents come from (source and
// citation) and notes. ``library``: the one to edit (none: create). A refusal at the Free plan's
// limit shows its words with the upgrade link.
export function LibraryFormDialog({ library = null, onClose, onDone }) {
  // Making a library is Pro: without it, New library… opens the upgrade prompt instead.
  const locked = useLibrariesLocked();
  if (locked && !library) return <LibrariesProDialog onClose={onClose} />;
  return <LibraryForm library={library} onClose={onClose} onDone={onDone} />;
}

function LibraryForm({ library, onClose, onDone }) {
  const [name, setName] = useState(library?.name || "");
  const [description, setDescription] = useState(library?.description || "");
  const [source, setSource] = useState(library?.source || "");
  const [citation, setCitation] = useState(library?.citation || "");
  const [notes, setNotes] = useState(library?.notes || "");
  // A refusal (the Free plan's limit with its upgrade link) shows in the dialog.
  const save = async () => {
    const body = { name: name.trim(), description: description.trim(), source: source.trim(), citation: citation.trim(), notes: notes.trim() };
    onDone(library ? await updateLibrary(library.id, body) : await createLibrary(body));
  };
  return (
    <FormModal title={library ? "Edit library" : "New library"} onClose={onClose} onSubmit={save}
               submitLabel={library ? "Save" : "Create the library"} pendingLabel={library ? "Saving…" : "Creating…"}
               canSubmit={!!name.trim()} missing={name.trim() ? null : "Give the library a name."}>
      {!library && (
        <p className="rw-fhelp text-muted xs">
          A library holds copies of your datasets and models, to keep, share with other workspaces or publish. Add to it
          with <strong>Add to library…</strong> on a dataset’s page or in a model’s ⋯ menu.
        </p>
      )}
      <Field label="Name"><TextInput value={name} onChange={(e) => setName(e.target.value)} maxLength={120} autoFocus /></Field>
      <Field label="What it holds (one line)"><TextInput value={description} onChange={(e) => setDescription(e.target.value)} maxLength={300} /></Field>
      <Field label="Source" help="Where the data and models come from, e.g. a site, a test programme or a report.">
        <TextInput value={source} onChange={(e) => setSource(e.target.value)} maxLength={300} />
      </Field>
      <Field label="Citation" help="How to cite it. Needed to publish.">
        <TextInput value={citation} onChange={(e) => setCitation(e.target.value)} maxLength={1000} />
      </Field>
      <Field label="Notes" help="Shown on the library’s page.">
        <TextArea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={4000} />
      </Field>
    </FormModal>
  );
}

// Add to library…: a copy of a dataset or a model (any kind: fitted, from parameters, from a handbook
// or a prior) as it is now, into one of your libraries or a new one made here. Nothing is ever added
// automatically (Derryn, 9 Nov 2026). ``collection``: the model's ("models", "recurrent_models",
// "alt_models"); a dataset passes ``datasetId`` instead of ``modelId``, and ``models``: the models
// fitted to it (datasetModelsForLibrary), listed as ticked choices to go in with it.
export function AddToLibraryDialog({ onClose, ...props }) {
  // Adding to a library is Pro: without it, Add to library… opens the upgrade prompt instead.
  const locked = useLibrariesLocked();
  if (locked) return <LibrariesProDialog onClose={onClose} />;
  return <AddToLibrary onClose={onClose} {...props} />;
}

function AddToLibrary({ modelId = null, modelName = "", collection = "models", datasetId = null, datasetName = "", models = [], onClose, onDone }) {
  const [withModels, setWithModels] = useState(() => new Set(models.map((m) => m.id)));
  const [libs, setLibs] = useState(null);
  const [libraryId, setLibraryId] = useState("");
  const [newName, setNewName] = useState("");
  const [newDescription, setNewDescription] = useState("");
  const [source, setSource] = useState("");
  const [done, setDone] = useState(null);
  const name = datasetId ? datasetName : modelName;
  useEffect(() => {
    let live = true;
    listLibraries().then((d) => {
      if (!live) return;
      const mine = (d.libraries || []).filter((l) => l.relation === "yours" && l.can_edit && !l.builtin);
      setLibs(mine);
      setLibraryId(mine[0]?.id || "new");
    }, () => live && (setLibs([]), setLibraryId("new")));
    return () => { live = false; };
  }, []);
  const making = libraryId === "new";
  // A refusal (the Free plan's limit with its upgrade link) shows in the dialog.
  const save = async () => {
    let lib = (libs || []).find((l) => l.id === libraryId) || null;
    if (making) {
      lib = await createLibrary({ name: newName.trim(), description: newDescription.trim() });
      setLibs((xs) => [lib, ...(xs || [])]);
      setLibraryId(lib.id);
    }
    const from = source.trim() ? { source: source.trim() } : {};
    const out = await addLibraryEntry(lib.id, { ...(datasetId ? { dataset_id: datasetId } : { model_id: modelId, collection }), ...from });
    // The dataset's models the user left ticked go in after it; one already there is said, not fatal.
    const added = [], notAdded = [];
    for (const m of datasetId ? models.filter((x) => withModels.has(x.id)) : []) {
      try {
        await addLibraryEntry(lib.id, { model_id: m.id, collection: m.collection, ...from });
        added.push(m.name);
      } catch (e) {
        notAdded.push(`${m.name}: ${e.message || "not added"}`);
      }
    }
    setDone({ library: out.library || lib, entry: out.entry, added, notAdded });
    if (onDone) onDone(out, lib);
  };
  const why = libs === null ? "Reading your libraries…" : making && !newName.trim() ? "Give the new library a name." : null;
  if (done) return <AddedToLibraryDialog done={done} name={name} onClose={onClose} />;
  return (
    <FormModal title="Add to library" onClose={onClose} onSubmit={save} submitLabel="Add to the library" pendingLabel="Adding…"
               canSubmit={!why} missing={why}>
      {({ busy }) => (
        <>
          <p className="rw-fhelp text-muted xs">
            Adds <strong>{name || (datasetId ? "this dataset" : "this model")}</strong> to a library of yours. The library keeps
            a copy as it is now; later edits here don’t change it.
          </p>
          <Field label="Library">
            <Select aria-label="Library" value={libraryId} onChange={(e) => setLibraryId(e.target.value)} disabled={libs === null}>
              {libs === null && <option value="">Loading…</option>}
              {(libs || []).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
              <option value="new">New library…</option>
            </Select>
          </Field>
          {making && (
            <div className="fit2-pair">
              <TextInput aria-label="New library's name" placeholder="Library name" value={newName} onChange={(e) => setNewName(e.target.value)} maxLength={120} />
              <TextInput aria-label="New library's description" placeholder="What it holds (one line)" value={newDescription}
                         onChange={(e) => setNewDescription(e.target.value)} maxLength={300} />
            </div>
          )}
          <Field label="Where it came from" optional help="Kept with the entry, for whoever uses it next: whose records, and over what dates.">
            <TextInput value={source} onChange={(e) => setSource(e.target.value)} maxLength={300}
                       placeholder="e.g. Step chain changes at the city stations, 2023 to 2025" />
          </Field>
          {datasetId && models.length > 0 && (
            <Field as="fieldset" className="lib-model-pick" label="With its models" help="Each ticked model goes in as its own entry, so the next project gets the fit as well as the data.">
              {models.map((m) => (
                <Checkbox key={m.id} className="lib-model-choice" checked={withModels.has(m.id)} disabled={busy}
                          onChange={(e) => setWithModels((cur) => {
                            const next = new Set(cur);
                            if (e.target.checked) next.add(m.id); else next.delete(m.id);
                            return next;
                          })}
                          label={m.name} />
              ))}
            </Field>
          )}
        </>
      )}
    </FormModal>
  );
}

// What went in, once it's added: a link to the library and to the entry, and Done.
function AddedToLibraryDialog({ done, name, onClose }) {
  const { teams, workspace } = useWorkspace();
  const others = teams.filter((t) => t.id !== workspace);
  return (
    <Modal title="Add to library" onClose={onClose} footer={<Button onClick={onClose}>Done</Button>}>
      <p role="status" className="m-0">
        Added <strong>{done.entry?.name || name}</strong>
        {done.added?.length > 0 && <> and {done.added.length === 1 ? "its model" : `${done.added.length} of its models`}</>} to{" "}
        <Link to={libraryPath(done.library.id)} onClick={onClose}>{done.library.name}</Link>.
        {done.entry?.id && <>{" "}<Link to={entryPath(done.library.id, done.entry.id)} onClick={onClose}>Open the entry</Link>.</>}
        {done.notAdded?.length > 0 && <span className="field-error"> Not added: {done.notAdded.join("; ")}</span>}
      </p>
      {/* The way to a copy in a team's workspace: your libraries are listed in each of your teams. */}
      {others.length > 0 && (
        <p className="text-muted mb-0">
          {/* Named only from Personal: inside one client's team, the next client's name is no help. */}
          For a copy in {workspace === "personal" ? (others.length === 1 ? others[0].name : "one of your teams") : "another of your workspaces"},
          {" "}switch to it in the workspace menu, open
          this library under Libraries and choose Use this {done.entry?.type === "data" ? "data" : "model"}.
        </p>
      )}
    </Modal>
  );
}

// New dataset's "Also add to library": none (the default), one of your libraries, or New library… (named
// here, made when the data is saved: resolveLibraryChoice). ``value``: {libraryId, newName}.
export function LibraryChoice({ value, onChange, disabled = false }) {
  const locked = useLibrariesLocked();
  const [libs, setLibs] = useState(null);
  useEffect(() => {
    if (locked) return undefined;
    let live = true;
    listLibraries().then((d) => {
      if (live) setLibs((d.libraries || []).filter((l) => l.relation === "yours" && l.can_edit && !l.builtin));
    }, () => live && setLibs([]));
    return () => { live = false; };
  }, [locked]);
  const id = value?.libraryId || "";
  if (locked) {
    // Without Pro: say where the choice went, quietly, instead of a control that would be refused.
    return (
      <section className="stack gap-1-5" aria-label="Also add to a library">
        <p className="rw-fhelp text-muted xs">
          Also add to a library <ProTag always /> {LIBRARIES_PRO_TITLE}. <ProLink />
        </p>
      </section>
    );
  }
  // A library chosen before the list arrives (the library page's Upload data…) is kept and named once it does.
  const known = (libs || []).some((l) => l.id === id);
  return (
    <section className="stack gap-1-5" aria-label="Also add to a library">
      <Field label="Also add to library" optional help="The library keeps a copy of each dataset as it is now.">
        <Select aria-label="Also add to library" value={id} disabled={disabled}
                onChange={(e) => onChange({ ...value, libraryId: e.target.value })}>
          <option value="">No library</option>
          {id && id !== "new" && !known && <option value={id}>{libs === null ? "Loading…" : "This library"}</option>}
          {(libs || []).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
          <option value="new">New library…</option>
        </Select>
      </Field>
      {id === "new" && (
        <TextInput aria-label="New library's name" placeholder="Library name" value={value?.newName || ""} maxLength={120}
                   disabled={disabled} onChange={(e) => onChange({ ...value, newName: e.target.value })} />
      )}
    </section>
  );
}

// The library id to upload into for a LibraryChoice value: none, the one chosen, or a new library made now.
export async function resolveLibraryChoice(value) {
  const id = value?.libraryId || "";
  if (id !== "new") return id || null;
  const lib = await createLibrary({ name: (value.newName || "").trim() });
  return lib.id;
}

export { libraryChoiceReady };
