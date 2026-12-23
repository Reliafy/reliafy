import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useWorkspace } from "../WorkspaceProvider.jsx";
import { acceptTeamOffer, declineTeamOffer } from "../api.js";
import { useAppConfig } from "../ConfigProvider.jsx";
import { offerPro } from "../teamOffers.js";
import Button from "./ui/Button.jsx";
import Card, { CardHeader } from "./ui/Card.jsx";
import { InlineError } from "./ui/Callout.jsx";
import { Actions, Stack } from "./ui/Layout.jsx";
import ProPrompt from "./ui/ProPrompt.jsx";

// Teams whose owner asks the signed-in user to be the owner: who asks, what an owner does, and
// Accept or Decline. Nothing changes until they accept. Renders nothing when there are none.
//   offers      the ones to show (default: all that wait for this user)
//   onAnswered  runs after an answer (the team's page reads itself again)
export default function TeamOffers({ offers: given, onAnswered, style, className }) {
  const navigate = useNavigate();
  const { billing } = useAppConfig();
  const { offers: waiting, refreshInvites, refreshTeams, setWorkspaceId } = useWorkspace();
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const offers = given || waiting || [];
  if (offers.length === 0) return null;

  const answer = async (offer, accept) => {
    setBusy(offer.team_id);
    setError(null);
    try {
      if (accept) {
        await acceptTeamOffer(offer.team_id);
        await refreshTeams();
        setWorkspaceId(offer.team_id);
        navigate("/team"); // where they now invite people and change its settings
      } else {
        await declineTeamOffer(offer.team_id);
      }
      onAnswered?.();
      await refreshInvites();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(null);
    }
  };

  return (
    <Card style={style} className={className}>
      <CardHeader title="You're asked to be the owner of a team" subtitle="Nothing changes unless you accept." />
      {error && <InlineError>{error}</InlineError>}
      {offers.map((offer) => {
        const by = offer.offered_by || "Its owner";
        return (
          <Stack as="section" key={offer.team_id} aria-label={offer.team_name} className="mt-3">
            <div className="lib-name">{offer.team_name}</div>
            <p className="m-0">
              {by} asks you to be its owner. The owner invites and removes people, changes the team&rsquo;s settings and
              can delete it. An owner can&rsquo;t leave until another member is the owner.
            </p>
            <p className="text-muted m-0">Everything in the team stays where it is, and {by} stays as a member until they leave.</p>
            {offer.read_only
              ? <ProPrompt role={null} className="m-0">{offerPro({ readOnly: true })}</ProPrompt>
              : billing && <p className="text-muted m-0">{offerPro({ readOnly: false })}</p>}
            <Actions>
              <Button variant="secondary" onClick={() => answer(offer, false)} disabled={busy === offer.team_id}>Decline</Button>
              <Button onClick={() => answer(offer, true)} disabled={busy === offer.team_id}>
                {busy === offer.team_id ? "Saving…" : "Accept"}
              </Button>
            </Actions>
          </Stack>
        );
      })}
    </Card>
  );
}
