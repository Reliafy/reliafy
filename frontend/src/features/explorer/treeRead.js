// The Explorer's tree read.
import { useCallback, useEffect, useRef } from "react";
import { paneFromQuery } from "../../tablePane.js";
import { getMaintenanceTree, getWorkspaceRcm } from "../../api.js";
import { forgetPositions } from "../../components/TreeDetail.jsx";
import { arrivalNamed, arrivalRoot, assetOfId, rcmPositionOf } from "../../assetTree.js";
import { ASSETS_LIST_PATH, explorerCarry } from "../../maintenanceAssets.js";
import { scopeTree } from "../../products.js";

// The tree's read (`load`), where a link with no asset lands, and what another page left to say.
export function useTreeRead(scope) {
  const { navigate, location, params, root, setData, setDataRoot, setError, setVersion } = scope;

  // The address and router state as they are now, for the tree read's answer (it lands later).
  const here = useRef(null);
  here.current = { params, location, navigate, root };
  // Each tree read is numbered: only the latest one asked for is shown, so a slow earlier read
  // (several quick adds) can't land after a newer one and put back an older tree and count.
  const reads = useRef(0);
  const load = useCallback(() => {
    setError(null);
    const asked = ++reads.current;
    const show = (d) => {
      if (here.current.root !== root) return; // a read for a tree no longer asked for
      if (asked !== reads.current) return; // a newer read is on its way
      forgetPositions();
      setData(scopeTree(d, root));
      setDataRoot(root);
      setVersion((v) => v + 1);
    };
    // One asset open (?root=): read that asset alone, so nothing of another one is sent.
    getMaintenanceTree({ within: root })
      .then((d) => {
        // There's no whole-register Explorer (Derryn, 14 Nov 2026: "If they want to see every
        // asset, they can't. They have to go out and view all the assets and select one at a
        // time."). A link that named a row lands on that row's asset, on its own (arrivalRoot);
        // anything else (the bare address, an old ?all=1 link, a row in no asset) lands on the
        // Assets list, to pick one. The register's read only says where to go: it's never drawn.
        // (?place=none, the positions at no place, is the one view without a root.)
        if (!root) {
          const { params: now, location: at, navigate: go, root: rootNow } = here.current;
          if (rootNow) return undefined; // one asset opened meanwhile: its own read is on its way
          // What the address asked for (a tab, a pane, a Library record to fit) comes along, to
          // the asset picked there.
          const toAssets = () => (now.get("place") ? show(d)
            : go(ASSETS_LIST_PATH, { replace: true, state: { fromExplorer: explorerCarry(now) } }));
          const isolate = (to) => {
            const q = new URLSearchParams(now);
            q.set("root", to);
            go(`${at.pathname}?${q}${at.hash}`, { replace: true, state: at.state });
          };
          const to = arrivalRoot(d, now, paneFromQuery(now)?.id);
          if (to) return isolate(to);
          // A link to an RCM row (a function, a failure mode: a decision's linked working) names
          // no tree row: the position whose RCM holds it says which asset.
          const named = arrivalNamed(d, now);
          if (named) {
            return getWorkspaceRcm().then((rcm) => {
              const pos = rcmPositionOf(rcm, named);
              const asset = pos ? assetOfId(d, pos) : null;
              if (asset) return isolate(asset);
              return toAssets();
            }, toAssets);
          }
          return toAssets();
        }
        return show(d);
      })
      .catch((e) => {
        if (asked !== reads.current) return;
        const refused = e.status === 404 || e.status === 403;
        // One asset asked for and not found: gone (deleted, or an old link) when the whole
        // register still reads; else Maintenance isn't on here.
        if (root && e.status === 404) {
          getMaintenanceTree().then(() => setError({ text: e.message, gone: true }),
                                    () => setError({ text: e.message, notAllowed: true }));
          return;
        }
        setError({ text: e.message, notAllowed: refused });
      });
  }, [root, setData, setDataRoot, setError, setVersion]);
  useEffect(() => load(), [load]);
  // A delete made on a full page (a position or location) comes here with its
  // toast and Undo (the router's state), shown once.
  useEffect(() => {
    const d = location.state?.deleted;
    if (!d) return;
    scope.setToast({ text: d.text, restore: { kind: d.kind, id: d.id, name: d.name }, at: Date.now() });
    scope.announce(`${d.text} Press Control Z to undo.`);
    navigate(`${location.pathname}${location.search}`, { replace: true, state: null });
  }, [location.state]); // eslint-disable-line react-hooks/exhaustive-deps
  // So does a few words about what was just added (Products' ready-made product):
  // beside the heading for a while, or, with more to read, in a toast that stays.
  useEffect(() => {
    const note = location.state?.note;
    if (!note?.text) return;
    if (note.fade) scope.say(note.text, "ok", { fade: true });
    else {
      scope.setToast({ text: note.text, stay: true, at: Date.now() });
      scope.announce(note.text);
    }
    navigate(`${location.pathname}${location.search}`, { replace: true, state: null });
  }, [location.state]); // eslint-disable-line react-hooks/exhaustive-deps
  Object.assign(scope, { load });
}
