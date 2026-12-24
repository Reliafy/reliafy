import { approvals } from "./api.js";
import useMenuCount from "./useMenuCount.js";

const CHANGED = "reliafy:approvals";

// Tell the menu's count to look again: a request was answered, sent or withdrawn here.
export const approvalsChanged = () => window.dispatchEvent(new Event(CHANGED));

// How many requests wait for this person, and whether the workspace uses
// approvals at all ({count, on}): for the menu. Only a team's workspace can have
// any, so nothing is asked in a personal one.
export default function useApprovalCount({ allowed, workspace }) {
  const team = allowed && workspace && workspace !== "personal" ? workspace : null;
  const found = useMenuCount({ of: team, event: CHANGED, read: approvals.waitingCount });
  return { count: found?.count || 0, on: !!found?.on };
}
