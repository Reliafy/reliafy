import { useState } from "react";
import { blankTry, conditionsOf, noCostNote, ruleSent, trySent } from "../../approvals.js";
import { useCurrency } from "../../WorkspaceProvider.jsx";
import Select from "../Select.jsx";
import Button from "../ui/Button.jsx";
import Callout, { InlineError } from "../ui/Callout.jsx";
import Card from "../ui/Card.jsx";
import { Checkbox, TextInput } from "../ui/Controls.jsx";
import Field from "../ui/Field.jsx";
import InputGroup, { Addon } from "../ui/InputGroup.jsx";
import { QuantityInput } from "../ui/QuantityInput.jsx";
import ApprovalSteps from "./ApprovalSteps.jsx";

// "Try it": make up a change, and see which rules it would meet and who would be
// asked. With `rule` (the form being written) it's tried with the saved ones.
// Saves and sends nothing.
//   api, settings, places  as ApprovalSettings has them
//   rule, ruleId           the rule's form, and the saved rule it changes
//   missing                what the rule's form still needs ("" when it can be tried)
export default function ApprovalTry({ api, settings, places, rule = null, ruleId = null, missing = "" }) {
  const currency = useCurrency();
  const [edits, setEdits] = useState({});
  const form = { ...blankTry(rule), ...edits }; // follows the rule being written until it's changed here
  const [out, setOut] = useState(null); // {of, result} of what was last tried
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (fields) => setEdits((e) => ({ ...e, ...fields }));
  const kinds = settings.kinds.filter((k) => !rule?.what.length || rule.what.includes(k.id));
  const kind = kinds.some((k) => k.id === form.kind) ? form.kind : kinds[0].id;
  const has = conditionsOf([kind], settings.kinds);
  const at = form.place && (places || []).find((o) => o.value === form.place.id);
  const place = at ? { id: at.value, name: at.name, kind: at.kind } : null;
  // An answer only stands for what it was asked about.
  const of = JSON.stringify([form, place, kind, rule]);
  const result = out?.of === of ? out.result : null;

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      const body = { ...trySent({ ...form, kind, place }, settings.kinds) };
      if (rule) Object.assign(body, { rule: ruleSent(rule, settings.kinds), rule_id: ruleId || undefined });
      setOut({ of, result: await api.tryIt(body) });
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="appr-try stack gap-3">
      <div className="appr-fields">
        <Field label="A made-up change">
          <Select value={kind} options={kinds.map((k) => ({ value: k.id, label: k.label }))} onChange={(v) => set({ kind: v })} />
        </Field>
        <Field label="On">
          <Select value={place?.id || ""} searchable placeholder={places == null ? "Loading…" : "Any asset or place"}
                  options={[{ value: "", label: "Any asset or place" }, ...(places || [])]}
                  onChange={(id) => set({ place: id ? { id } : null })} />
        </Field>
        <Field label="Made by">
          <Select value={form.author || settings.me} options={settings.people.map((p) => ({ value: p.uid, label: p.uid === settings.me ? `${p.name} (you)` : p.name }))}
                  onChange={(v) => set({ author: v })} />
        </Field>
        {has("cost_from") && (
          <Field label="Cost" optional>
            <InputGroup className="appr-money"><Addon>{currency}</Addon>
              <TextInput inputMode="decimal" value={form.cost} onChange={(e) => set({ cost: e.target.value })} /></InputGroup>
          </Field>
        )}
        {has("deferred_days_from") && (
          <Field label="Deferred by" optional>
            <QuantityInput label="Deferred by" suffix="days" chars={5} value={form.deferred} inputMode="numeric" onChange={(v) => set({ deferred: v })} />
          </Field>
        )}
        {has("job_types") && (
          <Field label="Job type" optional>
            <Select value={form.jobType} options={[{ value: "", label: "Any" }, ...settings.job_types.map((t) => ({ value: t, label: t }))]}
                    onChange={(v) => set({ jobType: v })} />
          </Field>
        )}
      </div>
      <div className="appr-checks">
        <Checkbox checked={form.byLaw} label="Its task is required by law" onChange={(e) => set({ byLaw: e.target.checked })} />
        <Checkbox checked={form.safety} label="Safety or environmental consequence" onChange={(e) => set({ safety: e.target.checked })} />
        {["defer_visit", "skip_visit"].includes(kind) && (
          <Checkbox checked={form.pastLimit} label="Goes past its limit" onChange={(e) => set({ pastLimit: e.target.checked })} />
        )}
      </div>
      <div className="actions">
        <Button variant="secondary" onClick={run} disabled={busy || !!missing} reason={missing}>{busy ? "Trying…" : "Try it"}</Button>
      </div>
      {error && <InlineError>{error}</InlineError>}
      {result && <TryResult result={result} trying={!!rule} />}
    </div>
  );
}

function TryResult({ result, trying }) {
  if (result.refused) return <Callout tone="warning">{result.refused}</Callout>;
  const met = result.rules.some((r) => r.this);
  // The card is read out whole when it changes, so the notes inside it aren't regions of their own: they'd be read twice.
  return (
    <Card size="inner" role="status" className="stack gap-3">
      <p className="m-0"><strong>{result.waits ? "This change would wait." : "This change wouldn't wait: no rule covers it."}</strong>
        {trying && result.waits && !met && " This rule doesn't cover it; the ones below do."}</p>
      {result.rules.length > 0 && (
        <p className="m-0 text-muted sm">
          Covered by: {result.rules.map((r) => (r.this ? "this rule" : r.title)).join(" · ")}
        </p>
      )}
      {result.cost_note && <p className="m-0 text-muted sm">{result.cost_note}</p>}
      {result.no_cost?.length > 0 && <Callout tone="warning" role={null} className="m-0">{noCostNote(result.no_cost)}</Callout>}
      {result.waits && <ApprovalSteps steps={result.steps} preview />}
      {result.waits && result.after && <p className="m-0 text-muted sm">It can be done now and approved after.</p>}
      {result.problems.map((p) => <InlineError key={p} warning role={null}>{p}</InlineError>)}
    </Card>
  );
}
