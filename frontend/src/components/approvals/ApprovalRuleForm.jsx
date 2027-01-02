import { useState } from "react";
import { MAX_STEPS, blankRule, blankStep, conditionsOf, ruleForm, ruleMissing, ruleSent } from "../../approvals.js";
import { useCurrency } from "../../WorkspaceProvider.jsx";
import Select from "../Select.jsx";
import Button from "../ui/Button.jsx";
import Callout from "../ui/Callout.jsx";
import { Checkbox, TextInput } from "../ui/Controls.jsx";
import Field from "../ui/Field.jsx";
import InputGroup, { Addon } from "../ui/InputGroup.jsx";
import MoreMenu from "../ui/MoreMenu.jsx";
import { QuantityInput } from "../ui/QuantityInput.jsx";
import Section, { AddRow } from "../ui/Section.jsx";
import { useSendOnce } from "../ui/useSendOnce.js";
import ApprovalPlaces from "./ApprovalPlaces.jsx";
import ApprovalTry from "./ApprovalTry.jsx";
import ApprovalWho from "./ApprovalWho.jsx";

const NEEDS = [{ value: "any", label: "Any one of them" }, { value: "all", label: "All of them" }, { value: "some", label: "At least…" }];

// One rule: what waits, when, who is asked in what order, and its options, with
// "Try it" before it's saved. `rule`: the saved one being changed (none: a new one).
export default function ApprovalRuleForm({ api, settings, places, rule = null, onSaved, onCancel }) {
  const currency = useCurrency();
  const [form, setForm] = useState(() => (rule ? ruleForm(rule) : blankRule()));
  const set = (fields) => setForm((f) => ({ ...f, ...fields }));
  const has = conditionsOf(form.what, settings.kinds);
  const missing = ruleMissing(form, settings.kinds);
  const { busy, error, submit } = useSendOnce(
    async () => onSaved(await api.saveRule({ id: rule?.id, rev: rule?.rev, rule: ruleSent(form, settings.kinds) })), !missing);
  const setStep = (i, fields) => set({ steps: form.steps.map((s, n) => (n === i ? { ...s, ...fields } : s)) });
  const move = (i, by) => {
    const steps = [...form.steps];
    [steps[i], steps[i + by]] = [steps[i + by], steps[i]];
    set({ steps });
  };
  const stepActions = (i) => [
    ...(i > 0 ? [{ id: "up", label: "Move up", onSelect: () => move(i, -1) }] : []),
    ...(i < form.steps.length - 1 ? [{ id: "down", label: "Move down", onSelect: () => move(i, 1) }] : []),
    { id: "remove", label: "Remove", danger: true, onSelect: () => set({ steps: form.steps.filter((_, n) => n !== i) }) },
  ];
  const remindAfter = form.remind.trim() && Number(form.remind) > 0;

  return (
    <div className="appr-form">
      <Section title="What waits">
        <div className="appr-checks">
          {settings.kinds.map((k) => (
            <Checkbox key={k.id} label={k.label} checked={form.what.includes(k.id)}
                      onChange={(e) => set({ what: e.target.checked ? [...form.what, k.id] : form.what.filter((w) => w !== k.id) })} />
          ))}
        </div>
      </Section>

      <Section title="When" tip="Leave everything empty and the rule always applies. With more than one set, all of them must be true.">
        <div className="appr-fields">
          <Field label="Where" as="fieldset" help={form.places.length ? "And everything inside." : null}>
            <ApprovalPlaces value={form.places} options={places} onChange={(p) => set({ places: p })} />
          </Field>
          {has("cost_from") && (
            <Field label="Costing at least" optional help="Changes with no known cost aren't held by it.">
              <InputGroup className="appr-money"><Addon>{currency}</Addon>
                <TextInput inputMode="decimal" value={form.cost} onChange={(e) => set({ cost: e.target.value })} /></InputGroup>
            </Field>
          )}
          {has("deferred_days_from") && (
            <Field label="Deferred by at least" optional>
              <QuantityInput label="Deferred by at least" suffix="days" chars={5} inputMode="numeric" value={form.deferred}
                             onChange={(v) => set({ deferred: v })} />
            </Field>
          )}
        </div>
        <div className="appr-checks">
          <Checkbox label="Only tasks required by law" checked={form.byLaw} onChange={(e) => set({ byLaw: e.target.checked })} />
          <Checkbox label="Only a safety or environmental consequence" checked={form.safety} onChange={(e) => set({ safety: e.target.checked })} />
        </div>
        {has("job_types") && (
          <Field label="Only these job types" as="fieldset" optional>
            <div className="appr-checks">
              {settings.job_types.map((t) => (
                <Checkbox key={t} label={t[0].toUpperCase() + t.slice(1)} checked={form.jobTypes.includes(t)}
                          onChange={(e) => set({ jobTypes: e.target.checked ? [...form.jobTypes, t] : form.jobTypes.filter((x) => x !== t) })} />
              ))}
            </div>
          </Field>
        )}
      </Section>

      <Section title="Who approves" tip="Each step is asked once the one before it has said yes. A person or group two rules ask is asked once.">
        <ol className="appr-form-steps">
          {form.steps.map((s, i) => (
            <li key={i}>
              <Field label={`Step ${i + 1}`} as="fieldset">
                <ApprovalWho value={s} groups={settings.groups} people={settings.people} label={`Step ${i + 1} asks`}
                             onChange={(w) => setStep(i, w)} />
                <div className="cluster gap-2">
                  <Select className="appr-need" value={s.need} options={NEEDS} ariaLabel={`How many approve at step ${i + 1}`} onChange={(need) => setStep(i, { need })} />
                  {s.need === "some" && (
                    <QuantityInput label={`How many approve at step ${i + 1}`} suffix="people" chars={3} inputMode="numeric" value={s.count}
                                   onChange={(count) => setStep(i, { count })} />
                  )}
                  {form.steps.length > 1 && <MoreMenu label={`Actions for step ${i + 1}`} items={stepActions(i)} />}
                </div>
              </Field>
            </li>
          ))}
        </ol>
        {form.steps.length < MAX_STEPS && <AddRow onClick={() => set({ steps: [...form.steps, blankStep()] })}>Add a step</AddRow>}
      </Section>

      <Section title="Options">
        <div className="appr-fields">
          <Field label="Remind them after" help="Empty: no reminder.">
            <QuantityInput label="Remind them after" suffix="days" chars={4} inputMode="numeric" value={form.remind} onChange={(v) => set({ remind: v })} />
          </Field>
          {remindAfter && (
            <Field label="Still no answer: then ask" as="fieldset" optional
                   help={`Asked ${form.remind} more ${Number(form.remind) === 1 ? "day" : "days"} later. A yes from one of them counts for the step.`}>
              <ApprovalWho value={form.second} groups={settings.groups} people={settings.people} label="Then ask" empty="Nobody else"
                           onChange={(second) => set({ second })} />
            </Field>
          )}
        </div>
        <div className="appr-checks">
          <Checkbox label="Whoever makes the change may approve it" checked={form.own} onChange={(e) => set({ own: e.target.checked })} />
          <Checkbox label="Allow “do it now, approve after”" checked={form.after} onChange={(e) => set({ after: e.target.checked })} />
        </div>
        <Field label="Name" optional help="Shown in place of what the rule covers.">
          <TextInput value={form.name} maxLength={120} onChange={(e) => set({ name: e.target.value })} />
        </Field>
      </Section>

      <Section title="Try it" tip="Make up a change and see who would be asked. Nothing is saved or sent.">
        <ApprovalTry api={api} settings={settings} places={places} rule={form} ruleId={rule?.id} missing={missing} />
      </Section>

      {error && <Callout tone="danger">{error}</Callout>}
      <div className="actions justify-end appr-form-foot">
        {missing && <span className="text-muted sm reason" id="appr-missing">{missing}</span>}
        <Button variant="secondary" onClick={onCancel} disabled={busy}>Cancel</Button>
        <Button onClick={submit} disabled={busy || !!missing} aria-describedby={missing ? "appr-missing" : undefined}>
          {busy ? "Saving…" : rule ? "Save changes" : "Add the rule"}</Button>
      </div>
    </div>
  );
}
