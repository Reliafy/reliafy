// Approvals (Team settings › Approvals, Maintenance › Approvals): the rule form
// and what it sends, and the words the screens share. What a rule means, and
// whether it can be met, is the server's to say (backend/maintenance/approvals/).
import { dayText } from "./dates.js";

export const APPROVALS_PATH = "/maintenance/approvals";
export const approvalPath = (id) => `${APPROVALS_PATH}?id=${encodeURIComponent(id)}`;
export const MAX_STEPS = 5;

// ---- a rule's form ---------------------------------------------------------------

// Who is asked, as one value of a drop-down: "group:<id>", "people" (then
// chosen by name) or "" (not chosen yet).
const WHO = { who: "", people: [] };
export const blankStep = () => ({ ...WHO, need: "any", count: "2" });

export function blankRule() {
  return {
    name: "", what: [], places: [], byLaw: false, safety: false, cost: "", deferred: "", jobTypes: [],
    steps: [blankStep()], own: false, remind: "3", second: { ...WHO }, after: false,
  };
}

const whoForm = (w) => (w?.group_id ? { who: `group:${w.group_id}`, people: [] }
  : w ? { who: "people", people: w.people || [] } : { ...WHO });

const text = (v) => (v == null ? "" : String(v));

// A saved rule (approvals settings' `rules`) as the form.
export function ruleForm(rule) {
  const when = rule.when || {};
  return {
    name: rule.name || "", what: rule.what || [], places: rule.places || [],
    byLaw: !!when.by_law, safety: !!when.safety, cost: text(when.cost_from), deferred: text(when.deferred_days_from),
    jobTypes: when.job_types || [],
    steps: (rule.steps || []).map((s) => ({
      ...whoForm(s), need: typeof s.need === "number" ? "some" : s.need, count: typeof s.need === "number" ? String(s.need) : "2",
    })),
    own: !!rule.own, remind: text(rule.remind_days), second: whoForm(rule.then_ask), after: !!rule.after,
  };
}

const whoSent = (w) => (w.who.startsWith("group:") ? { group_id: w.who.slice(6) } : { people: w.people });
const whoChosen = (w) => w.who.startsWith("group:") || (w.who === "people" && w.people.length > 0);
const number = (t) => (String(t).trim() === "" ? null : Number(String(t).replace(/,/g, "")));

// The conditions every chosen kind of change has. One that's hidden isn't sent.
export function conditionsOf(what, kinds) {
  const chosen = (kinds || []).filter((k) => what.includes(k.id));
  return (id) => chosen.length > 0 && chosen.every((k) => k.conditions.includes(id));
}

// What the form sends.
export function ruleSent(form, kinds) {
  const has = conditionsOf(form.what, kinds);
  const when = {};
  if (form.places.length) when.at = form.places.map((p) => p.id);
  if (form.byLaw) when.by_law = true;
  if (form.safety) when.safety = true;
  if (has("cost_from") && number(form.cost) != null) when.cost_from = number(form.cost);
  if (has("deferred_days_from") && number(form.deferred) != null) when.deferred_days_from = number(form.deferred);
  if (has("job_types") && form.jobTypes.length) when.job_types = form.jobTypes;
  const remind = number(form.remind);
  return {
    name: form.name.trim(), what: form.what, when, own: form.own, after: form.after, remind_days: remind,
    steps: form.steps.map((s) => ({ ...whoSent(s), need: s.need === "some" ? number(s.count) : s.need })),
    then_ask: remind && whoChosen(form.second) ? whoSent(form.second) : null,
  };
}

const whole = (t, low, high) => { const n = number(t); return Number.isInteger(n) && n >= low && n <= high; };

// What the form still needs before it can be tried or saved ("" when nothing):
// the first thing, named.
export function ruleMissing(form, kinds) {
  const has = conditionsOf(form.what, kinds);
  if (!form.what.length) return "Choose what waits.";
  if (has("cost_from") && form.cost.trim() && !(number(form.cost) > 0)) return "Enter a cost above 0, or leave it empty.";
  if (has("deferred_days_from") && form.deferred.trim() && !whole(form.deferred, 1, 3660)) {
    return "Enter whole days deferred, or leave it empty.";
  }
  for (const [i, s] of form.steps.entries()) {
    if (!whoChosen(s)) return s.who === "people" ? `Choose the people step ${i + 1} asks.` : `Choose who step ${i + 1} asks.`;
    if (s.need === "some" && !whole(s.count, 1, 100)) return `Enter how many must approve at step ${i + 1}.`;
  }
  if (form.remind.trim() && !whole(form.remind, 0, 90)) return "Enter the days before a reminder, from 1 to 90.";
  if (form.second.who === "people" && !form.second.people.length) return "Choose the people asked after the reminder.";
  return "";
}

