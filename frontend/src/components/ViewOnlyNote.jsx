import Callout from "./ui/Callout.jsx";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import { viewOnlyReason } from "../treeRowMenu.js";

// A block's dialog in a team's workspace this person can only view: said before anything is typed, with a
// button that says what it does. It said "Save block", took the change, and only a small line in the bar
// then said it wasn't kept.
export function useViewOnly() {
  return viewOnlyReason(useWorkspace()?.activeTeam);
}

export const TRY_BLOCK = "Try it, not saved";

export default function ViewOnlyNote({ reason }) {
  if (!reason) return null;
  return (
    <Callout tone="warning" role={null}>
      <p>{reason} You can try a change here and calculate with it, but it isn&rsquo;t saved.</p>
    </Callout>
  );
}
