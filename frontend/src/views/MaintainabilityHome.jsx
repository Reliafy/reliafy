import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { deleteMaintainabilityPrediction, listMaintainabilityPredictions } from "../api.js";
import { relativeTime } from "../instrument.js";
import Chip from "../components/ui/Chip.jsx";
import { SectionHeader, SectionList } from "../components/SectionPage.jsx";
import { StorageCapNotice } from "../components/StorageCap.jsx";
import { PlusIcon, RowActions, RowLink, itemName, rowOpen } from "../components/LibRows.jsx";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import { deleteOrRemoveConfirm } from "../confirm.js";
import { MAINTAINABILITY_GUIDE, MAINTAINABILITY_PATH, plainHeadline } from "../maintainability.js";
import Callout from "../components/ui/Callout.jsx";

const HELP = { guide: MAINTAINABILITY_GUIDE };

// Modelling › Maintainability prediction: the saved predictions (the sample
// among them), and the way to a new one.
export default function MaintainabilityHome() {
  const navigate = useNavigate();
  const [rows, setRows] = useState(null);
  const [error, setError] = useState(null);

  const [loadError, setLoadError] = useState(null);
  const refresh = useCallback(() => {
    setLoadError(null);
    listMaintainabilityPredictions()
      .then((d) => setRows(d.predictions || []))
      .catch(setLoadError);
  }, []);
  useEffect(() => refresh(), [refresh]);

  const confirm = useConfirm();
  const onDelete = async (p) => {
    if (!(await confirm(deleteOrRemoveConfirm(p, "prediction", { name: itemName(p) })))) return;
    try {
      await deleteMaintainabilityPrediction(p.id);
      refresh();
    } catch (err) {
      setError(err.message);
    }
  };

  const pathOf = (id) => `${MAINTAINABILITY_PATH}/${encodeURIComponent(id)}`;
  const newPrediction = <button onClick={() => navigate(`${MAINTAINABILITY_PATH}/new`)}><PlusIcon /> New prediction</button>;

  return (
    <div className="app">
      <SectionHeader
        section="maintainability"
        title="Maintainability prediction"
        purpose="How long repairs take: the mean repair time, the time most repairs are done by, and which parts drive it, from a parts list."
        help={HELP}
        primary={newPrediction}
      />

      {error && <Callout tone="danger">{error}</Callout>}
      <StorageCapNotice kind="maintainability_predictions" one="saved maintainability prediction"
        many="saved maintainability predictions" refreshKey={rows} />

      <SectionList
        loadError={loadError}
        onRetry={refresh}
        rows={rows}
        noun={["prediction", "predictions"]}
        placeholder="Search predictions…"
        fields={(p) => [p.name, p.product?.name, p.headline, plainHeadline(p.headline)]}
        help={HELP}
        empty={{
          title: "No maintainability predictions yet",
          body: "Type or paste a parts list, give each line its repair times, and save the result.",
          action: newPrediction,
        }}
        head={[
          <th key="n" style={{ width: "34%" }}>Prediction</th>,
          <th key="p" className="lib-opt">Product</th>,
          <th key="r">Result</th>,
          <th key="s" className="lib-opt">Saved</th>,
          <th key="a"><span className="sr-only">Actions</span></th>,
        ]}
        render={(p) => (
          <tr key={p.id} className="is-clickable" onClick={rowOpen(navigate, pathOf(p.id))}>
            <td>
              <div className="lib-name">
                <RowLink to={pathOf(p.id)}>{itemName(p)}</RowLink>
                {p.shared_by && <Chip title={`Shared by ${p.shared_by}`}>Shared</Chip>}
              </div>
              <div className="text-muted sm">{p.lines} {p.lines === 1 ? "line" : "lines"}</div>
            </td>
            <td className="lib-opt text-muted sm">{p.product?.name || "—"}</td>
            <td className="text-muted sm">{plainHeadline(p.headline)}</td>
            <td className="text-muted sm lib-opt">{relativeTime(p.updated_at || p.created_at)}</td>
            <RowActions item={p} to={pathOf(p.id)} onDelete={() => onDelete(p)} />
          </tr>
        )}
      />
    </div>
  );
}
