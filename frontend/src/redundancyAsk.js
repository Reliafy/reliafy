// Before an RBD is built from a structure: positions inside that look like units of one job
// ("Pump set 1", "Pump set 2") and aren't marked as a redundancy set are asked about, never
// assumed to be in series (rbd_derive.suspected_sets). These turn the answers into the build's
// `arrangements` and say what's still to answer.

export const HOW = [
  { value: "series", label: "Every one needed", title: "In series: the system stops if any one fails" },
  { value: "parallel", label: "Fewer will do", title: "Parallel: all run, and fewer than all can do the job" },
  { value: "standby", label: "Duty and standby", title: "One runs, the others wait to take over (cold standby)" },
];

const key = (set) => (set.position_ids || []).join(",");

// The words for a set: "Pump set 1 and Pump set 2".
export function setNames(set) {
  const n = set.names || [];
  return n.length < 2 ? n.join("") : `${n.slice(0, -1).join(", ")} and ${n[n.length - 1]}`;
}

// answers: {[set key]: {how, k}} -> [{position_ids, how, k}] for the sets answered.
export function arrangementsFrom(sets, answers) {
  return (sets || []).flatMap((s) => {
    const a = answers?.[key(s)];
    if (!a?.how) return [];
    const k = a.how === "series" ? undefined : Math.max(1, Math.min(Number(a.k) || 1, s.position_ids.length - 1));
    return [{ position_ids: s.position_ids, how: a.how, ...(k ? { k } : {}) }];
  });
}

// Whether a set's answer still needs "how many": fewer than all, or duty and standby, among three
// or more (of two, 1 is the only answer).
export function needsK(set, answer) {
  return !!answer?.how && answer.how !== "series" && (set.position_ids || []).length > 2;
}

// Of two, "Fewer will do" or "Duty and standby" can only be 1 of 2: said there and then, beside the
// choice, so it isn't first seen later on the tree or a mission phase. null when
// there's nothing to say (in series, not answered, or three or more, which are asked).
export function onlyKText(set, answer) {
  if (!answer?.how || answer.how === "series" || (set.position_ids || []).length !== 2) return null;
  return answer.how === "standby" ? "1 of 2 runs at once; the other waits to take over." : "1 of 2 needed: either one can do the job.";
}

// Why the build can't go ahead yet (a set not answered, or how many not chosen), or null.
export function askProblem(sets, answers) {
  const open = (sets || []).filter((s) => !answers?.[key(s)]?.how);
  if (open.length) return `Say how ${setNames(open[0])} work together.`;
  const count = (sets || []).filter((s) => needsK(s, answers[key(s)]) && !answers[key(s)].k);
  return count.length ? `Say how many of ${setNames(count[0])} ${answers[key(count[0])].how === "standby" ? "run at once" : "are needed"}.` : null;
}

export const setKey = key;

// The answers as redundancy sets to save on the tree (POST /groups), the same as a build's
// arrangements record them (rbd_derive.apply_arrangements): "Every one needed" as a set where all
// are needed (k = n), "Fewer will do" any k running, "Duty and standby" k running, the rest cold.
// For a new mission built from the tree (MNE-RED-01), which saves them before it's built.
export function groupBodiesFrom(arrangements) {
  return (arrangements || []).map((a) => ({
    name: "", member_ids: a.position_ids,
    k: a.how === "series" ? a.position_ids.length : a.k || 1,
    mode: a.how === "standby" ? "standby" : "active", standby: "cold",
  }));
}
