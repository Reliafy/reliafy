// Handing a team to another member: what the owner and the member are told, and the top bar's chip
// for what waits for an answer. The parts that draw it are components/TeamOffers.jsx, TeamOfferStanding.jsx and useMakeOwner.js.

// A team is read-only while its owner has no Pro. Said to both people before anything changes.
export const readOnlyUntil = (who) => `This team will be read-only until ${who} ${who === "you" ? "have" : "has"} Pro.`;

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
