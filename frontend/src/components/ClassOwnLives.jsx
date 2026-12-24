import { Link } from "react-router-dom";
import Panel from "./Panel.jsx";
import { formatCount } from "../format.js";

// A class with no model fitted to its pooled history, whose positions each carry a saved life: which, on how
// many, and the way to their forecast (failures and spares), from the asset that holds them. On Forecasts, and on the
// class's Spares tab (`spares`), where the stock to hold is the question, so its link comes first.
//   cls      the position class as GET /classes gives it, with `own_lives`
//   label    its name as the page shows it
//   at       the asset to forecast them from ({id, name}): the one open; else the lowest that holds them all
//   children what the page adds under it (the way in for the positions with no life)
export default function ClassOwnLives({ cls, label = cls.position_class, spares = false, at = null, children = null }) {
  const { positions, lives } = cls.own_lives;
  const from = at || cls.own_lives.from;
  const root = at || cls.own_lives.root;
  const q = from ? `?from=position:${from.id}${root ? `&root=${root.id}` : ""}` : "";
  const nowhere = <p className="mt-2 mb-0">Its {formatCount(positions)} positions sit under no one asset: open Forecast on each asset for its failures and spares.</p>;
  return (
    <Panel.Section title={spares ? `${label}: spares` : `${label}: life models on its positions`} headingLevel={2} page>
      {spares && (from ? (
        <p className="mt-0">How many to hold, from the life models on its positions: <Link to={`/forecasts/spares${q}`}>Spares forecast of {from.name}</Link>.
          It uses each one&apos;s own age and how it runs; the lead time goes in Hold for.</p>
      ) : nowhere)}
      <ul className="m-0">
        {lives.slice(0, 6).map((l) => (
          <li key={l.model_id}><Link to={`/models/${l.model_id}`}>{l.name || "A saved model"}</Link>: {formatCount(l.positions)} of {formatCount(cls.positions)} positions</li>
        ))}
        {lives.length > 6 && <li className="text-muted sm">and {formatCount(lives.length - 6)} more models</li>}
      </ul>
      {!spares && (from ? (
        <p className="mt-2 mb-0">
          Forecast for {from.name} and everything in it: <Link to={`/forecasts/spares${q}`}>Failures and spares</Link>{" · "}
          <Link to={`/forecasts/hours${q}`}>Hours</Link>{" · "}<Link to={`/forecasts/costs${q}`}>Costs</Link>
        </p>
      ) : nowhere)}
      {children}
      <p className="text-muted sm mt-2 mb-0">No model is fitted to the class&apos;s own pooled history, so there is no forecast for the class as one.</p>
    </Panel.Section>
  );
}
