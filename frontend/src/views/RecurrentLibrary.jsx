import { relativeTime } from "../instrument.js";
import Chip from "../components/ui/Chip.jsx";
import { useNavigate } from "react-router-dom";
import { RowActions, RowLink, itemName, rowOpen } from "../components/LibRows.jsx";
import { SectionList } from "../components/SectionPage.jsx";
import { formatCount } from "../format.js";

// Saved recurrent-event models, laid out like the life-data model list.
// ``models`` is null while loading.
export default function RecurrentLibrary({ models, hrefFor, onDelete, help, empty, loadError = null, onRetry = null }) {
  const navigate = useNavigate();
  return (
    <SectionList
      loadError={loadError}
      onRetry={onRetry}
      rows={models}
      noun={["model", "models"]}
      fields={(m) => [m.name, m.model]}
      help={help}
      empty={empty}
      head={[
        <th key="m" style={{ width: "36%" }}>Model</th>,
        <th key="g">Model</th>,
        <th key="s" className="lib-opt" style={{ width: 90 }}>Systems</th>,
        <th key="f" className="lib-opt" style={{ width: 90 }}>Failures</th>,
        <th key="d" className="lib-opt">Saved</th>,
        <th key="a"><span className="sr-only">Actions</span></th>,
      ]}
      render={(m) => {
        return (
          <tr key={m.id} className="is-clickable" onClick={rowOpen(navigate, hrefFor(m.id))}>
            <td>
              <div className="lib-name">
                <RowLink to={hrefFor(m.id)}>{itemName(m)}</RowLink>
                {m.shared_by && <Chip title={`Shared by ${m.shared_by}`}>Shared</Chip>}
              </div>
            </td>
            <td>{m.model}</td>
            <td className="lib-n lib-opt">{formatCount(m.n_systems ?? 0)}</td>
            <td className="lib-n lib-opt">{m.n_events != null ? formatCount(m.n_events) : "—"}</td>
            <td className="text-muted sm lib-opt">{relativeTime(m.created_at)}</td>
            <RowActions item={m} to={hrefFor(m.id)} onDelete={() => onDelete(m)} />
          </tr>
        );
      }}
    />
  );
}
