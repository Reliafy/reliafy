import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { adjustModel } from "../api.js";
import Field from "./ui/Field.jsx";
import { TextInput } from "./ui/Controls.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import { saveErrorText } from "../confirm.js";
import { adjustRequest, boundsWords, canScaleLife, compareRows, ratioWords, reasonKept, scaleWords } from "../modelAdjust.js";
import "./AdjustModelPanel.css";

// "Adjust for conditions…": a life model for harsher or milder conditions, as a new saved model, the
// original left as it is. By a known hazard ratio, by how many times as long it lasts (an assumed
// acceleration factor), or by the two temperatures of an ageing test, which give that factor. The work
// in a pane, never a modal: the Explorer's table pane (wrapped in TablePane) or the model page's body.
// As the number is typed it shows B10 and mean life before and after, their 90% one-sided lower bounds
// (SurPyval's, the factor held fixed) and what it assumes (the same shape).
//
//   model      {id, name, results}   the model to adjust
//   onSaved(doc, text)   the new model saved          onCancel   leave it, nothing saved
//   onDirty(bool), onSaving(bool)   for the pane's "leave it?" (optional)
//   saveLabel  the button's words      children  more controls above the buttons (where it's used)
//   extraSave  (doc) => Promise<string|void>: more to do once saved (link it at a position)
export default function AdjustModelPanel({ model, onSaved, onCancel, onDirty, onSaving, saveLabel = "Save the adjusted model",
  extraSave = null, children = null }) {
  const scalable = canScaleLife(model?.results);
  const [mode, setMode] = useState("hr");
  const [hr, setHr] = useState("1.5");
  const [scale, setScale] = useState("");
  const [heat, setHeat] = useState({ tested: "", used: "", times: "2", step: "10" });
  const [reason, setReason] = useState("");
  const [name, setName] = useState("");
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(null);
  const ask = adjustRequest(mode, { hr, life: scale, temperature: heat }[mode]);
  const asked = ask.error ? null : JSON.stringify({ hazardRatio: ask.hazardRatio, lifeScale: ask.lifeScale });
  const seq = useRef(0);

  useEffect(() => {
    if (!asked || !model?.id) { setPreview(null); return undefined; }
    const n = ++seq.current;
    const t = setTimeout(() => {
      adjustModel(model.id, JSON.parse(asked)).then((p) => {
        if (n !== seq.current) return;
        setPreview(p);
        setError(null);
      }, (e) => n === seq.current && (setPreview(null), setError(e.message)));
    }, 250);
    return () => clearTimeout(t);
  }, [asked, model?.id]);

  const touch = () => onDirty?.(true);
  const typed = (set) => (e) => { set(e.target.value); touch(); };
  const setTemp = (key) => (text) => { setHeat((h) => ({ ...h, [key]: text })); touch(); };
  const rows = compareRows(preview);
  const save = async () => {
    if (!asked) return;
    setSaving(true);
    onSaving?.(true);
    setFailed(null);
    try {
      const doc = await adjustModel(model.id, {
        ...JSON.parse(asked), name: name.trim() || null, reason: reasonKept(ask.reason, reason), save: true,
      });
      const more = extraSave ? await extraSave(doc) : null;
      onSaving?.(false);
      onDirty?.(false);
      onSaved(doc, more || `Saved ${doc.name}. ${model.name} is unchanged.`);
    } catch (e) {
      setSaving(false);
      onSaving?.(false);
      setFailed(saveErrorText(e, { offline: navigator.onLine === false }));
    }
  };

  return (
    <div className="adj">
      <p className="rw-fhelp text-muted xs">
        A copy of {model?.name || "this model"} for conditions that are harsher or milder than the ones it came from.
        It is saved as a new model; {model?.name || "the original"} stays as it is.
      </p>
      {scalable ? (
        <SegmentedControl className="adj-ways" label="Adjust by" value={mode} onChange={(v) => { setMode(v); touch(); }}
                          options={[{ value: "hr", label: "Hazard ratio" }, { value: "life", label: "How long it lasts" },
                                    { value: "temperature", label: "Temperature" }]} />
      ) : (
        <p className="adj-quiet text-muted sm">
          Give a hazard ratio. A Beta model’s lives run from 0 to 1, so they can’t be made longer or shorter.
        </p>
      )}
      {mode === "hr" && (
        <Field label="Hazard ratio" error={ask.error && !ask.waiting ? ask.error : null}
               help="1.5 is 1.5 times the hazard at every age (harsher); 0.8 is milder.">
          <TextInput inputMode="decimal" value={hr} onChange={typed(setHr)} />
        </Field>
      )}
      {mode === "life" && (
        <Field label="Here it lasts" error={ask.error && !ask.waiting ? ask.error : null}
               help="0.67 is about 2/3 as long. An acceleration factor of 8 is 8 times as long in use as in the test.">
          <QuantityInput label="How many times as long it lasts" type="text" suffix="times as long" value={scale}
                         onChange={(text) => { setScale(text); touch(); }} />
        </Field>
      )}
      {mode === "temperature" && (
        <>
          <div className="cluster items-start">
            <Field label="Tested at">
              <QuantityInput label="Tested at" type="text" suffix="°C" value={heat.tested} onChange={setTemp("tested")} />
            </Field>
            <Field label="Used at">
              <QuantityInput label="Used at" type="text" suffix="°C" value={heat.used} onChange={setTemp("used")} />
            </Field>
            <Field label="Rate multiplies by">
              <QuantityInput label="Rate multiplies by" type="text" suffix="times" value={heat.times} onChange={setTemp("times")} />
            </Field>
            <Field label="For every">
              <QuantityInput label="For every" type="text" suffix="°C" value={heat.step} onChange={setTemp("step")} />
            </Field>
          </div>
          {ask.error && !ask.waiting ? <p className="field-error" role="alert">{ask.error}</p> : (
            <p className="adj-quiet text-muted sm">
              Twice for every 10 °C is the usual assumption for ageing tests. It is an assumption: a test at two or more
              temperatures, fitted as <Link to="/models/alt/new">accelerated life</Link>, measures it.
            </p>
          )}
        </>
      )}
      {error && <p className="field-error" role="alert">{error}</p>}
      {preview && (
        <div className="adj-result stack" role="status">
          <p className="adj-answer">
            {preview.total_life_scale != null ? scaleWords(preview.life_scale, preview.unit) : ratioWords(preview.hazard_ratio)}
          </p>
          <div className="maint-scroll">
            <table className="table table-numbers" aria-label="Now and adjusted">
              <thead>
                <tr><th scope="col" /><th scope="col">Now</th><th scope="col">Adjusted</th><th scope="col">Change</th></tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}><th scope="row">{r.label}</th><td>{r.before}</td><td>{r.after}</td><td>{r.change}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="adj-quiet text-muted sm">{preview.assumes}</p>
          {boundsWords(preview).map((w) => <p key={w} className="adj-quiet text-muted sm">{w}</p>)}
        </div>
      )}
      <Field label="Where the factor comes from" optional
             help={ask.reason ? `Kept with the new model: ${reasonKept(ask.reason, reason)}.` : "Kept with the new model."}>
        <TextInput value={reason} maxLength={200} placeholder={ask.reason ? "e.g. ageing protocol 118" : "e.g. supplier's data sheet DS-200"} onChange={typed(setReason)} />
      </Field>
      <Field label="Name" optional help="Left blank, it's named after the original and the factor.">
        <TextInput value={name} placeholder={preview?.default_name || ""} onChange={typed(setName)} />
      </Field>
      {children}
      {failed && <p className="field-error" role="alert">{failed}</p>}
      <div className="actions items-stretch justify-end">
        <button type="button" className="secondary" onClick={onCancel} disabled={saving}>Cancel</button>
        <button type="button" onClick={save} disabled={saving || !asked || !preview} aria-busy={saving || undefined}>
          {saving ? "Saving…" : saveLabel}
        </button>
      </div>
    </div>
  );
}
