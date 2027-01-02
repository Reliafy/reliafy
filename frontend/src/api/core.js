import { LOCAL_AUTH, loadAuth } from "../firebase.js";
import { csrfHeaders } from "../localAuth.js";
import { BUILD_HEADER, noteServerBuild } from "../buildCheck.js";
import { noteFailedRequest, trackEvent } from "../telemetry.js";
import { mappingFields } from "../lifeData.js";
import { saveBlob } from "../download.js";
import { forgetRecord } from "../recentOpened.js";
import { throughApproval } from "../approvalAsk.js";

// SSE streaming (the metered assistant) is served straight from Cloud Run to
// bypass Firebase Hosting's CDN, which buffers Server-Sent Events. Cross-origin
// to the run.app host (allowed via backend CORS). Same-origin everywhere the CDN
// isn't in front: self-host (auth disabled) and local dev (no VITE_STREAM_ORIGIN).
const STREAM_ORIGIN =
  import.meta.env.VITE_AUTH_DISABLED === "true" || String(import.meta.env.VITE_AUTH_MODE || "").toLowerCase() === "local"
    ? ""
    : (import.meta.env.VITE_STREAM_ORIGIN || "").replace(/\/+$/, "");

// Activation milestones: fire a product event when the promise resolves.
// These are the funnel steps between "signed up" and "getting value" —
// visible in the first-party traffic reports so acquisition posts can be judged on
// activation, not just signups.
function withEvent(promise, name) {
  return promise.then((result) => {
    trackEvent(name);
    return result;
  });
}

// The signed-in Firebase user, or null (signed out, or auth disabled for local
// dev). The SDK is loaded on demand; by the time a request runs it's normally
// already in memory (AuthProvider loads it on mount).
async function currentUser() {
  const mod = await loadAuth().catch(() => null);
  return mod?.auth?.currentUser || null;
}

// Attach the current user's Firebase ID token (auto-refreshed by the SDK) to
// every request.
async function authHeaders(forceRefresh = false) {
  // Local accounts: the session cookie goes by itself; changes carry its CSRF token.
  if (LOCAL_AUTH) return csrfHeaders();
  const token = await (await currentUser())?.getIdToken(forceRefresh);
  return token ? { Authorization: `Bearer ${token}` } : {};
}

// Active workspace ("personal" or a team id). Sent on every request so the
// backend scopes reads/writes to the right principal.
const WORKSPACE_KEY = "reliafy.workspace";
// localStorage is absent during SSG prerendering (Node) — default to personal.
const _storage = typeof localStorage === "undefined" ? null : localStorage;
let workspaceId = _storage?.getItem(WORKSPACE_KEY) || "personal";

export function getWorkspace() {
  return workspaceId;
}

export function setWorkspace(id) {
  workspaceId = id || "personal";
  _storage?.setItem(WORKSPACE_KEY, workspaceId);
}

function workspaceHeaders(id = workspaceId) {
  return id && id !== "personal"
    ? { "X-Workspace-Id": id }
    : {};
}

// Tell the build check which build answered (the server's X-Reliafy-Build header).
function noted(res) {
  try {
    noteServerBuild(res.headers?.get(BUILD_HEADER));
  } catch {
    /* never let the check break a request */
  }
  return res;
}

// fetch() with the auth + workspace headers and the same retry/self-heal as
// every JSON call; resolves to the raw Response (for non-JSON downloads).
// `opts.workspace`: the workspace this one call is about, when it isn't the
// one being worked in.
async function authedFetch(url, opts = {}) {
  const send = async (forceRefresh) => {
    const headers = {
      ...(opts.headers || {}),
      ...workspaceHeaders(opts.workspace),
      ...(await authHeaders(forceRefresh)),
    };
    return noted(await fetch(url, { ...opts, headers }));
  };
  let res = await send(false);
  // On a 401, the token may have just expired/been revoked — refresh once and
  // retry before giving up.
  if (res.status === 401 && (await currentUser())) {
    res = await send(true);
  }
  // A 403 on the workspace header means the stored team no longer exists (or
  // we were removed). Self-heal: fall back to the personal workspace and
  // retry once instead of stranding every page on an error.
  if (res.status === 403 && workspaceId !== "personal" && !opts.workspace) {
    const probe = await res.clone().json().catch(() => ({}));
    if (String(probe.detail || "").includes("not a member")) {
      setWorkspace("personal");
      res = await send(false);
    }
  }
  return res;
}

