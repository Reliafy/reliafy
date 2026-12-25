import { useNavigate } from "react-router-dom";
import { forecastLinks } from "../explorerTasks.js";

// Forecast: Cost · Spares · Hours: a position's way to the left menu's forecast tool, filled in
// from it and everything below it (its models, ages, operating plan and costs). The same addresses
// as the Maintenance tab's row menu Open in ›, made visible on the Summary and Operations tabs,
// where people look for them. Nothing in the Explorer changes; the tool names where it came from.
// The lead "Forecast" is a plain label, not a link (the persona runs, Dec 2026: "Forecast ›" read as one
// and did nothing); `lead={false}` drops it where a heading already says Forecast (the Summary's Section).
// `tab`: the tab it's on, where the tool's "From:" goes back to.
export default function ForecastLinks({ row, root = null, design = false, className = "", lead = true, tab = null }) {
  const navigate = useNavigate();
  const links = forecastLinks(row, root, { design, tab });
  if (!links.length) return null;
  const name = row.ref?.name || "this position";
  return (
    <div className={`fc-links${className ? ` ${className}` : ""}`} role="group" aria-label={`Forecast from ${name}`}>
      {lead && <span className="fc-links-lead">Forecast</span>}
      {links.map((l) => (
        <button key={l.id} type="button" className="secondary sm" title={l.title}
                aria-label={`${l.label} forecast for ${name}`} onClick={() => navigate(l.to)}>
          {l.label}
        </button>
      ))}
    </div>
  );
}
