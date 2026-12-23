import ProPrompt from "./ui/ProPrompt.jsx";
import { keptLine } from "../rbdRuns.js";

// How long simulation runs are kept, in the server's figures (rbdRuns.js keptLine; 7 days free, 90 on
// Pro, #282): the usual Pro notice on the Free plan, one quiet line otherwise. ``data``: GET /api/rbd-runs.
export default function RunsKept({ data }) {
  const kept = keptLine(data);
  if (!kept) return null;
  return kept.upgrade ? <ProPrompt role={null}>{kept.text}</ProPrompt>
    : <p className="rbd-runs-kept text-muted sm">{kept.text}</p>;
}