// A change an approval rule holds is asked about, and sent again saying so, on its way (approvalAsk.js).
async function request(url, opts = {}) {
  const res = await throughApproval(authedFetch, url, opts);
  // Deleted, or no longer there: not offered again among what was opened lately.
  if (res.status === 404 || (res.ok && opts.method === "DELETE")) forgetRecord(workspaceId, url);
  return readJson(res);
}

// Share-link endpoints that need no account: a plain fetch, with no auth
// headers and no refresh-and-retry on a 401 (which there means "password
// needed", and on an unlock would spend a second attempt).
async function publicRequest(url, opts = {}) {
  return readJson(noted(await fetch(url, opts)));
}

// A server fault's message with a reference to find its log lines by: the
// error's own when the message has one, else the request's id.
function withReference(res, text) {
  const id = res.status >= 500 ? res.headers?.get("X-Request-Id") : null;
  if (!id) return text;
  noteFailedRequest(id);
  return typeof text !== "string" || /\breference\b/i.test(text) ? text : `${text} (Reference ${id})`;
}

async function readJson(res) {
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(withReference(
      res, data.detail || (res.status === 401 ? "Not authenticated" : `Request failed (${res.status})`)
    ));
    err.status = res.status;
    if (data.code) err.code = data.code;
    err.data = data;
    throw err;
  }
  return data;
}

// The app frame's settings in one request (GET /api/me/bootstrap: the profile,
// roles, time zone, currency, teams, invites, extension pages and Maintenance
// access), read once a session. `shellRead(part, read)` answers a part from it
// the first time the frame asks, and from the part's own route (`read`) every
// time after (a refresh after a change, a workspace switch) or when the
// bootstrap couldn't give it. resetBootstrap: on sign-in, sign-out or a new user.
let bootstrap = null;
const bootstrapUsed = new Set();
export function resetBootstrap() {
  bootstrap = null;
  bootstrapUsed.clear();
  maintenanceAccess = null;
}
export function shellRead(part, read) {
  if (bootstrapUsed.has(part)) return read();
  bootstrapUsed.add(part);
  if (!bootstrap) bootstrap = request("/api/me/bootstrap").catch(() => null);
  return bootstrap.then((b) => (b?.parts && part in b.parts ? b.parts[part] : read()));
}

// The signed-in user's profile (also upserts it on the backend).
export function getMe() {
  return request("/api/me");
}

// The personal workspace's time zone: { time_zone } (an IANA name, or null: UTC).
export function getMyTimeZone() {
  return request("/api/me/time-zone");
}

export function setMyTimeZone(timeZone) {
  return request("/api/me/time-zone", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ time_zone: timeZone || null }),
  });
}

// What the user does: { roles: [...], offer }. No roles: everything shown;
// `offer`: ask, once (new users).
export function getMyRoles() {
  return request("/api/me/roles");
}

export function setMyRoles(roles) {
  return request("/api/me/roles", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ roles }),
  });
}

export function dismissRolesOffer() {
  return request("/api/me/roles/dismiss", { method: "POST" });
}

// The personal workspace's currency symbol: { currency_symbol } ("$" unless set).
export function getMyCurrency() {
  return request("/api/me/currency");
}

export function setMyCurrency(symbol) {
  return request("/api/me/currency", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ currency_symbol: symbol || null }),
  });
}

// Deployment capabilities (public, no auth): { auth, ai, billing }.
export function getAppConfig() {
  return request("/api/config");
}

// List the distributions the backend can fit.
export function getDistributions() {
  return request("/api/distributions");
}

// Upload a CSV and get back its columns + a preview of the first rows.
// The response's ``header_guess`` is 0 when the first row is all numbers
// (data, not names): the fit wizard adds a header first (#434).
export function getColumns(file) {
  const form = new FormData();
  form.append("file", file);
  return request("/api/columns", { method: "POST", body: form });
}


// How a mapping reads the rows, before a fit: { failed, running, left,
// interval, total, notes }, counted as the fit will count them. For
// inspection data (earliest and latest times), which can't be counted from
// the columns' values alone.
export function getDataReading(file, mapping, datasetId = null) {
  const form = new FormData();
  if (datasetId) form.append("dataset_id", datasetId);
  else if (file) form.append("file", file);
  const { x, c, n, xl, xr, tl, tr, c_invert, c_map } = mapping || {};
  appendMapping(form, { x, c, n, xl, xr, tl, tr, c_invert, c_map });
  return request("/api/data-reading", { method: "POST", body: form });
}

