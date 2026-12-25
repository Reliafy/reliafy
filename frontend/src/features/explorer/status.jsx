// The Explorer's empty states and status line.
import { useEffect, useRef } from "react";
import EmptyState from "../../components/ui/EmptyState.jsx";
import { Link } from "react-router-dom";
import FullScreenButton from "../../components/FullScreenButton.jsx";
import { ShowMe } from "../../components/SectionPage.jsx";
import { PlusIcon } from "../../components/LibRows.jsx";
import { showingOnly } from "../../treeControls.js";
import { panelRow } from "../../assetTree.js";
import { ASSETS_LIST_PATH } from "../../maintenanceAssets.js";
import LoadFailed from "../../components/LoadFailed.jsx";
import { classFields } from "../../positionClass.js";
import Loading from "../../components/ui/Loading.jsx";
import { formatCount } from "../../format.js";
import { iconButtonClass } from "../../components/ui/IconButton.jsx";
import { explorerCmms } from "../../explorerTabs.js";
import { HELP, HELP_FMEA, HELP_TREE } from "./pieces.js";

// What the pane says when there's nothing to show, its status line, the row picked, and the Full screen button.
export function useExplorerStatus(scope) {
  const {
    params, root, phone, fmeaOn, rcmOn, measOn, modelsOn, missionTabOn, tasksOn, opsOn, data, mode, notPlaced, error, query, setQuery, chips,
    setChips, setRpnRaw, setModal, fullBtn, full, toggleFull, load, rcmError, say, meas, pmodels, pops, pmissions, ptasks, whole, display, filter,
    focus, selPos, detailKey, openFit, openSheet, chipsOn, floorOn, tab, rcm,
  } = scope;

  // A filter typed on one tab stays for the next ("HLP-01" finds its rows on every tab), unless it was
  // about rows only that tab has (a failure mode's words) and finds nothing here: then it's cleared,
  // and said, rather than leaving an empty table that reads as "no tasks".
  const typedOn = useRef(tab);
  useEffect(() => { typedOn.current = tab; }, [query]); // eslint-disable-line react-hooks/exhaustive-deps
  const read = !!data && (tasksOn ? !!ptasks.tasks : rcmOn || fmeaOn ? !!rcm : measOn ? !!meas.data : modelsOn ? !!pmodels.links
    : missionTabOn ? !!pmissions.links : opsOn ? !!pops.data : true);
  useEffect(() => {
    if (!read || !query.trim() || typedOn.current === tab || chips.length || !filter || filter.match.size) return;
    say(`Nothing here matches “${query.trim()}”, so the filter was cleared.`, "ok", { fade: true });
    setQuery("");
  }, [read, tab, query, filter]); // eslint-disable-line react-hooks/exhaustive-deps

  const nothing = data && (mode === "locations" ? !data.locations.length && !data.positions.length : !data.positions.length);
  const EMPTY = {
    locations: ["No locations yet", "Add the places you look after (a site, a house), the areas and rooms inside them, and the stores."],
  };
  const emptyDetail = error?.gone ? (
    <EmptyState level={2} title="That asset isn’t here" body="It may have been deleted, or the link is an old one."
                action={<Link to={ASSETS_LIST_PATH}>See the assets</Link>} />
  ) : error?.notAllowed ? (
    <EmptyState level={2} title="Not on for this account"
                body="Reliafy Maintenance (positions, locations and work orders) isn't on for this account yet." />
  ) : error ? (
    <LoadFailed onRetry={load} what="Couldn't load the tree." error={error.text} />
  ) : !data ? (
    <Loading card />
  ) : nothing ? (
    <EmptyState level={2} title={EMPTY[mode]?.[0] || "No positions yet"}
                body={EMPTY[mode]?.[1] || "Add the first position, or bring your hierarchy in from Excel."}
                action={mode === "locations" ? (
                  <button type="button" onClick={() => setModal("location")}><PlusIcon /> New location</button>
                ) : (
                  <>
                    <button type="button" onClick={() => setModal("position")}><PlusIcon /> New position</button>
                    <button type="button" className="secondary" onClick={() => openSheet("import")}>Import from Excel</button>
                  </>
                )}
                more={<>
                  <ShowMe help={HELP_TREE}>How to build your asset tree</ShowMe>
                  {explorerCmms() && <>{" · "}<ShowMe help={HELP}>How to build RCM on your asset tree</ShowMe></>}
                  {" · "}
                  <ShowMe help={HELP_FMEA}>How to score an FME(C)A on your asset tree</ShowMe>
                </>} />
  ) : (
    <EmptyState body="Pick a row in the tree to see it here." />
  );

  const paneEmpty = !data ? (error?.gone ? "That asset isn't here." : error?.notAllowed ? "Not on for this account." : error ? "Couldn't load the tree." : "Loading the tree…")
    : filter && notPlaced && !query.trim() && !chips.length ? "Every position is at a location."
    : filter ? (
      <>Nothing matches{query.trim() ? ` “${query.trim()}”` : ""}. <button type="button" className="link" onClick={() => { setQuery(""); setChips([]); setRpnRaw(""); }}>Clear the filter</button></>
    ) : nothing ? `${EMPTY[mode]?.[0] || "No positions yet"}.` : "Nothing here.";

  const n = (count, one, many = `${one}s`) => `${formatCount(count)} ${count === 1 ? one : many}`;
  const what = fmeaOn ? "FME(C)A" : "RCM";
  scope.what = what;
  // The line under the tree's title shows only what needs saying: that the
  // RCM didn't load, or how many rows match the filter. No counts otherwise.
  const statusText = !data ? "" : opsOn && !filter ? (pops.error ? `The operations didn't load: ${pops.error}` : "")
    : measOn && !filter ? (meas.error ? `The measurements didn't load: ${meas.error}` : "")
    : modelsOn && !filter ? (pmodels.error ? `The models didn't load: ${pmodels.error}`
      : pmissions.error ? `The missions didn't load: ${pmissions.error}` : "")
    : missionTabOn && !filter ? (pmissions.error ? `The missions didn't load: ${pmissions.error}` : "")
    : tasksOn && !filter ? (ptasks.error ? `The tasks didn't load: ${ptasks.error}`
      : ptasks.truncated ? `Showing the first ${formatCount(ptasks.tasks.length)} of ${formatCount(ptasks.total)} tasks` : "")
    : rcmOn && !filter
    ? (rcmError ? `The ${what} didn't load: ${rcmError}` : "")
    : filter
    ? [`${n(filter.match.size, "match", "matches")}, shown with what they're inside`, showingOnly([...chipsOn, ...floorOn].map((c) => c.label))].filter(Boolean).join(" · ")
    : "";

  // The Explorer is always one asset (?root=), so there's nothing to say about that; only the
  // positions at no place (?place=none) say what they are, with the way back to the assets.
  const notice = !root && notPlaced && (
    <p className="tp-notice">
      <span className="maint-badge">Not at a location yet</span>{" "}
      <Link to={ASSETS_LIST_PATH}>Back to the assets</Link>
    </p>
  );

  // The panel shows the row from the whole tree, so its way up is the whole path.
  // A via row (a position above a place's positions, assetTree.js VIA) is shown as the position it
  // is (panelRow): its heading, its tab bar and every tab a position has. `treeRow`: the row as
  // the tree has it, for the row's own actions (none on a via row, as in its row menu).
  const treeRow = (phone ? detailKey : focus) != null ? whole.rows.get(phone ? detailKey : focus) ?? null : null;
  const row = panelRow(treeRow);
  const posRow = selPos != null ? panelRow(display.rows.get(selPos)) : null;
  // ?fit_prior=<library record> (the Library page's Use as a prior…): the fit opens in the table
  // area on the position picked with that record as the prior; with none picked, the tab says to pick one.
  const fitPrior = params.get("fit_prior");
  useEffect(() => {
    if (!fitPrior || !data || !modelsOn) return;
    if (posRow?.type !== "pos") { say("Pick the position to fit, then Life model › Fit a life model… (the record is chosen for you).", "ok"); return; }
    // ?fit_prior_cov=<JSON>: the record's covariates given on the Library page.
    let covariates = {};
    try { covariates = JSON.parse(params.get("fit_prior_cov") || "{}") || {}; } catch { covariates = {}; }
    openFit({ id: posRow.key, name: posRow.ref.name || "(no name)", ...classFields(posRow.ref) },
      { start: { method: "bayes", priorKind: "library", recordId: fitPrior, covariates },
        query: (q) => { q.delete("fit_prior"); q.delete("fit_prior_cov"); } });
  }, [fitPrior, data, modelsOn, posRow?.key]); // eslint-disable-line react-hooks/exhaustive-deps
  // The heading's Full screen: the tree pane's icon button (IconButton's look; its name
  // and the F key in the tooltip), on a phone too (no key there).
  const fullButton = (
    <FullScreenButton ref={fullBtn} full={full} onClick={toggleFull} base={iconButtonClass({ variant: "secondary" })}
                      shortcut={phone ? "" : "F"} shortcutNote={phone ? "" : "also in the tree"} />
  );
  Object.assign(scope, { nothing, emptyDetail, paneEmpty, statusText, notice, treeRow, row, posRow, fullButton });
}
