import { useCallback, useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { approvals } from "./api.js";

const CHANGED = "reliafy:approvals";
const EVERY_MS = 60_000; // at most this often while moving about the app

// Tell the menu's count to look again: a request was answered, sent or withdrawn here.
export const approvalsChanged = () => window.dispatchEvent(new Event(CHANGED));

// How many requests wait for this person, and whether the workspace uses
// approvals at all ({count, on}): for the menu. Read when the workspace opens,
// after an answer, and as they move about the app, at most once a minute. Only
// a team's workspace can have any, so nothing is asked in a personal one.
export default function useApprovalCount({ allowed, workspace }) {
  const team = allowed && workspace && workspace !== "personal" ? workspace : null;
  const [state, setState] = useState(null); // {team, at, count, on}
  const { pathname } = useLocation();
  const read = useCallback(() => {
    if (!team) return;
    const at = Date.now();
    setState((s) => (s?.team === team ? { ...s, at } : { team, at, count: 0, on: false }));
    approvals.waitingCount().then((d) => setState((s) => (s?.team === team ? { ...s, count: d.count, on: d.on } : s)))
      .catch(() => {}); // the menu says nothing rather than something wrong
  }, [team]);
  useEffect(() => read(), [read]);
  useEffect(() => {
    window.addEventListener(CHANGED, read);
    return () => window.removeEventListener(CHANGED, read);
  }, [read]);
  useEffect(() => {
    if (state?.team === team && Date.now() - state.at > EVERY_MS) read();
  }, [pathname]); // eslint-disable-line react-hooks/exhaustive-deps
  const mine = state?.team === team && team ? state : null;
  return { count: mine?.count || 0, on: !!mine?.on };
}
