import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import Modal from "./Modal.jsx";
import FormModal from "./ui/FormModal.jsx";
import Select from "./Select.jsx";
import Field from "./ui/Field.jsx";
import { getModel, listRbds } from "../api.js";
import { STEP_LABELS, STEP_WHAT, nextStepLink, plainName, savedModelRef, stepsFor } from "../modelNext.js";
import { InlineError } from "./ui/Callout.jsx";
import { useCmms } from "../RolesProvider.jsx";
import PutOnPositionsModal from "./PutOnPositionsModal.jsx";

// "Use this model" (#294): the tools a fitted non-repairable model feeds, each opened
// with the model chosen. One quiet button in the panel beside the plot
// (``variant="button"``) that opens a dialog listing them, each with what you
// get there, the same as the model page's main button (``variant="primary"``),
// or items for the saved model's ⋯ menu (``variant="menu"``). A
// saved model is ``modelId``; a fit not saved yet passes ``onUse``
// (() => Promise<saved id>), which saves it first.
// ``skip`` leaves steps out.

// Open a step: resolve the model's id (saving a fresh fit), then navigate.
export function useNextStep({ result, modelId = null, onUse = null }) {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const [rbdOpen, setRbdOpen] = useState(false);
  const [onPositions, setOnPositions] = useState(null); // {id, name}: the model being put on positions

  const resolve = async () => modelId || (onUse ? await onUse() : null);

  // Resolve, then open the step; throws when it can't (the diagram dialog shows why).
  const openStep = async (step, rbdId = null) => {
    const id = await resolve();
    if (!id) throw new Error("Save the model first.");
    if (step === "rbd") {
      const full = await getModel(id);
      navigate(rbdId ? `/systems/b/${rbdId}` : "/systems/b", { state: { addModel: savedModelRef({ ...full, id }) } });
    } else if (step === "positions") {
      setOnPositions({ id, name: plainName((await getModel(id)).name) });
    } else {
      navigate(nextStepLink(step, id, { unit: result?.unit || "" }));
    }
  };
  // ``done``: called once it's open, for a step that opens on this same page.
  const go = async (step, done = null) => {
    setError(null);
    setBusy(step);
    try {
      await openStep(step);
      if (done) { setBusy(null); done(); }
    } catch (err) {
      setError(err.message);
      setBusy(null);
    }
  };

  const open = (step, done = null) => (step === "rbd" ? setRbdOpen(true) : go(step, done));
  const modal = onPositions ? <PutOnPositionsModal model={onPositions} onClose={() => setOnPositions(null)} /> : rbdOpen && (
    <AddToRbdModal onClose={() => setRbdOpen(false)} onAdd={(rbdId) => openStep("rbd", rbdId)} />
  );
  return { open, busy, error, modal };
}

export default function ModelNextSteps({ result, modelId = null, onUse = null, skip = [], variant = "button" }) {
  const [listOpen, setListOpen] = useState(false);
  const register = useCmms();
  const { open, busy, error, modal } = useNextStep({ result, modelId, onUse });
  if (!modelId && !onUse) return null;
  const steps = stepsFor(result, skip, { register });
  if (!steps.length) return null;

  if (variant === "menu") {
    return (
      <>
        {steps.map((s) => (
          <button key={s} type="button" className="ovm-item" onClick={() => open(s)} disabled={!!busy}>
            {STEP_LABELS[s]}
          </button>
        ))}
        {modal}
      </>
    );
  }
  // The diagram picker (and the positions') replaces the list rather than opening over it.
  const pick = (s) => {
    if (s === "rbd") setListOpen(false);
    open(s, s === "adjust" || s === "positions" ? () => setListOpen(false) : null);
  };
  return (
    <>
      {variant === "primary" ? (
        // The model page's main action, top right (the frame's header).
        <button type="button" className="use-model-primary" onClick={() => setListOpen(true)} aria-haspopup="dialog">
          Use this model
        </button>
      ) : (
        <button type="button" className="secondary use-model-btn" onClick={() => setListOpen(true)}
                aria-haspopup="dialog">
          <span>Use this model</span>
          <span aria-hidden="true">›</span>
        </button>
      )}
      {listOpen && (
        <Modal title="Use this model" className="modal-sm use-model-modal" onClose={() => setListOpen(false)}
               locked={!!busy}>
          <p className="text-muted use-model-intro">Open a tool with this model already chosen.</p>
          <ul className="use-model-list">
            {steps.map((s) => (
              <li key={s}>
                <button type="button" className="use-model-step" onClick={() => pick(s)} disabled={!!busy}>
                  <span className="use-model-step-name">
                    {busy === s ? "Opening…" : STEP_LABELS[s]}
                    <span aria-hidden="true"> ›</span>
                  </span>
                  <span className="use-model-step-what text-muted sm">{STEP_WHAT[s]}</span>
                </button>
              </li>
            ))}
          </ul>
          {!modelId && <p className="text-muted xs use-model-note">Saves the model first, under the name beside Save.</p>}
          {error && <InlineError className="use-model-note">{error}</InlineError>}
        </Modal>
      )}
      {modal}
    </>
  );
}

// Which diagram to add the block to: a new one, or one of the user's own.
function AddToRbdModal({ onClose, onAdd }) {
  const [rbds, setRbds] = useState(null);
  const [target, setTarget] = useState("");
  useEffect(() => {
    listRbds()
      .then((d) => setRbds((d.rbds || []).filter((r) => !r.read_only)))
      .catch(() => setRbds([]));
  }, []);
  return (
    <FormModal title="Add to an RBD" className="modal-sm" submitLabel="Add block" pendingLabel="Opening…"
               canSubmit={rbds !== null} missing={rbds === null ? "Reading your diagrams…" : null}
               onClose={onClose} onSubmit={() => onAdd(target || null)}>
      <Field label="Diagram">
        <Select
          value={target}
          onChange={setTarget}
          options={[
            { value: "", label: "A new diagram" },
            ...(rbds || []).map((r) => ({ value: r.id, label: plainName(r.name) || "Untitled RBD" })),
          ]}
        />
      </Field>
      <p className="text-muted m-0">
        {target
          ? "The block is added below the others, not wired in yet: connect it where it belongs, then Save."
          : "A new diagram with this block from Input to Output, ready to calculate."}
      </p>
    </FormModal>
  );
}
