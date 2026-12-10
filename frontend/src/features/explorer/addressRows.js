// Rows the Explorer's address names, shown once they're in the tree.
import { useEffect, useRef } from "react";
import { measKey } from "../../explorerMeasurements.js";
import { modelKey } from "../../explorerModels.js";
import { prefetchPosition } from "../../components/TreeDetail.jsx";
import { isRcmRow, openFor } from "../../explorerRcm.js";
import { levelSet } from "../../assetTree.js";

// A row the address names (?point=, ?fm=, ?model=): picked, with its details open, once it's in the tree.
export function useAddressRows(scope) {
  const { params, rcmOn, measOn, modelsOn, setQuery_, version, setOpenBy, rcm, rcmFocus, panel, setPanel, whole, display, selPos } = scope;
  // A link to a point, channel or consumable (?point=, ?channel=, ?consumable=):
  // its row picked and its details open beside the table, once it's in the tree.
  const viewParam = !measOn ? null : params.get("point") ? measKey(params.get("point"))
    : params.get("channel") ? measKey(`channel:${params.get("channel")}`)
      : params.get("consumable") ? measKey(`consumable:${params.get("consumable")}`) : null;
  const viewShown = useRef(null);
  useEffect(() => {
    if (!viewParam || viewShown.current === viewParam || !display.rows.has(viewParam)) return;
    viewShown.current = viewParam;
    scope.reveal(viewParam);
    setPanel(true);
  }, [viewParam, display, setPanel]); // eslint-disable-line react-hooks/exhaustive-deps

  // A link to a failure mode on the RCM tab (?fm=: the forecast's What to enter): its row picked and
  // its details open beside the table (its failure cost, its decision), once it's in the tree.
  const fmParam = rcmOn ? params.get("fm") : null;
  const fmShown = useRef(null);
  useEffect(() => {
    if (!fmParam || fmShown.current === fmParam || !display.rows.has(fmParam)) return;
    fmShown.current = fmParam;
    scope.reveal(fmParam);
    setPanel(true);
  }, [fmParam, display, setPanel]); // eslint-disable-line react-hooks/exhaustive-deps
  // A link to a model on the Models tab (?model=<link id>): its row picked and its details open
  // beside the table, once it's in the tree (a scripted demonstration's links, urlAsks.js).
  const modelParam = modelsOn ? params.get("model") : null;
  const modelShown = useRef(null);
  useEffect(() => {
    const key = modelParam ? modelKey(modelParam) : null;
    if (!key || modelShown.current === key || !display.rows.has(key)) return;
    modelShown.current = key;
    scope.reveal(key);
    setPanel(true);
  }, [modelParam, display, setPanel]); // eslint-disable-line react-hooks/exhaustive-deps
  // The RCM row whose details are open is kept in the address (?fm=), so following a link from the
  // details and pressing Back opens them again (Derryn, 23 Nov 2026). One asked for by the address
  // waits until it's open.
  const fmFromAddress = useRef(!!fmParam);
  useEffect(() => {
    if (!rcmOn) return;
    const key = panel && rcmFocus && isRcmRow(display.rows.get(rcmFocus)) ? rcmFocus : null;
    if (fmFromAddress.current) {
      if (!key) return;
      fmFromAddress.current = false;
    }
    fmShown.current = key;
    setQuery_((q) => { if (key) q.set("fm", key); else q.delete("fm"); });
  }, [rcmOn, panel, rcmFocus]); // eslint-disable-line react-hooks/exhaustive-deps

  const openAfter = useRef(null);
  useEffect(() => {
    const key = openAfter.current;
    if (!key || !rcm || !display.rows.has(key)) return;
    openAfter.current = null;
    const more = openFor(display, key);
    setOpenBy((o) => ({ ...o, positions: new Set([...(o.positions || levelSet(whole, 2)), ...more]) }));
  }, [rcm, display, whole, setOpenBy]);

  // On the RCM tab, the Summary's page for the position picked is read a
  // moment ahead, so switching to Summary shows it whole at once.
  const selIsPos = selPos != null && display.rows.get(selPos)?.type === "pos";
  useEffect(() => {
    if (!rcmOn || !selIsPos) return undefined;
    const t = setTimeout(() => prefetchPosition(selPos, version), 400);
    return () => clearTimeout(t);
  }, [rcmOn, selIsPos, selPos, version]);
  Object.assign(scope, { openAfter });
}
