// Identical units drawn as one block on the builder's canvas (rbdFold.js): a unit's own card, with every
// unit's name and how many there are, on a small stack. The blocks themselves are all still in the diagram.
import { ComponentCard, RBD_NODE_TYPES } from "./RbdNodes.jsx";
import "./RbdUnitsNode.css";

function UnitsNode({ id, data }) {
  return (
    <div className="rbd-units">
      {/* Before the card, so the picture of the diagram draws them behind it too (diagramPicture.js). */}
      <span className="rbd-units-back is-far" />
      <span className="rbd-units-back" />
      <ComponentCard id={data.units.first} nodeId={id} data={data} units={data.units.count} />
    </div>
  );
}

// The builder's node types: a diagram's own, and the box for identical units.
export const BUILDER_NODE_TYPES = { ...RBD_NODE_TYPES, units: UnitsNode };
