import Fold from "./ui/Fold.jsx";
import { formatCount } from "../format.js";
import Callout from "./ui/Callout.jsx";
import { roleName, roleNames } from "../roleNames.js";

// Rows that give x and a range (xl to xr) both are left out of the fit: said
// loudly on the Data step's x row, never blocking Next. ``reading``: the
// server's reading of the rows (/api/data-reading), whose
// ``x_and_range_rows`` is { count, rows (1-based, the first few), warning }.
export default function XRangeWarning({ reading }) {
  const both = !reading?.error && reading?.x_and_range_rows;
  if (!both) return null;
  const one = both.count === 1;
  const more = both.count - both.rows.length;
  return (
    <Callout tone="warning" role="alert" className="xcn-x-range"
             title={<>
               {formatCount(both.count)} {one ? "row has" : "rows have"} {roleName("x")} and a range ({roleNames(["xl", "xr"])}) both filled,
               so {one ? "it is" : "they are"} left out of the fit.
             </>}>
      <Fold className="xcn-which" title="Which rows">
        <span>
          {one ? "Row" : "Rows"} {both.rows.join(", ")}{more > 0 ? ` and ${formatCount(more)} more` : ""}, counted
          from the first row under the headings. Clear one or the other on each to use {one ? "it" : "them"}.
        </span>
      </Fold>
    </Callout>
  );
}
