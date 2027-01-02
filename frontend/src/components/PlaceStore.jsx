import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getPlaceStore } from "../api.js";
import { placeStoreText, storesPath } from "../stores.js";
import { useViewOnly } from "./MaintenanceDoor.jsx";
import Panel from "./Panel.jsx";
import { StoreChoiceModal } from "./StoreForms.jsx";

// On a place's page: the store the work there draws its parts from, and the way to the stock kept here.
// Nothing where there's nothing to choose (fewer than two stores) and no stock here.
export default function PlaceStore({ loc }) {
  const viewOnly = useViewOnly();
  const [data, setData] = useState(null);
  const [changing, setChanging] = useState(false);
  useEffect(() => {
    let live = true;
    getPlaceStore(loc.id).then((d) => live && setData(d)).catch(() => {});
    return () => { live = false; };
  }, [loc.id]);
  const text = placeStoreText(data);
  const isStore = !!data?.stores.some((s) => s.id === loc.id);
  if (!text && !isStore) return null;
  return (
    <Panel.Section title="Parts and stock" headingLevel={2} page aside={!viewOnly && data.stores.length > 1 ? (
      <button type="button" className="secondary sm" onClick={() => setChanging(true)}>{data.store ? "Change the store…" : "Set a store…"}</button>) : null}>
      {text && <p className="m-0">{text}</p>}
      {isStore && <p className={text ? "mb-0" : "m-0"}>Parts are kept here. <Link className="link" to={storesPath("stock", { store: loc.id })}>See its stock</Link></p>}
      {changing && (
        <StoreChoiceModal title={`Where parts for ${loc.name} come from`} help="For the work here, and in the places inside it that have none of their own."
                          usual={loc.path.length ? "None: as for the place it's in" : "None set"} value={data.store?.id} stores={data.stores} locationId={loc.id}
                          onClose={() => setChanging(false)} onDone={(d) => { setData(d); setChanging(false); }} />
      )}
    </Panel.Section>
  );
}