// The drop-down of who can be asked: the groups, then people by name.
export function whoOptions(groups, empty) {
  return [
    { value: "", label: empty },
    ...(groups || []).map((g) => ({ value: `group:${g.id}`, label: `${g.name} (${g.people.length})` })),
    { value: "people", label: "People by name…" },
  ];
}

// The assets and places a rule can be about, from the asset tree: places first,
// each with the way down to it.
export function placeOptions(tree) {
  const rows = (list, kind, up) => {
    const byId = new Map((list || []).map((r) => [r.id, r]));
    return (list || []).map((r) => {
      const path = [];
      for (let at = byId.get(up(r)); at && path.length < 20; at = byId.get(up(at))) path.unshift(at.name);
      return { value: r.id, label: r.tag && r.tag !== r.name ? `${r.tag} · ${r.name}` : r.name, name: r.name, kind,
        hint: path.join(" › ") || undefined };
    }).sort((a, b) => a.label.localeCompare(b.label));
  };
  const places = rows(tree?.locations, "location", (r) => r.parent?.id || r.parent_id);
  const assets = rows(tree?.positions, "position", (r) => r.parent_id);
  return [
    ...(places.length ? [{ heading: "Places" }, ...places] : []),
    ...(assets.length ? [{ heading: "Assets and positions" }, ...assets] : []),
  ];
}

// ---- "Try it" -------------------------------------------------------------------

// With a rule's form, it starts as one that rule covers.
export function blankTry(rule = null) {
  return { kind: rule?.what[0] || "plan_change", place: rule?.places[0] || null, byLaw: !!rule?.byLaw, safety: !!rule?.safety, cost: rule?.cost || "",
    deferred: rule?.deferred || "", pastLimit: false, jobType: rule?.jobTypes[0] || "", author: "" };
}

// The made-up change it sends: what a real one would say of itself. `place`: {id, name, kind},
// kind "position" or "location".
export function trySent(form, kinds) {
  const has = conditionsOf([form.kind], kinds);
  const context = {};
  if (form.place) context[`${form.place.kind}_ids`] = [form.place.id];
  if (form.byLaw) context.sources = ["statutory"];
  if (form.safety) context.consequences = ["safety"];
  if (has("cost_from") && number(form.cost) != null) context.cost = number(form.cost);
  if (has("deferred_days_from") && number(form.deferred) != null) context.deferred_days = number(form.deferred);
  if (form.pastLimit && ["defer_visit", "skip_visit", "past_limit"].includes(form.kind)) context.past_limit = true;
  if (has("job_types") && form.jobType) context.job_type = form.jobType;
  return { kind: form.kind, context, author: form.author || undefined };
}

// Try it, where the made-up change has no cost: the rules that start at one, which it therefore doesn't meet.
export function noCostNote(rules) {
  const one = rules.length === 1;
  const names = joinNames([...rules.filter((r) => r.this).map(() => "This rule"), ...rules.filter((r) => !r.this).map((r) => `“${r.title}”`)]);
  return `${names} ${one ? "starts" : "start"} at a cost, and this change has none, so ${one ? "it doesn't" : "they don't"} hold it. Give it a cost to see who would be asked.`;
}

// ---- a request in words --------------------------------------------------------

export const STATUS_TONES = { approved: "success", rejected: "danger", sent_back: "warning" };

// Why one closed by itself, as something else settled what it asked for: "request #12 was declined by Sam Lee".
export const overtakenText = (r) => `${r.withdrawn.reason} by ${r.withdrawn.by.name}`;

// "Waiting for Operations supervisors, sent 3 Jan 2027 by Alex", or how it ended.
// `sent: false` leaves out who sent it and when, and that it's an approval, beside something that says so.
export function requestLine(r, { sent = true } = {}) {
  const by = r.asked_by?.name || "someone";
  if (r.status === "waiting") {
    const waiting = `${r.after ? "Done already, waiting for" : "Waiting for"} ${r.waiting_for}`;
    return sent ? `${waiting}, sent ${dayText(r.on)} by ${by}` : waiting;
  }
  if (r.withdrawn?.itself) return `${sent ? "Approval withdrawn" : r.status_label}: ${overtakenText(r)}, ${dayText(r.withdrawn.on)}`;
  const end = r.decided ? `${r.status_label} by ${r.decided.by.name}, ${dayText(r.decided.on)}` : r.status_label;
  return r.why_not_done ? `${end}, and not done yet: ${r.why_not_done}` : end;
}

