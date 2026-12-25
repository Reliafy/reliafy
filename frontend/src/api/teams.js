import { request } from "./core.js";

// ---- Teams -------------------------------------------------------------------

export function listTeams() {
  return request("/api/teams");
}

export function createTeam(name) {
  return request("/api/teams", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

export function getTeam(id) {
  return request(`/api/teams/${id}`);
}

export function renameTeam(id, name) {
  return request(`/api/teams/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
}

// A team workspace's time zone (owner only): an IANA name, or null for UTC.
export function setTeamTimeZone(id, timeZone) {
  return request(`/api/teams/${id}/time-zone`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ time_zone: timeZone || null }),
  });
}

// A team workspace's currency symbol (owner only); null or "" is "$".
export function setTeamCurrency(id, symbol) {
  return request(`/api/teams/${id}/currency`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ currency_symbol: symbol || null }),
  });
}

export function deleteTeam(id) {
  return request(`/api/teams/${id}`, { method: "DELETE" });
}

export function inviteTeamMember(id, email) {
  return request(`/api/teams/${id}/members`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email }),
  });
}

export function removeTeamMember(id, uid) {
  return request(`/api/teams/${id}/members/${uid}`, { method: "DELETE" });
}

export function removeTeamInvite(id, email) {
  return request(`/api/teams/${id}/invites/${encodeURIComponent(email)}`, { method: "DELETE" });
}

export function leaveTeam(id) {
  return request(`/api/teams/${id}/leave`, { method: "POST" });
}

// Hand the team to one of its members (owner only): they become its owner if
// they accept. Answers with the team, its `offer` as it stands.
export function offerTeam(id, uid) {
  return request(`/api/teams/${id}/offer`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ member_uid: uid }),
  });
}

export function takeBackTeamOffer(id) {
  return request(`/api/teams/${id}/offer`, { method: "DELETE" });
}

export function acceptTeamOffer(teamId) {
  return request(`/api/teams/${encodeURIComponent(teamId)}/offer/accept`, { method: "POST" });
}

export function declineTeamOffer(teamId) {
  return request(`/api/teams/${encodeURIComponent(teamId)}/offer/decline`, { method: "POST" });
}

// What waits for the signed-in user's answer: team invitations to their (verified) address
// (`invites`: membership starts only when the invitee accepts), and the teams they're in whose
// owner asks them to be the owner (`offers`).
export function listTeamInvites() {
  return request("/api/teams/invites");
}

export function acceptTeamInvite(teamId) {
  return request(`/api/teams/invites/${encodeURIComponent(teamId)}/accept`, { method: "POST" });
}

export function declineTeamInvite(teamId) {
  return request(`/api/teams/invites/${encodeURIComponent(teamId)}/decline`, { method: "POST" });
}
