import { request } from "../core.js";

// A team's approvals: its groups and rules, "Try it", stand-ins, and the
// requests. Who answers is whoever is signed in; nothing here names them.
// `workspace`: the team these are for when it isn't the one being worked in
// (the Organisation page is always about the organisation's).
export function approvalsApi(workspace = null) {
  const send = (path, method = "GET", body) => request(`/api/maintenance/approvals${path}`, {
    method,
    ...(workspace ? { workspace } : {}),
    ...(body === undefined ? {} : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  });
  const one = (id) => encodeURIComponent(id);
  return {
    settings: () => send("/settings"),
    history: () => send("/history"),
    // rev: the version being changed, so nobody's change is lost under yours.
    saveGroup: ({ id, rev, name, people }) => (id
      ? send(`/groups/${one(id)}`, "PUT", { name, people, rev }) : send("/groups", "POST", { name, people })),
    removeGroup: (id) => send(`/groups/${one(id)}`, "DELETE"),
    saveRule: ({ id, rev, rule }) => (id ? send(`/rules/${one(id)}`, "PUT", { rule, rev }) : send("/rules", "POST", { rule })),
    removeRule: ({ id, rev }) => send(`/rules/${one(id)}?rev=${rev}`, "DELETE"),
    // Which rules a made-up change would meet, and who would be asked. Saves nothing.
    tryIt: (body) => send("/try", "POST", body),
    setStandIn: ({ standIn, from, to, person }) => send("/stand-ins", "POST", { stand_in: standIn, from, to, person }),
    removeStandIn: (id) => send(`/stand-ins/${one(id)}`, "DELETE"),
    // The assets and places a rule can be about.
    places: () => request("/api/maintenance/tree", workspace ? { workspace } : {}),

    waiting: () => send("/waiting"),
    // {count, on}: how many wait for you, and whether this team uses approvals at all.
    waitingCount: () => send("/waiting?count=true"),
    list: (status = "") => send(status ? `?status=${one(status)}` : ""),
    about: (id) => send(`/about/${one(id)}`).then((d) => d.requests),
    get: (id) => send(`/${one(id)}`),
    answer: (id, { answer, text, forPerson }) => send(`/${one(id)}/answer`, "POST", { answer, text, for_person: forPerson }),
    withdraw: (id, reason) => send(`/${one(id)}/withdraw`, "POST", { reason }),
    askAgain: (id, reason) => send(`/${one(id)}/again`, "POST", { reason }),
    retry: (id) => send(`/${one(id)}/retry`, "POST"),
  };
}

// The workspace being worked in.
export const approvals = approvalsApi();