export const moreText = (n) => `and ${n} more`;
// What a request changes, in one line: the first thing it says, and how many more.
export const whatText = (r) => (r.whats > 1 ? `${r.what}, ${moreText(r.whats - 1)}` : r.what || "");

// Asked before one is withdrawn. A single change goes with its request; a draft somebody keeps doesn't.
export const withdrawText = (r) => `Nobody is asked any more, and the change isn't made. ${r.goes_with_it
  ? "If it's still wanted after that, make the change again." : "You can send it again."}`;

// "2 of 3" for a request with more than one step.
export const stepText = (r) => (r.step && r.of > 1 ? `Step ${r.step} of ${r.of}` : "");

// How one person asked stands, in words.
export function personText(p) {
  const by = p.by ? `${p.by} for ${p.name}` : p.name;
  const said = { approve: "approved", reject: "rejected", send_back: "sent it back" }[p.state];
  if (said) return `${by} ${said}${p.on ? `, ${dayText(p.on)}` : ""}`;
  if (p.state === "author") return `${p.name} made the change, so isn't asked`;
  if (p.state === "left") return `${p.name} can't answer now`;
  return p.stand_in ? `${p.name} (away: ${p.stand_in} stands in)` : p.name;
}

// "any one of them", "all of them", "2 of them": how many must approve.
export function needText(ask) {
  if (ask.need === "all") return "all of them";
  return ask.need === "any" ? "any one of them" : `any ${ask.need} of them`;
}

// As whom someone may answer, when it's for more than themselves.
export function answerAs(ways) {
  return (ways || []).map((w) => ({ value: w.for?.uid || "", label: w.for ? `For ${w.for.name}` : "As myself" }));
}

// Where a request's subject opens, by what it is ("" when it has no page of its own).
const PAGES = {
  Position: "/asset-register/positions/", Location: "/asset-register/locations/", Item: "/asset-register/items/",
  WorkPackage: "/maintenance/packages/", WorkOrder: "/maintenance/work-orders/", Capture: "/maintenance/inbox/", Plan: "/maintenance/plans/",
};
export const subjectLink = (s) => (PAGES[s?.label] ? PAGES[s.label] + encodeURIComponent(s.id) : "");

// What a request's change is to: {label, things: [{name, to}]}, or null when what changes says it all (something new
// has no record yet, and the request is titled by it).
const MANY = 4;
export function changeIsTo(r) {
  const found = (r.to || []).filter((x) => subjectLink(x) || !r.says.some((said) => x.name.startsWith(said)));
  if (!found.length) return null;
  const things = found.slice(0, MANY).map((x) => ({ id: x.id, name: x.name, to: subjectLink(x) }));
  return { label: found[0].label === "Plan" ? "Plan" : "To", things, more: found.length - things.length };
}

// Home's "Waiting for me": the requests to answer, then (for an administrator)
// what nobody can answer.
export function waitingRows(approvals) {
  const rows = (approvals?.requests || []).map((r) => ({
    key: `approval-${r.id}`, kind: "Approve", tone: null, name: r.subject.name, url: approvalPath(r.id),
    detail: `${r.kind_label}, sent ${dayText(r.on)} by ${r.asked_by.name}`, at: null,
  }));
  for (const r of approvals?.problems || []) {
    rows.push({ key: `stuck-${r.id}`, kind: "Nobody can answer", tone: "warning", name: r.subject.name, url: approvalPath(r.id),
      detail: r.stuck.join(" "), at: null });
  }
  return rows;
}

// "Sam Lee stands in for Alex Moore, 3 Jan 2027 to 10 Jan 2027"
export function standInText(x) {
  const when = x.from === x.to ? dayText(x.from) : `${dayText(x.from)} to ${dayText(x.to)}`;
  return `${x.stand_in.name} stands in for ${x.person.name}, ${when}`;
}

// "A", "A and B", "A, B and C"
export const joinNames = (names) => (names.length < 2 ? names[0] || "" : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`);

export const groupLabel = (g) => `${g.name} (${g.people.length})`;
