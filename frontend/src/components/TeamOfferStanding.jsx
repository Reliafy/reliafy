import { useState } from "react";
import { takeBackTeamOffer } from "../api.js";
import { offerWaiting } from "../teamOffers.js";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import TeamOffers from "./TeamOffers.jsx";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";

// On a team's page, while the team is offered to a member who hasn't answered: its owner sees it waiting and
// can take it back; that member answers it here too. Nothing for anybody else, or when there's no offer.
//   onChanged   reads the team again
//   onError     says what went wrong, in the page's own place for it
export default function TeamOfferStanding({ team, onChanged, onError }) {
  const { refreshTeams } = useWorkspace();
  const [busy, setBusy] = useState(false);
  const offer = team.offer;
  if (!offer) return null;
  if (team.role !== "owner") {
    return <TeamOffers className="mb-4" offers={[{ ...offer, team_id: team.id, team_name: team.name }]} onAnswered={onChanged} />;
  }

  const takeBack = async () => {
    setBusy(true);
    onError(null);
    try {
      await takeBackTeamOffer(team.id);
    } catch (err) {
      onError(err.message); // answered meanwhile: the page then shows the team as it is
      refreshTeams();
    }
    onChanged();
    setBusy(false);
  };

  return (
    <Callout role={null} title={`Waiting for ${offer.to_name} to answer`}
             actions={<Button variant="secondary" onClick={takeBack} disabled={busy}>Take the offer back</Button>}>
      <p>{offerWaiting(offer)}</p>
    </Callout>
  );
}
