// What failed, said or put right on a job that has closed: the words its page says it in and what's sent
// (components/WhatFailed.jsx; backend/maintenance/failure_said.py). Pure functions.
import { failureModeBody, failureModeReady } from "./maintenanceModes.js";
import { workOrderPath } from "./maintenanceOrders.js";

// The address that opens a job's page with the question already asked of one of its actions: what a list of
// repairs that named no failure mode links to.
export const ASKED = "failed";
export const sayFailedPath = (workOrderId, actionId) => `${workOrderPath(workOrderId)}?${ASKED}=${encodeURIComponent(actionId)}`;

const can = (wo) => wo?.what_failed?.can || [];
// What may be said of one of a job's actions ({action_id, places, position_id, reason}), or null.
export const sayable = (wo, actionId) => can(wo).find((x) => x.action_id === actionId) || null;
// The same of a corrective job that was closed with nothing recorded.
export const nothingSaid = (wo) => sayable(wo, null);

// The dialog as it opens: which asset, whether it failed (a replacement's), and the failure mode there is now.
export function startSaying(wo, about) {
  const mode = wo.actions.find((a) => a.id === about.action_id)?.failure_mode;
  return {
    at: about.position_id || "",
    // Someone saying what failed is saying it did, whatever the job was closed as.
    failed: about.reason ? true : null,
    mode: mode ? { choice: `id:${mode.id}`, typed: "" } : { choice: "", typed: "" },
  };
}

// The asset's failure modes to choose from, with the one named now if it has been taken off the asset since.
export function modesToOffer(position, wo, about, at) {
  const mode = about.action_id && at === about.position_id && wo.actions.find((a) => a.id === about.action_id)?.failure_mode;
  const own = position?.failure_modes || [];
  return mode && !own.some((m) => m.id === mode.id) ? [...own, mode] : own;
}

// Why it can't be saved yet, or null.
export function sayBlocker(wo, about, form) {
  if (!form.at) return "Choose which asset it was.";
  if (form.failed === false) return about.reason === "planned" ? "It says that already." : null;
  if (!failureModeReady(form.mode)) return "Describe the failure mode.";
  const was = startSaying(wo, about);
  const same = form.at === was.at && form.mode.choice === was.mode.choice && form.mode.choice !== "new";
  if (same && (!about.reason || about.reason === "failure")) return form.mode.choice ? "It says that already." : "Choose the failure mode.";
  if (!form.mode.choice && !about.action_id) return "Choose the failure mode.";
  return null;
}

export function whatToSend(about, form) {
  const { failure_mode_id: id, failure_mode_text: text } = failureModeBody(form.mode);
  return {
    ...(about.action_id ? { action_id: about.action_id } : {}), position_id: form.at,
    ...(form.failed === false ? { reason: "planned" } : {
      ...(about.reason ? { reason: "failure" } : {}),
      ...(id ? { failure_mode_id: id } : { failure_mode_text: text || "" }), // "": it isn't known after all
    }),
  };
}

// What an action says: "Seal leaking", "a planned replacement", "a failure (mode not known)", or null for nothing.
function answer({ text, reason }) {
  if (text) return text;
  if (reason) return reason === "failure" ? "a failure (mode not known)" : reason === "planned" ? "a planned replacement" : "a replacement for another reason";
  return null;
}

// The changes made to one action since the job closed, the first first, each a sentence.
export function changesText(wo, actionId, formatDay) {
  return (wo?.what_failed?.changes || []).filter((c) => c.action_id === actionId).map((c) => {
    const [was, now] = [answer(c.was), answer(c) || "not known"];
    const by = `${c.by ? ` by ${c.by}` : ""} on ${formatDay(c.on)}`;
    if (was) return `Changed${by}, from ${was} to ${now}.`;
    return `Said${by}: ${now}. The job was closed ${c.made ? "with nothing recorded" : "without it"}.`;
  });
}
