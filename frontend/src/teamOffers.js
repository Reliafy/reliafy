// Handing a team to another member: what the owner and the member are told, and the top bar's chip
// for what waits for an answer; and what removing a member and leaving do. The parts that draw it are
// components/TeamOffers.jsx, TeamOfferStanding.jsx and useMakeOwner.js.
import { PRO_PRICE } from "./pricing.js";

// A team is read-only while its owner has no Pro. Said to both people before anything changes.
export const readOnlyUntil = (who) => `This team will be read-only for everyone until ${who} ${who === "you" ? "have" : "has"} Pro.`;

const PRICE = `${PRO_PRICE.amount} ${PRO_PRICE.per}`;

// What Pro means to the member asked to be the owner. The owner's Pro opens the team, and covers nobody
// else: each person who edits needs their own (the server's access.py member_can_edit).
// ``readOnly``: they have none yet, so it says what happens until they do, and what it costs.
export const offerPro = ({ readOnly }) => (readOnly
  ? `${readOnlyUntil("you")} Pro is ${PRICE}, and you can accept before or after you have it. It covers you alone: each other member who edits needs their own, and viewing is free.`
  : "Your Pro plan covers you alone: each other member who edits needs their own, and viewing is free.");

// Beside Members: who can change things here. ``billing`` false (no plans here): everyone can.
export const whoEdits = ({ billing = true } = {}) => (billing
  ? `Free accounts can view. Each person who edits needs their own Pro plan (${PRICE}): the owner's doesn't cover the others. With it, members can edit and delete anything in this workspace, and there's no bin to restore from.`
  : "Members can edit and delete anything in this workspace, and there's no bin to restore from.");

// Taking someone out of the team, and leaving it: who loses what. What they made is the team's, so it stays.
export const removeMemberConfirm = (team, member) => ({
  title: `Remove ${memberName(member)} from ${team.name}?`,
  body: `${memberName(member)} loses access to everything in this team straight away. What they made here stays in the team. You can invite them again later.`,
  confirmLabel: "Remove member",
});
export const leaveTeamConfirm = (team) => ({
  title: `Leave ${team.name}?`,
  body: `Everything in ${team.name} stays with the team, what you made included. You lose access to it, and someone in the team has to invite you again to get back in.`,
  confirmLabel: "Leave team",
});

export const memberName = (m) => m?.name || m?.email || "this member";

// The owner's question before the offer goes out (useConfirm). `member.can_edit` false: they have no Pro, so the
// team would be read-only with them as its owner. `billing` false (no plans here): Pro isn't mentioned.
export function offerConfirm(team, member, { billing = true } = {}) {
  const who = memberName(member);
  return {
    title: `Make ${who} the owner?`,
    body: `${who} has to accept first. Until then you're still the owner of ${team.name}, and you can take the offer back.`,
    lines: [
      `As the owner, ${who} invites and removes people, changes the team's settings and can delete it.`,
      `You stay in the team as a member: you see ${billing ? "everything in it, and edit with your own Pro plan" : "and edit everything in it"}. You can leave when you like.`,
      "Everything in the team stays where it is.",
    ],
    warning: member.can_edit === false ? readOnlyUntil(who) : "",
    confirmLabel: "Send the offer",
    pendingLabel: "Sending…",
    failedWhat: "send the offer",
    destructive: false,
  };
}

// "Make owner…" in the ⋯ menu on a member's row. One offer at a time: greyed, with why, while one waits.
export function makeOwnerItem(team, member, onSelect) {
  const { offer } = team;
  const item = { id: "make-owner", label: "Make owner…", onSelect };
  if (!offer) return item;
  const reason = offer.to === member.uid ? "They've been asked, and haven't answered yet." : `${offer.to_name} has been asked. Take that offer back first.`;
  return { ...item, disabled: true, reason };
}

// What the owner reads while the offer waits for its answer.
export const offerWaiting = (offer) => [
  `You asked ${offer.to_name} to be the owner. They accept or decline on their Home page, or on this one. Until then you're still the owner.`,
  offer.read_only && `If they accept, ${readOnlyUntil(offer.to_name).replace(/^T/, "t")}`,
].filter(Boolean).join(" ");

// The top bar's chip: null when nothing waits, else {label, title}.
export function waitingChip(invites = [], offers = []) {
  const n = invites.length + offers.length;
  if (!n) return null;
  if (!offers.length) {
    return {
      label: n === 1 ? "Team invitation" : `${n} team invitations`,
      title: "Team invitations waiting for your answer: accept or decline them on Home.",
    };
  }
  if (!invites.length) {
    return {
      label: n === 1 ? "Team offer" : `${n} team offers`,
      title: n === 1
        ? `${offers[0].offered_by || "Its owner"} asks you to be the owner of ${offers[0].team_name}: accept or decline on Home.`
        : "Teams you're asked to be the owner of: accept or decline on Home.",
    };
  }
  return { label: `${n} team requests`, title: "Team invitations and offers waiting for your answer: accept or decline them on Home." };
}
