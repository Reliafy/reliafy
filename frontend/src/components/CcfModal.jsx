import { useState } from "react";
import FormModal from "./ui/FormModal.jsx";
import { openGuide } from "./HelpButton.jsx";
import SegmentedControl from "./ui/SegmentedControl.jsx";
import "./RbdBlockOptions.css";
import { Select, TextInput } from "./ui/Controls.jsx";
import { alphaCheck, defaultAlphas, everyFromRate, impliedBeta, methodOf, rateFromEvery, shocksCheck } from "../ccfModels.js";
import { unitInText } from "./unitText.js";
import { formatChanceSig, roundSig } from "../format.js";
import Field from "./ui/Field.jsx";
import Callout, { InlineError } from "./ui/Callout.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { percentReadAs } from "../percent.js";

// The letters after β of the multiple Greek letter model (#84): γ for a group
// of three, γ and δ for four, …; each the chance a shared failure that takes
// k members takes at least one more.
const LETTERS = [["γ", 3], ["δ", 4], ["ε", 5], ["ζ", 6], ["η", 7], ["θ", 8]];

// Set a common-cause group's model: the beta factor (the fraction of each
// member's failures that are shared-cause, taking out the whole group at
// once), the multiple Greek letter model (groups of three or more), the
// alpha factors a common-cause data source publishes, or shocks: outside
// events at a rate of their own (non-repairable diagrams) (ccfModels.js).
// β is entered as a percentage (#298) and stored as a fraction.
const toPct = (b) => String(roundSig(Number(b) * 100, 6));

