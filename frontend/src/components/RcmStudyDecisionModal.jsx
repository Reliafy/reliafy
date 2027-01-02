import { useMemo, useState } from "react";
import FormModal from "./ui/FormModal.jsx";
import EvidencePicker from "./RcmStudyEvidencePicker.jsx";
import Chip from "./ui/Chip.jsx";
import ChoiceChips from "./ui/ChoiceChips.jsx";
import { saveErrorText } from "../confirm.js";
import { INTERVAL_UNITS, NEEDS_INTERVAL, checkDecision, rememberUnit, startUnit } from "../decisionCheck.js";
import { TextArea, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";

// The RCM study's decision dialog for one failure mode: consequence → outcome
// (suggested first, per the classic decision diagram) → task details →
// linked evidence. It hands back {consequence, decision} for the study's
// tree; nothing reaches the server until the study is saved. Apply says
// what's missing whenever it can't be pressed (decisionCheck.js).
//
// The RCM on the asset tree has its own dialog (DecisionModal.jsx), which
// asks evident or hidden as a separate question and takes combinations of
// tasks. A study keeps the five consequences it has always had.
export default function RcmStudyDecisionModal({ options, mode, onSave, onClose, limits = false }) {
  const existing = mode.decision || {};
  const [consequence, setConsequence] = useState(mode.consequence || null);
  const [outcome, setOutcome] = useState(existing.outcome || null);
  const [rtfBasis, setRtfBasis] = useState(existing.rtf_basis || null);
  const [task, setTask] = useState(existing.task || "");
  const [interval, setInterval_] = useState(existing.interval ?? "");
  // The decision's own unit, else the one chosen last on this device, else hours.
  const [intervalUnit, setIntervalUnit] = useState(() => startUnit(existing));
  const [notes, setNotes] = useState(existing.notes || "");
  const [evidenceId, setEvidenceId] = useState(existing.evidence?.id || null);

  const outcomeOpt = options.outcomes.find((o) => o.id === outcome);
  const consequenceOpt = options.consequences.find((c) => c.id === consequence);
  const suggested = consequenceOpt?.suggested_outcomes || [];

  // RTF's expected evidence depends on the claimed basis.
  const rtfBasisOpt = options.rtf_bases.find((b) => b.id === rtfBasis);
  const expectedEvidence = outcome === "rtf"
    ? rtfBasisOpt?.expected_evidence || null
    : outcomeOpt?.expected_evidence || null;
  const analysisKind = expectedEvidence === "strategy_analysis"
    ? (outcome === "failure_finding" ? "failure_finding" : "optimal_replacement")
    : null;

  const orderedOutcomes = useMemo(() => {
    const rank = (o) => {
      const i = suggested.indexOf(o.id);
      return i === -1 ? suggested.length + 1 : i;
    };
    return [...options.outcomes].sort((a, b) => rank(a) - rank(b));
  }, [options.outcomes, suggested]);

  const fields = outcomeOpt?.fields || [];
  const check = checkDecision({ outcome, rtfBasis, task, interval, intervalUnit, notes, fields }, { limits });
  const canSave = check.blockers.length === 0;
  const needsInterval = NEEDS_INTERVAL.has(outcome) && fields.includes("interval");
  // FormModal sends it once, says "Saving…" and keeps the dialog open till the study's tree has it;
  // a refusal shows there, everything as typed.
  const save = async () => {
    const decision = { outcome };
    if (outcome === "rtf") decision.rtf_basis = rtfBasis;
    if (fields.includes("task") && task.trim()) decision.task = task.trim();
    if (fields.includes("interval") && interval !== "" && !Number.isNaN(Number(interval))) {
      decision.interval = Number(interval);
      decision.interval_unit = intervalUnit;
      rememberUnit(intervalUnit); // the next decision starts at it
    }
    if (notes.trim()) decision.notes = notes.trim();
    decision.evidence = expectedEvidence && evidenceId
      ? { type: expectedEvidence, id: evidenceId }
      : null;
    try {
      await onSave({ consequence, decision });
    } catch (e) {
      throw new Error(saveErrorText(e, { offline: navigator.onLine === false }));
    }
  };

  return (
    <FormModal
      title={`Decision — ${mode.text || "failure mode"}`}
      onClose={onClose}
      className="decision-modal"
      submitLabel="Apply"
      onSubmit={save}
      canSubmit={canSave}
      missing={check.blockers.join(" ")}
    >
      <div className="decision-step">
        <label className="field-label">1. Consequence of failure</label>
        <ChoiceChips label="Consequence of failure" value={consequence} onChange={setConsequence}
                     options={options.consequences.map((c) => ({ value: c.id, label: c.label }))} />
        {consequenceOpt && <p className="option-hint text-muted xs">{consequenceOpt.hint}</p>}
      </div>

      <div className="decision-step">
        <label className="field-label">2. Maintenance decision</label>
        <ChoiceChips label="Maintenance decision" value={outcome}
                     onChange={(v) => { setOutcome(v); if (v !== "rtf") setRtfBasis(null); setEvidenceId(null); }}
                     options={orderedOutcomes.map((o) => ({
                       value: o.id,
                       label: <>{o.label}{suggested.includes(o.id) && <Chip tone="accent" style={{ marginLeft: 6 }}>Suggested</Chip>}</>,
                     }))} />
        {outcomeOpt && <p className="option-hint text-muted xs">{outcomeOpt.hint}</p>}
      </div>

      {outcome === "rtf" && (
        <div className="decision-step">
          <label className="field-label">Why run-to-failure?</label>
          <ChoiceChips label="Why run-to-failure?" value={rtfBasis} onChange={(v) => { setRtfBasis(v); setEvidenceId(null); }}
                       options={options.rtf_bases.map((b) => ({ value: b.id, label: b.label }))} />
          {rtfBasisOpt && <p className="option-hint text-muted xs">{rtfBasisOpt.hint}</p>}
        </div>
      )}

      {(fields.includes("task") || fields.includes("interval")) && (
        <div className="decision-step">
          <div className="field-row decision-task-row">
            {fields.includes("task") && (
              <Field label="Task" className="decision-task">
                <TextInput
                  value={task}
                  placeholder={outcome === "rtf" ? "Corrective action on failure (optional)" : "e.g. Replace brake pads"}
                  onChange={(e) => setTask(e.target.value)}
                />
              </Field>
            )}
            {fields.includes("interval") && (
              <Field label={needsInterval ? "Interval (needed)" : "Interval"} error={check.intervalError}
                     title="Use the same time unit as the linked analysis — a mismatch resolves as inconclusive.">
                <QuantityInput
                  label={needsInterval ? "Interval (needed)" : "Interval"}
                  value={interval}
                  onChange={setInterval_}
                  min="0"
                  placeholder="Interval"
                  units={INTERVAL_UNITS}
                  unit={intervalUnit}
                  unitLabel="Interval unit"
                  onUnitChange={(u) => { setIntervalUnit(u); rememberUnit(u); }}
                  aria-required={needsInterval || undefined}
                />
              </Field>
            )}
          </div>
          {check.notice && <p className="option-hint text-muted xs decision-notice" role="note">{check.notice}</p>}
          {fields.includes("interval") && expectedEvidence && (
            <p className="option-hint text-muted xs">
              Use the same time unit as the linked analysis — mismatched units
              resolve as inconclusive.
            </p>
          )}
        </div>
      )}

      {expectedEvidence && (
        <div className="decision-step">
          <label className="field-label">3. Link the evidence</label>
          <EvidencePicker
            expectedType={expectedEvidence}
            analysisKind={analysisKind}
            value={evidenceId}
            onChange={setEvidenceId}
          />
        </div>
      )}

      <div className="decision-step">
        <Field label="Notes">
          <TextArea
            rows={2}
            value={notes}
            placeholder={outcome === "redesign" || outcome === "accept" ? "Document the rationale" : "Optional"}
            onChange={(e) => setNotes(e.target.value)}
          />
        </Field>
      </div>
    </FormModal>
  );
}
