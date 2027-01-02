import { countNewRequests } from "./api.js";
import useMenuCount from "./useMenuCount.js";

const CHANGED = "reliafy:requests";

// Tell the menu's count to look again: a problem was reported, or a request answered, here.
export const requestsChanged = () => window.dispatchEvent(new Event(CHANGED));

// How many requests nobody has answered, for the menu. `on`: whether this person can answer them; nobody else is told.
export default function useRequestCount({ on, workspace }) {
  return useMenuCount({ of: on ? workspace || "personal" : null, event: CHANGED, read: countNewRequests })?.new || 0;
}
