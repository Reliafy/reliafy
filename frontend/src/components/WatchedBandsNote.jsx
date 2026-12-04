import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listSignalChannels } from "../api.js";
import { channelPath } from "../signals.js";
import { useRoles } from "../RolesProvider.jsx";

import Card from "./ui/Card.jsx";
// Risk › Condition monitoring: a line for the people who use Maintenance, pointing at the signal channels
// whose watched bands can be fitted for their time to the limit (each channel's own page).
export default function WatchedBandsNote() {
  const { has } = useRoles();
  const [channels, setChannels] = useState(null);
  useEffect(() => {
    if (!has.maintenance) return;
    listSignalChannels().then((d) => setChannels(d.channels || [])).catch(() => setChannels([]));
  }, [has.maintenance]);
  if (!has.maintenance || !channels || channels.length === 0) return null;
  // A channel opens its own page (spectrum, watch bands, time to the limit).
  const link = channelPath;
  return (
    <Card as="section" aria-label="Signal channels">
      <p className="sg-meta text-muted sm">
        Signal channels: see when a watched band is expected to reach its limit, and send its trend here.{" "}
        {channels.slice(0, 5).map((c, i) => (
          <span key={c.id}>{i ? ", " : ""}<Link className="link quiet" to={link(c)}>{c.name}</Link></span>
        ))}
        {channels.length > 5 ? ` and ${channels.length - 5} more` : ""}.
      </p>
    </Card>
  );
}
