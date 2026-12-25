import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getMaintenanceTree, listPositionModels } from "../api.js";
import { attachLabel, placesFromTree } from "../useOnSeveral.js";
import LoadFailed from "./LoadFailed.jsx";
import Modal from "./Modal.jsx";
import { KEPT_ONCE, PositionsToPick } from "./UseOnPositions.jsx";
import { useAttachToPositions } from "./useAttachToPositions.js";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import FormModal from "./ui/FormModal.jsx";
import Loading from "./ui/Loading.jsx";

const TITLE = "Put it on positions";

// "Put it on positions" on a model's page (Use this model): the same model on positions of the asset register,
// picked by name, without opening each one's Models tab. Afterwards, what it did and where to see it.
//
//   model {id, name}   onClose
export default function PutOnPositionsModal({ model, onClose }) {
  const [places, setPlaces] = useState(null);
  const [failed, setFailed] = useState(null);
  useEffect(() => {
    let live = true;
    Promise.all([getMaintenanceTree(), listPositionModels(null, { modelId: model.id })])
      .then(([tree, d]) => live && setPlaces(placesFromTree(tree.positions, { model_id: model.id, model_type: "model" }, d.links)),
        (e) => live && setFailed(e));
    return () => { live = false; };
  }, [model.id]);
  if (places?.length) return <PickAndAttach model={model} places={places} onClose={onClose} />;
  return (
    <Modal title={TITLE} onClose={onClose}>
      {failed ? <LoadFailed what="Couldn't read the positions." error={failed} />
        : !places ? <Loading inline as="p" label="Reading the positions…" />
          : <EmptyState card={false} title="No positions yet" body="A position is a place on an asset where a part is fitted. Add an asset first, then put the model on its positions."
                        action={<Link to="/asset-register">Open Assets</Link>} />}
    </Modal>
  );
}

function PickAndAttach({ model, places, onClose }) {
  const [undone, setUndone] = useState("");
  const at = useAttachToPositions({ model: model.name, link: { model_id: model.id, model_type: "model" }, places, onDone: setUndone });
  if (at.made) return <PutOn at={at} undone={undone} onClose={onClose} />;
  const attach = async () => { const why = await at.attach(); if (why) throw new Error(why); };
  return (
    <FormModal title={TITLE} submitLabel={attachLabel(at.chosen)} pendingLabel="Attaching…" onClose={onClose} onSubmit={attach}
               canSubmit={at.chosen.length > 0} missing={at.chosen.length ? null : "Tick at least one position."}>
      <PositionsToPick at={at} intro={`${model.name} on your assets' positions: each is forecast from it, at its own age.`} />
    </FormModal>
  );
}

// What went on, and the way back.
function PutOn({ at, undone, onClose }) {
  return (
    <Modal title={TITLE} onClose={onClose}
           footer={<div className="row">
             {!undone && <Button variant="secondary" onClick={at.undo} disabled={at.busy}>{at.busy ? "Undoing…" : "Undo"}</Button>}
             <Button onClick={onClose} disabled={at.busy}>Done</Button>
           </div>}>
      <p role="status">{undone || <>{at.said} {KEPT_ONCE}</>} <Link to="/asset-register">Open Assets</Link></p>
      {at.error && <Callout tone="danger">{at.error}</Callout>}
    </Modal>
  );
}
