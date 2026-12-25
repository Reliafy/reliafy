import { distColor, relativeTime } from "../instrument.js";
import Chip from "../components/ui/Chip.jsx";
import { useNavigate } from "react-router-dom";
import { RowActions, RowLink, itemName, rowOpen } from "../components/LibRows.jsx";
import { SectionList } from "../components/SectionPage.jsx";
import { distLabel } from "../allModels.js";
import { listN } from "../modelFrame.js";

// The saved life-data models: the section list (search, your own models,
// then the shared samples). ``models`` is null while loading.
export default function ModelLibrary({ models, hrefFor, onDelete, help, empty, loadError = null, onRetry = null }) {
  const navigate = useNavigate();
  return (
    <SectionList
      loadError={loadError}
      onRetry={onRetry}
      rows={models}
      noun={["model", "models"]}
      fields={(m) => [m.name, m.distribution]}
      help={help}
      empty={empty}
      head={[
        <th key="m" style={{ width: "40%" }}>Model</th>,
        <th key="d">Distribution</th>,
        <th key="n" className="lib-opt" style={{ width: 96 }}>n</th>,
        <th key="s" className="lib-opt">Saved</th>,
        <th key="a"><span className="sr-only">Actions</span></th>,
      ]}
      render={(m) => (
        <tr key={m.id} className="is-clickable" onClick={rowOpen(navigate, hrefFor(m.id))}>
          <td>
            <div className="lib-name">
              <RowLink to={hrefFor(m.id)}>{itemName(m)}</RowLink>
              {m.shared_by && <Chip title={`Shared by ${m.shared_by}`}>Shared</Chip>}
            </div>
          </td>
          <td>
            <Chip dot={distColor(m.distribution)}>
              {distLabel(m.distribution)}
              {m.kind === "regression" && " · PH"}
            </Chip>
          </td>
          <td className="lib-n lib-opt" style={{ whiteSpace: "nowrap" }} title={listN(m).title}>{listN(m).text}</td>
          <td className="text-muted sm lib-opt">{relativeTime(m.created_at)}</td>
          <RowActions item={m} to={hrefFor(m.id)} onDelete={() => onDelete(m)} />
        </tr>
      )}
    />
  );
}
