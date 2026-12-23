import Button from "./ui/Button.jsx";
import { fewFailures } from "../fewFailures.js";

// The Model step when the data hold one failure or none: too few for most distributions, so what the same
// rows can still answer is offered before a fit is refused (FitFlow.jsx).
//   split        the rows' failed / running counts (dataSplit)
//   onPrior      () => void, or null when this data can't take a prior
//   onPerDemand  ({ demands, failures }) => void, or null when the page has no such form
export default function FewFailures({ split, onPrior = null, onPerDemand = null }) {
  const few = fewFailures(split, { prior: !!onPrior });
  if (!few || !(onPrior || onPerDemand)) return null;
  return (
    <div className="fit-few stack gap-2" role="group" aria-label="One failure or none">
      <p className="text-muted sm m-0">{few.words}</p>
      <div className="cluster gap-2">
        {onPrior && <Button variant="secondary" size="sm" onClick={onPrior}>Fit with a prior</Button>}
        {onPerDemand && (
          <Button variant="secondary" size="sm" onClick={() => onPerDemand({ demands: few.total, failures: few.failures })}>
            Chance per check ({few.failures} in {few.total})
          </Button>
        )}
      </div>
    </div>
  );
}
