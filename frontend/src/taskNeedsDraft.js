// The draft of what a task needs (labour, tools, parts…) beside what the server last gave, so a panel sends
// only what was changed, and never an old list over a newer one: the same list has other ways in (the
// measuring point a check reads is a tool line, set from the check's Outcome). Pure: tested in
// taskNeedsDraft.test.js.
import { cleanSection, sectionDraft } from "./lsaTab.js";

export const NEED_SECTIONS = ["labour", "tools", "spares", "consumables", "access", "method", "duration_hours"];

const said = (k, value) => JSON.stringify(cleanSection(k, value));
const isBlank = (k, row) => cleanSection(k, [row]) === null; // a line not begun, or not finished: never sent

// What getTaskLsa gave, as {draft, instructions, base}; null while there's none.
export function needsState(data) {
  if (!data) return null;
  const draft = Object.fromEntries(NEED_SECTIONS.map((k) => [k, sectionDraft(k, data.task.resources || {})]));
  const instructions = data.task.instructions || "";
  return { draft, instructions, base: { ...Object.fromEntries(NEED_SECTIONS.map((k) => [k, said(k, draft[k])])), instructions } };
}

// One section with what changed elsewhere since it was read: a line added there comes in, one taken off there
// goes, and what's typed here stays.
function rebased(k, mine, base, fresh) {
  const kept = said(k, fresh);
  if (kept === base) return mine;
  if (!Array.isArray(mine)) return said(k, mine) === base ? fresh : mine;
  if (said(k, mine) === base) return [...fresh, ...mine.filter((x) => isBlank(k, x))];
  const line = (x) => said(k, [x]);
  const before = new Set((JSON.parse(base) || []).map((x) => JSON.stringify([x])));
  const now = new Set(fresh.map(line));
  const here = new Set(mine.map(line));
  return [...fresh.filter((x) => !before.has(line(x)) && !here.has(line(x))),
    ...mine.filter((x) => isBlank(k, x) || !before.has(line(x)) || now.has(line(x)))];
}

// The state against a newer answer: `body` of it is still only what was changed here.
export function rebaseNeeds(state, data) {
  const next = needsState(data);
  if (!state || !next) return next || state;
  return {
    draft: Object.fromEntries(NEED_SECTIONS.map((k) => [k, rebased(k, state.draft[k], state.base[k], next.draft[k])])),
    instructions: state.instructions === state.base.instructions ? next.instructions : state.instructions,
    base: next.base,
  };
}

// What changed, cleaned as the server keeps it, for updateMaintenanceTask; {} when nothing did.
export function needsBody(state) {
  if (!state) return {};
  const resources = {};
  for (const k of NEED_SECTIONS) if (said(k, state.draft[k]) !== state.base[k]) resources[k] = cleanSection(k, state.draft[k]);
  return {
    ...(Object.keys(resources).length ? { resources } : {}),
    ...(state.instructions !== state.base.instructions ? { instructions: state.instructions } : {}),
  };
}

// What was just sent is what's kept now, the draft left as it is: a line being typed stays.
export const needsSent = (state, sent) => state && ({
  ...state,
  base: { ...state.base, ...Object.fromEntries(Object.entries(sent.resources || {}).map(([k, v]) => [k, JSON.stringify(v)])),
    ...("instructions" in sent ? { instructions: sent.instructions } : {}) },
});
