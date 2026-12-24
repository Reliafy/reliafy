// "+ Add block" on the RBD toolbar: add a block without right-clicking (#299); on a phone the
// only way.
import { BLOCK_TYPES } from "../../../components/RbdNodes.jsx";
import { REPAIRABLE_GREYED } from "./constants.js";
import ToolbarMenu from "./ToolbarMenu.jsx";

// What a block is, under its name (the button's name stays the block's).
const What = ({ children }) => <span className="ovm-why" aria-hidden="true">{children}</span>;

export default function AddBlockMenu({
  inPlace, gathering, standbyWraps, network, repairable, addInPlace, addComponentFromMenu, addStandbyFromMenu,
  addPairFromMenu, placeNew, makeKNode, makeBlock, askCount, setKnodeCtx, setModal, blockedBy = null,
}) {
  return (
    <ToolbarMenu label={<span><span aria-hidden="true">+</span><span className="rbd-add-word"> Add block</span></span>} title="Add block: wired in after or alongside what's selected, or in the middle of the canvas"
                 aria="Add block" className="rbd-add-menu" wt="rbd-add" look="sm" blockedBy={blockedBy}>
      {/* In place first, when something is selected (#282); then anywhere. */}
      {inPlace && (
        <>
          {inPlace.name && <p className="rbd-menu-note text-muted xs">Next to {inPlace.name}:</p>}
          {inPlace.items.map((i) => (
            <button key={i.key} className="ovm-item" disabled={!!i.reason} title={i.reason ? undefined : i.title || undefined}
                    onClick={() => addInPlace(i.key)}>
              {i.label}
              {i.reason && <span className="ovm-why">{i.reason}</span>}
            </button>
          ))}
          <div className="rbd-menu-sep" role="separator" />
        </>
      )}
      <button className="ovm-item" onClick={addComponentFromMenu}>Component<What>One part, with its own life</What></button>
      {/* With two or more blocks selected, a junction or vote gathers them as its branches. */}
      <button className="ovm-item" onClick={() => placeNew(makeKNode(1, gathering ? gathering.length : 2), "a junction")}
              title={network ? "A point where lines meet: every line connected to it is joined, and it never fails"
                : gathering ? `The ${gathering.length} selected blocks become branches into it, side by side: any one is enough`
                : "Merge parallel branches back into one — any branch is enough"}>
        {gathering ? `Junction joining the ${gathering.length} selected` : "Junction"}
        {!gathering && <What>{network ? "Joins the lines that meet there" : "Joins side-by-side branches: any one is enough"}</What>}
      </button>
      {/* A vote has no meaning in a network (any working path joins the terminals), so it isn't offered there. */}
      {!network && <button className="ovm-item" onClick={() => {
        setKnodeCtx({ mode: "add", wire: true, n: 1, ...(gathering ? { inputs: gathering.length } : {}) });
        setModal("knode");
      }} title={gathering ? `The ${gathering.length} selected blocks become its branches, side by side; you set how many must work`
        : "A k-of-n vote: select the blocks that vote first, and they're wired into it"}>
        {gathering ? `Voting node over the ${gathering.length} selected…` : "Voting node (MooN)…"}
        {!gathering && <What>Some number of its branches must work: 2 of 3, say</What>}
      </button>}
      <button className="ovm-item" onClick={addStandbyFromMenu}
              title={standbyWraps ? `The ${standbyWraps.count} selected become one standby block in their place: the first on duty, the rest its spares`
                : "Units that run, with spares that take over when one fails: on standby beside them, or on the shelf"}>
        {standbyWraps ? `Standby group of the ${standbyWraps.count} selected` : "Standby group"}
        {!standbyWraps && <What>Units that run, and spares on standby or on the shelf</What>}
      </button>
      {repairable && (
        <button className="ovm-item" onClick={addPairFromMenu}
                title="Two components side by side through a junction: either one keeps the system up. Each is repaired on its own">
          Parallel (two units, 1 of 2)
          <What>Side by side: either one is enough</What>
        </button>
      )}
      {/* On a repairable diagram load-sharing is shown greyed, with why, rather than vanishing. */}
      {[["loadshare", "Load-sharing", "Units sharing a load: when one fails, the rest carry more"],
        ["series", "Series (n identical)", "In a line: every one must work"],
        ["parallel", "Parallel (n identical)", "Side by side: any one is enough, or as many as you say (2 of 3)"],
        ["subsystem", "Sub-system", "Another saved diagram, as one block"]].map(([kind, text, what]) => {
        const greyed = repairable && kind === "loadshare";
        return (
          <button key={kind} className="ovm-item" disabled={greyed}
                  onClick={() => (BLOCK_TYPES[kind]?.count ? askCount(kind)
                    : placeNew(makeBlock(kind), `a ${text.toLowerCase().replace(/ \(.*\)$/, "")} block`))}>
            {BLOCK_TYPES[kind]?.count ? `${text}…` : text}
            {greyed ? <span className="ovm-why">{REPAIRABLE_GREYED}</span> : <What>{what}</What>}
          </button>
        );
      })}
    </ToolbarMenu>
  );
}
