// What the question before a delete adds when an issue of a report keeps a copy: `also` of useConfirm, so it's
// read while the question is open and never holds it up. An item no issue holds adds nothing.
import { listIssuesHolding } from "./api.js";
import { keptText } from "./reportIssues.js";

export const keptInIssues = (collection, id) => async () => {
  const note = keptText((await listIssuesHolding(collection, id)).issues || []);
  return note ? { note } : {};
};