// Advanced fit options shared by fit + save: offset (3-parameter), zero
// inflation, limited failure population, fixed parameter values, and a mixture
// component count (mutually exclusive with the rest — see normalize_options),
// the fit method, Best fit's "consider two-mode mixtures" (#236) and Cox PH's
// tie method, strata and cluster columns (#61).
function appendFitOptions(form, { offset, zi, lfp, fixed, mixture, mixture_distribution, how,
                                  include_mixtures, criterion, frailty_family, cox, heuristic, rr, correlated } = {}) {
  if (offset) form.append("offset", "true");
  if (zi) form.append("zi", "true");
  if (lfp) form.append("lfp", "true");
  if (fixed && Object.keys(fixed).length) form.append("fixed", JSON.stringify(fixed));
  if (Number(mixture) > 1) form.append("mixture", String(Number(mixture)));
  if (mixture_distribution) form.append("mixture_distribution", mixture_distribution);
  if (how) form.append("how", how);
  // A probability-plot fit's plotting position and regression direction (only with how = MPP).
  if (how === "MPP" && heuristic) form.append("heuristic", heuristic);
  if (how === "MPP" && rr) form.append("rr", rr);
  if (include_mixtures) form.append("include_mixtures", "true");
  if (criterion) form.append("criterion", criterion);
  if (frailty_family) form.append("frailty_family", frailty_family);
  // Correlated lives: the other lives' columns, each life's distribution and the copula.
  if (correlated) form.append("correlated", JSON.stringify(correlated));
  const coxSet = cox && Object.fromEntries(Object.entries(cox).filter(([, v]) => v));
  if (coxSet && Object.keys(coxSet).length) form.append("cox", JSON.stringify(coxSet));
}

// Column mapping -> form fields. ``mapping`` is { x, c, n, xl, xr, tl, tr }
// -> column name or "", plus the boolean ``c_invert`` (the c column uses
// 1 = failed and must be flipped), sent as "1"/"0" whenever c is mapped, and
// ``c_map`` ({"Failed": 0, "Running": 1}: a status column of words), sent as
// JSON when it has entries (#291).
function appendMapping(form, mapping) {
  for (const [field, value] of mappingFields(mapping)) form.append(field, value);
}

// Fit a model: distribution id, a data source (an uploaded `file` or a saved
// `datasetId`), a column mapping (see appendMapping), and optional covariates
// (array of column names) or a formula string for proportional-hazards models.
// Optional covariate units (#265): {column: unit}, sent as JSON with only the
// ticked covariates that have one.
function appendCovariateUnits(form, covariates, units) {
  const picked = Object.fromEntries(
    (covariates || []).map((c) => [c, String((units || {})[c] || "").trim()]).filter(([, u]) => u)
  );
  if (Object.keys(picked).length) form.append("covariate_units", JSON.stringify(picked));
}

// The zero-failure bound (no unit has failed): lower bounds on life for an assumed Weibull shape.
export function zeroFailureBound(file, mapping, { datasetId, shape = 1, confidence = 0.9, mission = null, unit } = {}) {
  const form = new FormData();
  if (datasetId) form.append("dataset_id", datasetId);
  else if (file) form.append("file", file);
  const { x, c, n, c_invert, c_map } = mapping || {};
  appendMapping(form, { x, c, n, c_invert, c_map });
  form.append("shape", String(shape));
  form.append("confidence", String(confidence));
  if (mission != null) form.append("mission", String(mission));
  if (unit) form.append("unit", unit);
  return request("/api/zero-failure", { method: "POST", body: form });
}

export function fitModel(distribution, file, mapping, { covariates, covariateUnits, formula, unit, datasetId, fitOptions, itemLives } = {}) {
  const form = new FormData();
  if (datasetId) form.append("dataset_id", datasetId);
  else if (file) form.append("file", file);
  appendMapping(form, mapping);
  if (unit) form.append("unit", unit);
  if (formula) {
    form.append("formula", formula);
  } else if (covariates) {
    for (const col of covariates) form.append("z", col);
    appendCovariateUnits(form, covariates, covariateUnits);
  }
  appendFitOptions(form, fitOptions);
  if (itemLives) form.append("item_lives", "true");
  return withEvent(
    request(`/api/fit/${distribution}`, { method: "POST", body: form }),
    "model_fit"
  );
}

function excelForm(file, sheet, headerRow, extra = {}) {
  const form = new FormData();
  form.append("file", file);
  if (sheet) form.append("sheet", sheet);
  if (headerRow != null && headerRow !== "") form.append("header_row", String(headerRow));
  for (const [k, v] of Object.entries(extra)) {
    if (v != null && v !== "") form.append(k, typeof v === "string" ? v : JSON.stringify(v));
  }
  return form;
}

