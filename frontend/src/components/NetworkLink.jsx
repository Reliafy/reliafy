// A network's connection: a straight line between the middles of the two things it joins, under the
// blocks. The builder's stepped lines leave a block's right side and enter the next one's left, which on a
// ring ran them round and behind blocks they don't join.
import { BaseEdge, useStore } from "reactflow";

const middle = (n) => n && {
  x: (n.positionAbsolute?.x ?? n.position.x) + (n.width || 0) / 2,
  y: (n.positionAbsolute?.y ?? n.position.y) + (n.height || 0) / 2,
};

export function NetworkLink({ source, target, style }) {
  const a = middle(useStore((s) => s.nodeInternals.get(source)));
  const b = middle(useStore((s) => s.nodeInternals.get(target)));
  if (!a || !b) return null;
  return <BaseEdge path={`M ${a.x},${a.y} L ${b.x},${b.y}`} style={style} />;
}

export const RBD_EDGE_TYPES = { link: NetworkLink };
