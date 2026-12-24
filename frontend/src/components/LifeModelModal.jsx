import BoundBlockFields from "./BoundBlockFields.jsx";
import { useCallback, useContext, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { treeBlockPlan } from "../rbdTreePlan.js";
import FormModal from "./ui/FormModal.jsx";
import { useConfirm } from "./ConfirmProvider.jsx";
import { guardedClose, useTypedLeaveGuard } from "../useLeaveGuard.js";
import Button from "./ui/Button.jsx";
import Panel from "./Panel.jsx";
import "./LifeModelModal.css";
import ModelPicker from "./ModelPicker.jsx";
import { openGuide } from "./HelpButton.jsx";
import { CostFields, ExtrasErrors, PriorityField, costsSummary, useBlockExtras } from "./RbdBlockCosts.jsx";
import { dutyWords, hasDuty, intervalBasis, taskOf, taskSummary } from "../rbdMaintenancePlan.js";
import { RbdUnitContext } from "./RbdNodes.jsx";
import { meanLifeName, rateText, unitAbbr } from "./rbdModelText.js";
import useModelSummary from "./useModelSummary.js";
import { formatNumber, formatPlain, roundSig } from "../format.js";
import { echoUnits, needsUsageRate } from "../unitConvert.js";
import UsageRateField from "./UsageRateField.jsx";
import RbdMixtureBuilder, { isMixture } from "./RbdMixtureBuilder.jsx";
import RbdRepairQuality from "./RbdRepairQuality.jsx";
import RbdRepairsReplacement from "./RbdRepairsReplacement.jsx";
import RbdCapacityFold from "./RbdCapacityFields.jsx";
import RbdDegradingStages from "./RbdDegradingStages.jsx";
import { isDegrading } from "../rbdDegrading.js";
import { Checkbox, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { startChanceValue, startPctError } from "../rbdStartChance.js";
import { CountField, countError } from "./CountModal.jsx";
import { rateLooksLikeMean } from "../rateCheck.js";
import { staleSource } from "../modelPickerSource.js";
import { singular } from "../paramLabels.js";
import { choosesInterval } from "../rbdIntervals.js";
import Reason from "./ui/Reason.jsx";
import ViewOnlyNote, { TRY_BLOCK, useViewOnly } from "./ViewOnlyNote.jsx";

// "Mean 13.6 h · median 12 h" under a model's inputs, so what the parameters
// mean is visible as they're typed (#299): SurPyval's mean and median.
// In the model's own unit when it has one (a days model: "Mean life 133 d"),
// with the diagram's figure beside it when the analysis converts it
// ("133 d (3,201 h)"); else in the diagram's unit.
export function MeanEcho({ model, unit, label = "Mean", rate = false }) {
  const summary = useModelSummary(model);
  if (summary?.mean == null) return null;
  const { own, other, factor } = echoUnits(model, unit);
  const u = unitAbbr(own) ? ` ${unitAbbr(own)}` : "";
  const v = unitAbbr(other) ? ` ${unitAbbr(other)}` : "";
  const text = (x) => (
    <>
      {formatNumber(x)}{u}
      {factor != null && <span className="text-muted sm"> ({formatNumber(x * factor)}{v})</span>}
    </>
  );
  // The figures as the Panel's key-fact rows (label left, value right), not a line of text.
  return (
    <Panel.Facts label={`${label} and median`} className="rbd-dlg-facts" facts={[
      { key: "mean", label, value: text(summary.mean) },
      summary.median != null && { key: "median", label: "Median", value: text(summary.median) },
      rate && rateText(model, own) && { key: "rate", label: "Failure rate, λ", value: rateText(model, own) },
    ]} />
  );
}

// The block's name, at the top of each block dialog (#289): what every result
// calls it. Blank keeps the name it had. ``autoFocus``: a block just added, its stand-in name
// ("Component 2") selected, so typing replaces it.
export function BlockNameField({ value, onChange, placeholder = "e.g. Supply fan A", autoFocus = false }) {
  return (
    <Field label="Name" size="compact" className="rbd-dlg-name">
      <TextInput
        value={value}
        placeholder={placeholder}
        maxLength={80}
        autoFocus={autoFocus}
        onFocus={autoFocus ? (e) => e.target.select() : undefined}
        onChange={(e) => onChange(e.target.value)}
        aria-label="Block name"
      />
    </Field>
  );
}

// Edit a block (#314): its sections are Failure · Repair · Maintenance (or
// Proof test) · Costs. A non-repairable block has only its non-repairable model. In a
// safety function the proof test comes straight after Failure, open, and the
// costs stay folded. Pre-filled with the node's current models. ``fresh``: the block was just added, so
// the name is ready to type over and Enter saves, for several in a row from the keyboard.
export default function LifeModelModal({ initial, onClose, onSubmit, repairable = false, crews = 0,
                                         safety = false, capacity = false, jointBlock = false, conditions = [],
                                         nodeId = null, onEditPlan = null, onCrews = null, tree = null, onTreeLink = null,
                                         canNeverFail = false, countKind = null, otherLives = null, units = null, together = null, togetherModels = 1, countAt = "",
                                         startSource = null, fresh = false, onPlan = null, blockType = null, onDesign = null }) {
  // A Series or Parallel (n identical) block: its count is here as well as on its menu.
  const [count, setCount] = useState(String(initial?.n ?? 2));
  const countOk = !countKind || !countError(count);
  // A failure rate that reads like an MTBF (4,000 per hour): asked once on Save (the app's confirm),
  // never refused, as a rate above 1 is right in days or years. The value it was confirmed for.
  const confirm = useConfirm();
  const [rateOkFor, setRateOkFor] = useState(null);
  // Leaving for another page (the menu, a link, closing the tab) with something typed here asks
  // first: the block's values aren't in the diagram until Save block (persona runs, Dec 2026).
  const typed = useTypedLeaveGuard(".rbd-block-dlg", () => confirm({
    title: "Leave without saving this block?", body: "What you've typed in this block isn't saved.",
    confirmLabel: "Leave without saving", cancelLabel: "Keep editing",
  }));
  // The dialog's own Escape, Cancel and × ask the same once something's typed (DES-J10).
  const close = guardedClose(typed, () => confirm({
    title: "Discard the changes to this block?", body: "What you've typed in this block isn't saved.",
    confirmLabel: "Discard changes", cancelLabel: "Keep editing",
  }), onClose);
  // A block whose model's covariates were left open at its position (covariate_binding.py): its
  // covariates are set here (or from the diagram's values) unless another model is chosen.
  const wasBound = initial?.model?.kind === "bound";
  const [keepBound, setKeepBound] = useState(wasBound);
  const [covExtras, setCovExtras] = useState(null);
  const [name, setName] = useState(initial?.label ?? "");
  const [model, setModel] = useState(initial?.model ?? null);
  const [repair, setRepair] = useState(initial?.repair ?? null);
  const [instant, setInstant] = useState(!!initial?.instant_repair);
  // What a half-typed life or repair still needs, in its boxes' words.
  const [lifeMissing, setLifeMissing] = useState(null);
  const [repairMissing, setRepairMissing] = useState(null);
  // Its chance of starting when the window starts with a demand (a generator set 98% to start), in %:
  // blank is "always starts". Counted once, at the start of the window (rbd_start_chance on the server).
  const [startPct, setStartPct] = useState(initial?.start_chance != null ? String(roundSig(initial.start_chance * 100, 6)) : "");
  const startOk = startPctError(startPct) == null;
  const startsOn = repairable && !safety && !countKind;
  // Where the typed figures came from ("Maker's datasheet, p. 4"), on the block's tip with its life.
  // Sent only when it was changed here: what set a block up may have said its own source.
  const [source, setSource] = useState(initial?.model_source ?? "");
  const sourceExtras = initial?.label != null && source !== (initial?.model_source ?? "")
    ? { model_source: source.trim() || null } : {};
  // Never fails (``state: "working"``): structure such as a frame or a base, left out of the model,
  // so it needs no life model or repair time. The same pin as the block's Status › Working.
  const [neverFails, setNeverFails] = useState(initial?.state === "working");
  const [extras, setExtras] = useState({ extras: null, valid: true });
  // Planned work (schedule, group, duty) is edited in the Maintenance plan (D5): here only the
  // costs and the crew priority, so saving the dialog leaves the plan as it is.
  const ctl = useBlockExtras(initial, setExtras, "costs");
  const unit = useContext(RbdUnitContext) || "";
  // Two failure modes built here (#318); a saved mixture comes from the picker.
  const [mixture, setMixture] = useState(isMixture(initial?.model) && initial?.model?.source !== "saved");
  // The picker's tab and its last model: ticking Two failure modes or Degrades in stages hides the
  // picker, and unticking shows it again on the tab and values the user had (NET-J04), never back on Mean.
  const picked = useRef({ source: startSource?.("mean", safety) ?? null, model: undefined });
  const onPickerSource = useCallback((src) => { picked.current.source = src; }, []);
  const onPickerModel = (m) => { picked.current.model = m; setModel(m); };
  const restorePick = () => (picked.current.model !== undefined ? picked.current.model : null);
  // Degrades in stages, each with its own capacity (RePyability's DegradingNode): component blocks.
  const canDegrade = !!capacity && !safety && !countKind;
  const [degrading, setDegrading] = useState(canDegrade && isDegrading(initial?.model));
  // Imperfect repair / replacement at the N-th failure (#68).
  const [quality, setQuality] = useState({ value: initial?.repair_quality ?? null, valid: true });
  // A fitted repairable model and when it's replaced (#367): it brings its own repairs.
  const [replacement, setReplacement] = useState({ value: initial?.replacement ?? null, valid: true });
  const processBlock = repairable && model?.kind === "repairable";
  // Throughput while it works (#122): its own section, for component blocks.
  const [cap, setCap] = useState({ value: initial?.capacity ?? null, valid: true });
  const valid = countOk && ((neverFails && canNeverFail) || (model && (!repairable || repair || instant) && extras.valid && cap.valid
    && (!startsOn || startOk)
    && (processBlock ? replacement.valid : quality.valid)));
  // Ticking it sets the pin; unticking clears only a pin it set (a block pinned failed stays so).
  const stateExtras = !canNeverFail ? {} : neverFails ? { state: "working" }
    : initial?.state === "working" ? { state: null } : {};
  // A degrading block's stages give its capacity: it keeps none of its own.
  const hasCap = capacity || !!countKind; // a count block's is each unit's
  const capExtras = { ...(hasCap ? { capacity: degrading ? null : cap.value } : {}), ...(keepBound && covExtras ? covExtras : {}),
    ...(wasBound && !keepBound ? { covariate_values: null, covariate_map: null } : {}) };

  const payload = () => {
    const label = name.trim() || initial?.label;
    if (countKind) return { ...payloadModel(label), n: Number(count) };
    return payloadModel(label);
  };
  const payloadModel = (label) => {
    if (neverFails && canNeverFail) {
      // Left out of the model: whatever was set on it stays, for when it's put back in.
      return { model: initial?.model ?? model ?? null, repair: undefined, label, extras: stateExtras };
    }
    if (!repairable) {
      const more = { ...capExtras, ...stateExtras, ...sourceExtras };
      return { model, repair: undefined, label, extras: Object.keys(more).length ? more : undefined };
    }
    return {
      label,
      model,
      repair: instant ? repair ?? undefined : repair,
      extras: { ...(extras.extras || {}), instant_repair: instant || null,
                repair_quality: processBlock ? null : quality.value,
                replacement: processBlock ? replacement.value : null,
                ...(startsOn ? { start_chance: startChanceValue(startPct) } : {}), ...capExtras, ...stateExtras, ...sourceExtras },
    };
  };
  // The typed failure rate that looks like a mean life, if any (not yet confirmed).
  const rateDoubt = () => {
    if (neverFails && canNeverFail) return null;
    if (!model || model.source !== "params") return null;
    const p = (model.params || []).find((x) => x.name === "failure_rate");
    const looks = p ? rateLooksLikeMean(model.distribution_id, "failure_rate", p.value, unit) : null;
    return looks && rateOkFor !== p.value ? { value: p.value, rate: looks.rate } : null;
  };
  // Saved at once (the block is edited in place); a rate that reads like an MTBF is asked about first.
  const askRate = async (doubt) => {
    const per = unit ? singular(unit) : "unit of time";
    const ok = await confirm({
      title: "Save this failure rate?",
      body: `A failure rate of ${formatPlain(doubt.value)} per ${per} is a mean life of ${formatPlain(1 / doubt.value)}${u}. `
        + "That's right for a rate in days or years.",
      note: `For an MTBF of ${formatPlain(doubt.value)}${u}, go back and use “Enter ${formatPlain(doubt.value)} as the mean life”.`,
      confirmLabel: "Save this rate", cancelLabel: "Go back", destructive: false,
    });
    if (!ok) return;
    setRateOkFor(doubt.value);
    onSubmit(payload());
  };
  const submit = () => {
    if (!valid) return undefined;
    const doubt = rateDoubt();
    if (doubt) return askRate(doubt);
    onSubmit(payload());
    return undefined;
  };
  // Save the block, then open the Maintenance plan on it.
  const editPlan = () => {
    if (valid) onEditPlan(payload());
  };

  const u = unit ? ` ${unitAbbr(unit) || unit}` : "";
  const viewOnly = useViewOnly();
  // Why Save block is greyed, beside it.
  const why = valid ? null : !countOk ? "Fix the count above."
    : !model ? (lifeMissing ? `Still to enter: ${lifeMissing}.` : "Enter a mean or parameters, or pick a saved model.")
      : repairable && !repair && !instant ? (repairMissing ? `Still to enter, under Repair: ${repairMissing}.` : "Give it a mean repair time (MTTR).")
        : "Settle the notes above to save the block.";

  const hasCosts = !!Object.keys(initial?.costs || {}).length;
  // The block's planned work, in words; edited in the Maintenance plan (D5).
  // A task in running hours relies on the Runs share (#365): say it, even when it's all the time.
  const running = intervalBasis(initial || {}) === "operating";
  const planLines = [
    taskSummary(initial || {}, unit),
    hasDuty(initial || {}) && initial.duty < 1 ? dutyWords(initial.duty, unit)
      : running ? "Runs all the time, so its running hours are calendar hours" : null,
    initial?.maintenance_group ? `Maintenance group “${initial.maintenance_group}”` : null,
  ].filter(Boolean);
  // A block standing for a position (a repairable diagram): its planned work is the position's
  // task in the tree, the same the Maintenance plan and the Calculator use; shown, not edited, here.
  const fromTree = repairable && tree ? treeBlockPlan(initial || {}, tree, unit) : null;
  const maintenance = fromTree ? (
    <Panel.Section title={safety ? "Proof test" : "Maintenance"} fold={false} bodyClassName="rbd-dlg-plan">
      <p className="rbd-dlg-plan-sum">
        {[fromTree.summary, ...planLines.slice(1)].join(" · ")}
      </p>
      <p className="text-muted sm">{fromTree.source}.</p>
      <Link to={fromTree.editPath} onClick={(e) => { onTreeLink?.(e, fromTree.editPath); onClose?.(); }}>
        {fromTree.editLabel}
      </Link>
    </Panel.Section>
  ) : (
    <Panel.Section title={safety ? "Proof test" : "Maintenance"} fold={false} bodyClassName="rbd-dlg-plan">
      {!onPlan && (
        <p className="rbd-dlg-plan-sum">
          {safety && taskOf(initial || {}) === "none" ? "No proof test yet. " : ""}
          {planLines.join(" · ")}
        </p>
      )}
      {onEditPlan ? (
        <div>
          <button type="button" className="secondary sm" onClick={editPlan} disabled={!valid}
                  title={valid ? "Save this block and edit its planned work and how much of the time it runs in the Maintenance plan, under the diagram" : undefined}>
            Edit in the plan
          </button>
          {!valid && <Reason under>Finish the block first (it needs a failure model and a repair time)</Reason>}
        </div>
      ) : (
        <p className="text-muted sm">
          {onPlan ? "Each block keeps its own: set one or all of them in the " : "Set in the diagram’s Maintenance plan."}
          {onPlan && <><Button variant="link" size="sm" onClick={onPlan}>Maintenance plan</Button>.</>}
        </p>
      )}
      {/* The other way to a figure: worked out, not typed. Saves the block first, as the plan does. */}
      {onDesign && valid && choosesInterval(blockType, initial, { model, repair: instant ? null : repair }) && (
        <p className="text-muted sm">
          To have the {safety || initial?.inspection ? "interval" : "age"} worked out, use the{" "}
          <Button variant="link" size="sm" onClick={() => onDesign(payload())}>Design tab</Button>.
        </p>
      )}
    </Panel.Section>
  );

  const capacityFold = hasCap && !safety && !degrading && <RbdCapacityFold initial={initial?.capacity} onChange={setCap} each={!!countKind} />;
  return (
    <FormModal title={together ? `Edit ${together} blocks together` : units ? `The ${units} units` : initial?.label || "Block"} onClose={close} className="rbd-block-dlg" submitOnEnter={fresh} submitLabel={viewOnly ? TRY_BLOCK : together ? `Save ${together} blocks` : "Save block"} pendingLabel="Checking the rate…"
               canSubmit={valid} missing={why} onSubmit={submit}>
      <ViewOnlyNote reason={viewOnly} />
      {/* The guide, always at hand (the footer's note place says why Save is greyed). */}
      {repairable && (
        <p className="text-muted m-0">
          <button type="button" className="link" onClick={() => openGuide("repairable-availability")}>
            How do I model availability?
          </button>
        </p>
      )}
      {/* A block on the canvas has a name; a design alternative's model doesn't. */}
      {initial?.label != null && <BlockNameField value={name} onChange={setName} autoFocus={fresh} />}
      {/* Units added together ("2 of 3"): one name and one model, on each of them. */}
      {together && <p className="text-muted sm m-0">These settings go on each of the {together} blocks, in place of its own. Each keeps its name.{countAt ? ` ${countAt}` : ""}
        {togetherModels > 1 && <b> They have {togetherModels} different failure models now: saving gives them all this one.</b>}</p>}
      {units && <p className="text-muted sm m-0">Each of the {units} blocks gets this model, named {name.trim() || "Unit"} 1 to {name.trim() || "Unit"} {units}. Open one later to change it on its own.</p>}
      {countKind && (
        <Panel.Section>
          <CountField kind={countKind} value={count} onChange={setCount} capacity={cap.valid && cap.value != null} />
        </Panel.Section>
      )}
      {/* What each of several units delivers goes with how many there are. */}
      {!!countKind && capacityFold}
      {canNeverFail && (
        <Panel.Section>
          <Checkbox className="rbd-never-fails" checked={neverFails} onChange={(e) => setNeverFails(e.target.checked)}
                    title="For structure such as a frame, a base or a housing: it needs no life model or repair time, and the system never fails or goes down because of it."
                    label={<>Never fails <span className="text-muted">— leave it out of the model (a frame, a base)</span></>} />
          {neverFails && (
            <p className="text-muted m-0">
              It counts as always working: no life model{repairable ? " or repair time" : ""} is needed, and it never brings
              the system down. Untick it to give it a model. (The same as Status › Working on the block’s menu.)
            </p>
          )}
        </Panel.Section>
      )}
      {!(neverFails && canNeverFail) && (<>
      <Panel.Section title="Failure" fold={false}>
        {keepBound && (
          <div className="rbd-bound">
            <p>{initial.model.name || "A covariate model"}: some covariates are fixed at its position; set the rest here, or
              take them from the diagram’s Use and Environment values.{" "}
              <button type="button" className="link" onClick={() => { setKeepBound(false); setModel(null); }}>Use another model instead</button></p>
            <BoundBlockFields node={{ id: nodeId || "block", type: "component", data: initial }} conditions={conditions}
                              onChange={setCovExtras} />
          </div>
        )}
        {canDegrade && !keepBound && !processBlock && (
          <Checkbox className="rbd-degrading-toggle" checked={degrading}
                    title="A part that runs at full output, then at a lower output once worn, then fails: a pump at half output, a compressor with a fouled stage."
                    onChange={(e) => {
                      setDegrading(e.target.checked);
                      setModel(e.target.checked ? null : picked.current.model !== undefined ? restorePick()
                        : isDegrading(initial?.model) ? null : initial?.model ?? null);
                    }}
                    label={<>Degrades in stages <span className="text-muted">— each with its own capacity, before it fails</span></>} />
        )}
        {!mixture && !keepBound && !degrading && (
          <>
            <ModelPicker label={safety ? "Non-repairable model (dangerous undetected failures, λDU)"
                           : repairable ? "Failure model (time to failure, or a repairable model)" : "Non-repairable model (time to failure)"}
                         value={picked.current.model !== undefined ? picked.current.model : initial?.model}
                         initialSource={picked.current.source} onSource={onPickerSource} rateFirst={safety}
                         onChange={onPickerModel} rbdBlock unit={unit}
                         repairableModels={repairable && !safety && !!capacity}
                         oneShot={!repairable && !safety}
                         wear={!safety}
                         joint={jointBlock && !safety ? { repairable } : null}
                         otherLives={otherLives} onMissing={setLifeMissing}
                         meanEntry={safety ? "Mean time to a dangerous failure" : `Mean life, ${meanLifeName(repairable)}${repairable ? "" : " or MTBF"}`} />
            {needsUsageRate(model, unit, { withRate: true }) && (
              <UsageRateField key={model.modelId || model.name || "rate"} model={model} unit={unit} onChange={setModel} />
            )}
            {model?.kind !== "per_demand" && model?.kind !== "wear" && <MeanEcho model={model} unit={unit} label="Mean life" rate={safety} />}
          </>
        )}
        {!keepBound && !processBlock && !degrading && model?.kind !== "per_demand" && model?.kind !== "wear" && <RbdMixtureBuilder on={mixture} initial={initial?.model} unit={unit} onChange={setModel}
                           onToggle={(on) => {
                             setMixture(on);
                             if (!on) setModel(picked.current.model !== undefined ? restorePick()
                               : isMixture(initial?.model) ? null : initial?.model ?? null);
                           }} />}
      </Panel.Section>
      {degrading && <RbdDegradingStages initial={initial?.model} unit={unit} onChange={setModel} />}
      {repairable && safety && maintenance}
      {repairable && (
        <Panel.Section title="Repair" fold={false}>
          <Checkbox className="rbd-instant-repair" title={safety ? "The repair takes no time once a proof test finds the failure: the block is still down, unseen, from the failure to that test."
                      : "Parts swapped much faster than the timescale you're studying, or no repair-time data: the block still fails and costs, but is never down."}
                    checked={instant} onChange={(e) => setInstant(e.target.checked)}
                    label={<>Repaired instantly <span className="text-muted">{safety
                      ? "— once a proof test finds the failure" : "— still fails and costs, never down"}</span></>} />
          {!instant && (
            <>
              <ModelPicker
                label="Repair-time distribution (time to repair)"
                value={initial?.repair}
                onChange={setRepair}
                onMissing={setRepairMissing}
                rbdBlock
                unit={unit}
                meanEntry="Mean repair time, MTTR"
              />
              <MeanEcho model={repair} unit={unit} label="MTTR" />
            </>
          )}
          {/* The crews are the diagram's, two menus away: said where the repair time is typed. */}
          {!instant && onCrews && (
            <div>
              <p className="text-muted sm">
                {crews ? `Repair crews, shared by the diagram's blocks: ${crews}.` : "Every repair starts at once: no limit on repair crews."}
              </p>
              <Button variant="secondary" size="sm" disabled={!valid} reason="Fill in this block's models first: it is saved, then the crews open."
                      onClick={() => onCrews(payload())}>
                Repair crews…
              </Button>
            </div>
          )}
          {crews > 0 && <PriorityField ctl={ctl} />}
        </Panel.Section>
      )}
      {startsOn && (
        <Panel.Section title="Start on demand" fold={false}>
          <Field label="Chance it starts" size="compact" optional error={startPctError(startPct)}
                 help="When the window starts with a demand (the mains fail): counted once, then. One that fails to start goes straight into repair; after a repair it’s taken to start. Blank: it always starts.">
            <QuantityInput label="Chance it starts" suffix="%" chars={4} min="0" max="100" value={startPct}
                           placeholder="100" onChange={setStartPct} />
          </Field>
        </Panel.Section>
      )}
      {processBlock ? (
        <RbdRepairsReplacement initial={initial?.model?.modelId === model?.modelId ? initial?.replacement : null}
                               key={model?.modelId || model?.form}
                               block={{ label: name.trim() || initial?.label, model, repair: instant ? null : repair,
                                        instant_repair: instant || undefined, costs: extras.extras?.costs ?? initial?.costs }}
                               unit={unit} onChange={setReplacement} />
      ) : repairable && <RbdRepairQuality initial={initial?.repair_quality} onChange={setQuality} />}
      {repairable && !safety && maintenance}
      {repairable && (
        <Panel.Section title="Costs" summary={costsSummary(ctl)} defaultOpen={hasCosts && !safety}>
          <CostFields ctl={ctl} unit={unit} />
        </Panel.Section>
      )}
      {!countKind && capacityFold}
      {initial?.label != null && (
        <Panel.Section title="Source" fold={false}>
          <Field label="Where the figures came from" size="compact" optional
                 help={staleSource({ source, before: initial?.model_source ?? "", model, wasModel: initial?.model })
                   || "A datasheet, a handbook or a person. It shows when you point at the block, and in a table on a page you share or a report."}>
            <TextInput value={source} maxLength={200} placeholder="e.g. Maker’s datasheet, p. 4" onChange={(e) => setSource(e.target.value)} />
          </Field>
        </Panel.Section>
      )}
      {repairable && <ExtrasErrors ctl={ctl} />}
      </>)}
    </FormModal>
  );
}