// Which distributions take a mean, and what else each needs (cached).
let meanForms = null;
export function rbdMeanForms() {
  if (!meanForms) {
    meanForms = request("/api/rbd-blocks/mean-forms").then((d) => d.forms).catch((e) => {
      meanForms = null;
      throw e;
    });
  }
  return meanForms;
}
const jsonBody = (method, body) => ({
  method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});

// The header that carries a password-protected link's unlock token.
const UNLOCK_HEADER = "X-Share-Unlock";
const unlockHeaders = (unlock) => (unlock ? { [UNLOCK_HEADER]: unlock } : {});

// The file name from a Content-Disposition header (plain or RFC 5987 form).
function dispositionFilename(header, fallback) {
  if (!header) return fallback;
  const star = /filename\*\s*=\s*(?:UTF-8'')?([^;]+)/i.exec(header);
  if (star) {
    try {
      return decodeURIComponent(star[1].trim().replace(/^"|"$/g, ""));
    } catch {
      /* fall through to the plain form */
    }
  }
  const plain = /filename\s*=\s*"?([^";]+)"?/i.exec(header);
  return plain ? plain[1].trim() : fallback;
}

// Fetch a file with the auth header and hand it to the browser as a download.
async function downloadFile(url, fallbackName, opts = {}, fetcher = authedFetch) {
  const res = await fetcher(url, opts);
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    const err = new Error(withReference(res, data.detail || `Download failed (${res.status})`));
    err.status = res.status;
    throw err;
  }
  const blob = await res.blob();
  const name = dispositionFilename(res.headers.get("Content-Disposition"), fallbackName);
  // Give the browser a moment to start the download before revoking.
  saveBlob(blob, name, { append: true, revokeAfterMs: 1000 });
  return name;
}

// For extension pages (extensions.js): the same authenticated fetch and JSON
// request every call here uses (auth and workspace headers, token refresh).
export { authedFetch, request as apiRequest };

function postJson(url, body) {
  return request(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
}

// What the signed-in user may do with Reliafy Maintenance in the active workspace
// (maintenanceAccess.js): asked once for each workspace they open, and `again` after a change
// to it (work orders turned on or off).
let maintenanceAccess = null; // { workspace, answer }
export function getMaintenanceAccess({ again = false } = {}) {
  if (again || maintenanceAccess?.workspace !== workspaceId) {
    maintenanceAccess = {
      workspace: workspaceId,
      answer: shellRead("maintenance_access", () => request("/api/maintenance/access"))
        .catch(() => ({ allowed: false })),
    };
  }
  return maintenanceAccess.answer;
}

function patchJson(url, body) {
  return request(url, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
}
const sendJson = (method) => (url, body) => request(url, {
  method, headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body),
});
// A position's FME(C)A worksheet as an Excel file (it and everything inside
// it). The route is the server's to offer: `hasFmeaExcel` says whether it
// does (asked once per session, with the one position's small sheet: a HEAD
// would answer 405, which the browser logs as an error; a 404 hides the button).
export const fmeaExcelUrl = (positionId) => `/api/maintenance/positions/${positionId}/fmea.xlsx`;
let fmeaExcel = null;
export async function hasFmeaExcel(positionId) {
  if (fmeaExcel != null) return fmeaExcel;
  try {
    const res = await authedFetch(`${fmeaExcelUrl(positionId)}?scope=this`);
    fmeaExcel = res.status !== 404;
    // Read the answer through, so the request ends (a body left unread stays open).
    await res.arrayBuffer().catch(() => {});
  } catch {
    fmeaExcel = false;
  }
  return fmeaExcel;
}

function putJson(url, body) {
  return request(url, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}
const qs = (params = {}) => {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  const s = q.toString();
  return s ? `?${s}` : "";
};
function positionsQuery(positionIds, within) {
  const q = new URLSearchParams();
  if (positionIds?.length) q.set("position_ids", positionIds.join(","));
  if (within) q.set("within", within);
  const text = q.toString();
  return text ? `?${text}` : "";
}

// For the files beside this one (src/api/): shared plumbing that api.js does not re-export.
export {
  STREAM_ORIGIN, appendCovariateUnits, appendFitOptions, appendMapping, authHeaders, downloadFile,
  excelForm, jsonBody, patchJson, positionsQuery, postJson, publicRequest, putJson, qs, readJson, request,
  sendJson, unlockHeaders, withEvent, workspaceHeaders,
};
