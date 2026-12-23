// The RBD toolbar's Diagram settings popover: the time unit, the kind, Safety function and the
// maintenance plan switch.
import { useCallback, useRef, useState } from "react";
import useMenuDismiss from "../../../components/useMenuDismiss.js";
import Chip from "../../../components/ui/Chip.jsx";
import Switch from "../../../components/ui/Switch.jsx";
import Field from "../../../components/ui/Field.jsx";
import { TextInput } from "../../../components/ui/Controls.jsx";
import ChoiceChips from "../../../components/ui/ChoiceChips.jsx";
import { fmtMoney, per } from "../../../components/AvailabilityCosts.jsx";
import { formatCount } from "../../../format.js";
import { Caret, SlidersIcon } from "./icons.jsx";
import { useKeepOnScreen } from "./ToolbarMenu.jsx";

const KIND_OPTIONS = [
  { value: "non", label: "Non-repairable", title: "Reliability over time: blocks fail and stay failed" },
  { value: "repairable", label: "Repairable", title: "Availability (uptime): every block also needs a repair time" },
  { value: "network", label: "Network", title: "Connections work both ways: whether two points, or all of them, stay connected" },
];
const KIND_HELP = {
  non: "Analyses reliability over time: a block that fails stays failed.",
  repairable: "Analyses availability (uptime): every block also needs a repair time.",
  network: "Connections work both ways: analyses whether two points, or all of them, stay connected.",
};

// The diagram's own settings (its properties, not actions), in one popover off the toolbar:
// the time unit, the kind, Safety function and, on a repairable diagram, the repair crews every block
// shares, the Maintenance plan table and what lost production costs. The trigger says what they are now
// ("Hours · Repairable · 1 repair crew"): a limit on crews can decide the answer, and no block shows it.
export default function DiagramSettings({ unit, onUnit, kind, onKind, network, safety, onSafety, sil, onSil, repairable, planOpen, onPlan, downtimeRate = null, onCosts, crews = 0, onCrews }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  const popRef = useRef(null);
  const close = useCallback(() => setOpen(false), []);
  // Typing in it: only a click outside or Escape closes it, not the mouse drifting away.
  useMenuDismiss(open, close, ref, { leavePx: Infinity });
  useKeepOnScreen(open, popRef);
  const kindLabel = KIND_OPTIONS.find((o) => o.value === kind)?.label || "";
  // A safety function is always repairable: with a crew limit to name too, that's the word there's no room for.
  const summary = [unit || "No unit", safety && crews ? null : kindLabel, safety ? "Safety function" : null,
    crews ? `${formatCount(crews)} repair crew${crews === 1 ? "" : "s"}` : null].filter(Boolean).join(" · ");
  return (
    <div className="ovm rbd-tb-menu rbd-settings-menu" ref={ref}>
      <button
        type="button"
        className="secondary sm rbd-tb-trigger rbd-settings-trigger"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={`Diagram settings: ${summary}`}
        title={`Diagram settings: time unit, kind, ${repairable ? "repair crews, " : ""}safety function`}
        onClick={() => setOpen((o) => !o)}
      >
        <SlidersIcon />
        <span className="rbd-settings-summary">{summary}</span>
        <span className="rbd-tb-caret"><Caret /></span>
      </button>
      <div className="ovm-menu rbd-settings-pop" hidden={!open} ref={popRef} role="dialog" aria-label="Diagram settings">
        <Field label="Time unit" help="The unit every block's times are in: pick one from the list (Hours, Days, Years, Cycles…) or type your own.">
          <TextInput className="rbd-unit-input" list="rbd-time-units" placeholder="e.g. Hours" value={unit}
                     onChange={(e) => onUnit(e.target.value)} />
        </Field>
        <Field as="fieldset" label="Kind" help={KIND_HELP[kind]}>
          <ChoiceChips label="Diagram kind" options={KIND_OPTIONS} value={kind} onChange={(v) => v && onKind(v)} />
        </Field>
        {!network && (
          <div className="cluster">
            <Switch
              className="rbd-safety-switch"
              checked={safety}
              onChange={onSafety}
              label="Safety function"
              title="A safety instrumented function (IEC 61511): its results lead with PFDavg and the SIL band. Turning it on makes the diagram repairable."
            />
            {safety && (
              <Chip onClick={() => { setOpen(false); onSil(); }} title="The SIL this function must meet. Click to change it.">
                {sil ? `Target SIL ${sil}` : "Set a target SIL"}
              </Chip>
            )}
          </div>
        )}
        {safety && (
          <p className="text-muted sm m-0">
            Common cause (β): close this, select two or more like blocks on the diagram, then Common-cause group.
          </p>
        )}
        {repairable && onCrews && (
          <div className="cluster">
            <Chip onClick={() => { setOpen(false); onCrews(); }}
                  title="How many repairs can run at once, shared by every block. With fewer crews than failed blocks, a block waits, down, until one is free. Maintenance groups are set here too.">
              {crews ? `Repair crews: ${formatCount(crews)}` : "Repair crews: no limit"}
            </Chip>
          </div>
        )}
        {repairable && (
          <div className="cluster" data-wt="rbd-plan-chip">
            <Switch
              checked={planOpen}
              onChange={(on) => onPlan(on)}
              label="Show the maintenance plan"
              title="Every block's planned work and running share in one table, under the diagram"
            />
          </div>
        )}
        {repairable && onCosts && (
          <div className="cluster">
            <Chip onClick={() => { setOpen(false); onCosts(); }}
                  title="What lost production costs while the whole system is down, how long it's owned, and an availability contract. Each block's own costs are on the block.">
              {downtimeRate != null
                ? `Lost production: ${fmtMoney(downtimeRate)}${per(unit)} down`
                : "Set what lost production costs"}
            </Chip>
          </div>
        )}
      </div>
    </div>
  );
}
