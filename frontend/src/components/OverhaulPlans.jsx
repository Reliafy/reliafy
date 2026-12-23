import "./OverhaulReplace.css";
import { CardHeader } from "./ui/Card.jsx";
import { formatNumber } from "../format.js";
import { formatCost, workspaceCurrency } from "../money.js";
import { vsBestWords } from "../overhaulReplace.js";

// Under a repairable model's overhaul-interval chart: the best interval's cost rate beside the other ways to run the
// system (rows: overhaulAnswer.js intervalPlans), as the analysis saved from it has them. Narrow enough for a phone.
export default function OverhaulPlans({ plans, ut }) {
  return (
    <section aria-label="Against the other plans">
      <CardHeader level={3} title="Against the other plans" />
      <div className="maint-scroll or-scroll or-fit">
        <table className="table table-compact table-numbers">
          <thead>
            <tr>
              <th scope="col">Plan</th>
              <th scope="col" className="num">Interval{ut ? ` (${ut})` : ""}</th>
              <th scope="col" className="num">Cost per {ut ? ut.replace(/s$/, "") : "unit of time"}</th>
              <th scope="col" className="num">Against the best interval</th>
            </tr>
          </thead>
          <tbody>
            {plans.map((p) => (
              <tr key={p.id} className={p.id === "best" ? "or-best" : undefined}>
                <th scope="row">{p.label}</th>
                <td className="num">{p.interval ?? (p.expected_time != null ? `≈ ${formatNumber(p.expected_time)}` : "—")}</td>
                <td className="num">{formatCost(p.cost_rate, workspaceCurrency(), { sig: 4 })}</td>
                <td className="num">{p.id === "best" ? "—" : vsBestWords(p.against).replace(/^costs /, "")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-muted sm mt-1 mb-0">Long-run costs, not discounted.{plans.some((p) => p.expected_time != null) && " ≈ is when that failure comes, on average."}</p>
    </section>
  );
}
