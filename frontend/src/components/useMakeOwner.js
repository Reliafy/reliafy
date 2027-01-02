import { offerTeam } from "../api.js";
import { useAppConfig } from "../ConfigProvider.jsx";
import { makeOwnerItem, offerConfirm } from "../teamOffers.js";
import { useConfirm } from "./ConfirmProvider.jsx";

// "Make owner…" for the ⋯ menu on a member's row: what it asks first, then the offer. ``onOffered`` gets the
// team as it then is. None in the organisation's own team: its administrators run it.
export default function useMakeOwner(team, onOffered) {
  const confirm = useConfirm();
  const { billing } = useAppConfig();
  return (member) => (team.organisation ? [] : [makeOwnerItem(team, member, () => confirm({
    ...offerConfirm(team, member, { billing }),
    run: async () => { onOffered(await offerTeam(team.id, member.uid)); return true; },
  }))]);
}
