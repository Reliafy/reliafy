import { useNavigate } from "react-router-dom";
import { sameItemsText } from "../datasetFit.js";
import { useModelData } from "../useModelData.js";
import Button from "./ui/Button.jsx";
import Callout from "./ui/Callout.jsx";

// A life model fitted to several rows of the same item (the server's same_items: a compressor's 23
// gaps): each row counts as a unit of its own. Said before the fit, and kept on the result, the
// saved model and a replacement interval, so a model of one machine isn't taken for a fleet's (NEW-J18).
//   dataset    the dataset as read (useModelData), or datasetId to read it here
//   after      on a result: one item only (several items with a few lives each is ordinary)
export default function SameItemsNote({ dataset = null, datasetId = null, after = false }) {
  const navigate = useNavigate();
  const read = useModelData({ datasetId: dataset ? null : datasetId });
  const d = dataset || read;
  const text = sameItemsText(d);
  const one = d?.same_items?.items === 1;
  if (!text || (after && !one)) return null;
  return (
    <Callout tone={one ? "warning" : "info"} role={null} title={text}
             actions={<Button variant="secondary" size="sm" onClick={() => navigate(`/models/recurrent/new?dataset=${encodeURIComponent(d.id)}`)}>Fit a repairable model</Button>}>
      {after ? "This model reads" : "This fit reads"} each row as a unit of its own, as if every repair left it as new. A repairable model follows
      the failures of the same {one ? "item" : "items"} through its repairs, and shows
      whether they&rsquo;re coming faster or slower.
    </Callout>
  );
}
