// A team of one with approval rules, and the dialogs a held change goes through: for the specs that make changes a
// rule covers (approvals.spec.js, maintenancestory.spec.js).
import { expect, expectHealthy } from "./health.js";

export const M = "/api/maintenance";
export const day = (n) => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10);
export const typed = (iso) => iso.split("-").reverse().join("/");
export const sideways = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

// A team of one, whose rules let the author approve their own (the smoke server has one person).
// `before(send, position)`: what's there before the rule is.
export async function team(page, request, what, rule = {}, before = null) {
  const made = await (await request.post("/api/teams", { data: { name: `Approvals ${Date.now() % 1000000}` } })).json();
  const headers = { "X-Workspace-Id": made.id };
  const send = async (method, path, data) => {
    const res = await request[method](`${M}${path}`, { headers, data });
    expect(res.ok(), `${method} ${path}: ${res.status()} ${await res.text()}`).toBeTruthy();
    return res.json();
  };
  const position = await send("post", "/positions", { name: "Transfer pump" });
  const task = await send("post", `/positions/${position.id}/tasks`, { name: "Check the seal", interval: 30, unit: "days", last_done: day(-20) });
  if (before) await before(send, position);
  const { me } = await send("get", "/approvals/settings");
  if (what) await send("post", "/approvals/rules", { rule: { what, steps: [{ people: [me], need: "any" }], own: true, ...rule } });
  await page.addInitScript((id) => localStorage.setItem("reliafy.workspace", id), made.id);
  const at = (more) => `/asset-register/explorer?root=${position.id}&sel=${position.id}&tab=maintenance${more}`;
  // Somebody says yes to all that waits.
  const approve = async () => {
    for (const r of (await send("get", "/approvals/waiting")).requests) await send("post", `/approvals/${r.id}/answer`, { answer: "approve" });
  };
  return { send, approve, headers, position, task, at, interval: async () => (await send("get", `/tasks/${task.id}/lsa`)).task.interval,
    gone: () => request.delete(`/api/teams/${made.id}`) };
}

// The browser logs a held change's 409 as an error; anything else is one.
export async function healthy(page, problems, label) {
  problems.splice(0, problems.length, ...problems.filter((p) => !/status of 409 \(Conflict\)/.test(p)));
  await expectHealthy(page, problems, { label });
}
export const panel = (page) => page.getByRole("form", { name: /^Task: / });
export const asks = (page) => page.getByRole("dialog", { name: "This needs approval" });
export const sent = (page) => page.getByRole("dialog", { name: "Sent for approval" });

// Send what was just saved for approval, from the dialog that says it needs it.
export async function sendIt(page, reason = "") {
  if (reason) await asks(page).getByLabel("Reason").fill(reason);
  await asks(page).getByRole("button", { name: "Send for approval" }).click();
  await expect(sent(page)).toContainText("Nothing changes until it's approved");
  await sent(page).getByRole("button", { name: "Done" }).click();
  await expect(sent(page)).toHaveCount(0);
}