export default function CcfModal({ initial, memberLabels, repairable, unit = "", onClose, onSubmit }) {
  const [pctText, setPctText] = useState(toPct(initial?.beta ?? 0.1));
  // What β is a fraction of (#210): each member's failure rate (holds over
  // the whole life, the default) or its failure probability (PRA basic
  // events: only while that probability is small).
  const [basis, setBasis] = useState(initial?.basis === "probability" ? "probability" : "rate");
  const b = Number(pctText) / 100;
  const validBeta = pctText !== "" && Number.isFinite(b) && b > 0 && b < 1;
  const share = validBeta ? b : 0;
  const n = memberLabels.length;
  // The multiple Greek letter model for groups of three or more (#84).
  const lettersNeeded = Math.max(n - 2, 0);
  const startMethod = methodOf(initial);
  const [model, setModel] = useState(startMethod === "mgl" && n < 3 ? "beta" : startMethod);
  const [mgl, setMgl] = useState(() =>
    Array.from({ length: lettersNeeded }, (_, i) => initial?.mgl?.[i] ?? 0.3));
  const useMgl = model === "mgl" && lettersNeeded > 0;
  const mglNums = mgl.map(Number);
  const validMgl = !useMgl || mglNums.every((x) => Number.isFinite(x) && x >= 0 && x <= 1);
  // The alpha factors: one per member, from a data source (RePyability's AlphaFactor).
  const [alpha, setAlpha] = useState(() =>
    initial?.alpha?.length === n ? initial.alpha.map(String) : defaultAlphas(n).map(String));
  const [testing, setTesting] = useState(initial?.testing === "non-staggered" ? "non-staggered" : "staggered");
  const useAlpha = model === "alpha";
  const alphaOk = alphaCheck(alpha, n);
  const alphaBeta = alphaOk.ok ? impliedBeta(alpha, testing) : NaN;
  const shownShare = useAlpha ? (Number.isFinite(alphaBeta) ? alphaBeta : 0) : share;
  // Shocks: about once every N (the diagram's unit), each failing every member or each with a chance.
  const [every, setEvery] = useState(() => String(everyFromRate(initial?.shocks?.rate) ?? ""));
  const [shockPct, setShockPct] = useState(() => String(roundSig((initial?.shocks?.p ?? 1) * 100, 6)));
  const useShocks = model === "shocks";
  const shocksOk = shocksCheck(every, shockPct);
  const unitWords = unitInText(unit || "") || "units of time";
  const valid = useShocks ? shocksOk.ok : useAlpha ? alphaOk.ok : validBeta && validMgl;
  const answer = () => (useShocks
    ? { shocks: { rate: rateFromEvery(every), p: Number(shockPct) / 100 } }
    : useAlpha
    ? { beta: alphaBeta, basis, alpha: alpha.map(Number), testing }
    : { beta: b, basis, mgl: useMgl ? mglNums : null });
  const options = [
    { value: "beta", label: "Beta factor" },
    ...(n >= 3 ? [{ value: "mgl", label: "Multiple Greek letter" }] : []),
    { value: "alpha", label: "Alpha factors" },
    // A repairable diagram's figures don't follow shocks yet (RePyability only simulates them).
    ...(!repairable || startMethod === "shocks" ? [{ value: "shocks", label: "Shocks" }] : []),
  ];
  const splitWord = useAlpha ? "The alpha factors split" : "β splits";

  let missing = null;
  if (!valid) {
    missing = useShocks ? shocksOk.message : useAlpha ? alphaOk.message
      : !validBeta ? "Enter β as a percentage above 0 and below 100." : "Each letter is a probability from 0 to 1.";
  }

  return (
    <FormModal title="Common-cause group" submitLabel={initial?.groupId ? "Update group" : "Create group"}
               canSubmit={valid} missing={missing}
               note={useShocks ? "Shocks add to each block's own failures." : useAlpha ? "Typical α1 is 0.9–0.99." : "Typical β is 1–20%."}
               onClose={onClose} onSubmit={() => { onSubmit(answer()); }}>
      {initial?.notice && <Callout tone="info" className="mt-0">{initial.notice}</Callout>}
      <p className="text-muted mt-0">
        These redundant components share a failure cause:{" "}
        <strong>{memberLabels.join(", ")}</strong>.{" "}
        {useShocks
          ? <>Give how often an outside event — a lightning strike, a power surge, a flood — comes that can fail
            them all at once. It adds to each block's own failures, so the blocks needn't be alike.</>
          : useAlpha
          ? <>Give the <em>alpha factors</em> from your common-cause data: of all the failure events in a group like
            this, the share that failed one member alone, two together, and so on.</>
          : <>Give the <em>β-factor</em> — the fraction of each one's failures that are common-cause.</>}
      </p>
      <div className="ccf-model">
        <SegmentedControl label="Common-cause model" showLabel value={model} onChange={setModel} options={options} />
      </div>
      {useAlpha && (
        <div className="ccf-model">
          <div className="param-fields">
            {alpha.map((v, i) => (
              <Field label={`α${i + 1} — ${i === 0 ? "one alone" : i === n - 1 ? `all ${n} together` : `${i + 1} together`}`} key={`a${i + 1}`}
                     title={`The share of the group's failure events that failed exactly ${i + 1} of the ${n}.`} size="compact">
                <TextInput type="number" inputMode="decimal" step="any" min="0" max="1" value={v}
                           onChange={(e) => setAlpha((a) => a.map((x, j) => (j === i ? e.target.value : x)))} />
              </Field>
            ))}
          </div>
          {!alphaOk.ok && <InlineError>{alphaOk.message}</InlineError>}
          <Field label="Counted with the members tested" size="compact">
            <Select value={testing} onChange={(e) => setTesting(e.target.value)}>
              <option value="staggered">One after another (staggered) — most published tables</option>
              <option value="non-staggered">All at once (non-staggered)</option>
            </Select>
          </Field>
          <p className="text-muted">
            Use the testing scheme your source gives: the two count a failure of several members differently, so
            the same alpha factors mean a different share of shared failures.
          </p>
        </div>
      )}
      {useShocks && (
        <div className="ccf-model">
          <div className="param-fields">
            <Field label={`About once every (${unitWords})`} title={`The average time between shocks, in the diagram's unit (${unitWords}).`} size="compact">
              <TextInput type="number" inputMode="decimal" step="any" min="0" value={every} placeholder="e.g. 20000"
                         onChange={(e) => setEvery(e.target.value)} />
            </Field>
            <Field label="Chance a shock fails each one (%)" title="100%: every shock fails every member. Less: each member a shock reaches fails with this chance, on its own." size="compact"
                   help={percentReadAs(shockPct)}>
              <QuantityInput label="Chance a shock fails each one" suffix="%" chars={5} min="0" max="100" value={shockPct}
                             onChange={setShockPct} />
            </Field>
          </div>
          {!shocksOk.ok && <InlineError>{shocksOk.message}</InlineError>}
          {repairable && (
            <Callout tone="warning">
              A repairable diagram's figures don't follow shocks yet, so it won't calculate with this group. Use a
              beta factor here, or work the shocks out on a non-repairable diagram.
            </Callout>
          )}
        </div>
      )}
      {!useAlpha && !useShocks && (
      <Field label="β-factor" size="compact">
        <div className="ccf-slider-row cluster flex-nowrap gap-3">
          <input type="range" min="1" max="50" step="1" value={validBeta ? Math.min(50, Math.max(1, b * 100)) : 10}
                 onChange={(e) => setPctText(e.target.value)} aria-label="β-factor, percent" />
          <QuantityInput label="β-factor in percent" unit="%" chars={4} inputMode="decimal" min="0.1" max="99.9" step="0.5"
                         value={pctText} onChange={setPctText} />
        </div>
      </Field>
      )}
      {useMgl && (
        <div className="ccf-model">
            <>
              <div className="param-fields">
                {mgl.map((v, i) => (
                  <Field label={`${LETTERS[i][0]} — at least ${LETTERS[i][1]} of ${n}`} key={LETTERS[i][0]}
                         title={`Of the shared failures that take ${LETTERS[i][1] - 1} or more, the share that take at least ${LETTERS[i][1]}.`} size="compact">
                    <TextInput type="number" inputMode="decimal" step="any" min="0" max="1" value={v}
                               onChange={(e) => setMgl((m) => m.map((x, j) => (j === i ? e.target.value : x)))} />
                  </Field>
                ))}
              </div>
              {!validMgl && <p className="text-muted">Each letter is a probability from 0 to 1.</p>}
              <p className="text-muted">
                β is the share of each member's failures that are shared; the letters split those shared failures
                by how many members they take, so a cause can take two of {n} without taking all {n}.
              </p>
            </>
        </div>
      )}
      {!repairable && !useShocks && (
        <Field label={`${splitWord} each component's`} size="compact">
          <Select value={basis} onChange={(e) => setBasis(e.target.value)}>
            <option value="rate">Failure rate — holds over the whole life (recommended)</option>
            <option value="probability">Failure probability — short missions only (PRA basic events)</option>
          </Select>
        </Field>
      )}
      {!repairable && !useShocks && basis === "probability" && (
        <p className="text-muted">
          The probability split is a rare-event model: over a lifetime it makes the group more reliable
          than it is, and the MTTF isn't given.
        </p>
      )}
      {repairable && !useShocks && (
        <p className="text-muted">
          {splitWord} each member's failure rate. The group is followed over time in every availability
          figure — the long run, A(t), events and costs, the simulation — when its members have exponential
          lives (revealed failures with exponential repairs, or proof-tested ones repaired in no time, a fixed
          time or an exponential one), no scheduled maintenance and a crew for every repair. Otherwise it's
          left out of every figure, and Validate says why. Where proof tests take time, only the exact failure
          frequency leaves it out, and the results say so.
        </p>
      )}
      <p className="text-muted">
        {useShocks
          ? `${Number(shockPct) >= 100 ? "Each shock fails all" : `Each shock fails each block with chance ${shockPct}%, so it can take up to`} ${n} at once — on top of their own failures, which still enjoy the redundancy. `
          : <>{formatChanceSig(shownShare)} of each component's failures are shared-cause{useAlpha ? " (as these alpha factors have it)" : ""} — they take out{" "}
        {useMgl || useAlpha ? `two or more of the ${n}` : `all ${n} at once`}; the remaining{" "}
        {formatChanceSig(1 - shownShare)} are independent. A higher share erodes the benefit of the redundancy.{" "}</>}
        <button type="button" className="link" onClick={() => openGuide("common-cause-group")}>
          How do I use this?
        </button>
      </p>
    </FormModal>
  );
}
