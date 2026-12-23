// The Explorer's details across the table, and Esc.
import { useEffect, useRef } from "react";
import { getFmeaExcelBlob, getPositionRcm, hasFmeaExcel } from "../../api.js";
import { exportFilename, importSummary, planImportedText, positionRcmCsv } from "../../rcmImport.js";
import { saveText } from "../../sparesPlan.js";
import { cellRow, opensItem, positionOf } from "../../explorerRcm.js";
import { checkValue } from "../../rcmWorksheet.js";
import { COLUMN as FMEA_COLUMN, changedText, checkValue as checkFmeaValue } from "../../fmeaWorksheet.js";
import { saveBlob } from "../../sparesPlan.js";
import { saveErrorText } from "../../confirm.js";
import { hasOpenLayer, isTyping } from "../../fullScreen.js";
import { panelRow } from "../../assetTree.js";

// The RCM's export and import, a cell's edit saved, a row's details opened across the table, and Esc closing what's in the table area.
export function useDetailsAcross(scope) {
  const {
    params, phone, fmeaOn, tasksOn, tableOn, mode, setQuery_, setSelected, setSheet, sheet, detailsHeading, paneSaving, pending, load, loadRcm, ops,
    setSheetFor, sheetFor, setRcmFocus, panel, setPanel, setEditing, expanded, setExpanded, setAddStart, excel, setExcel, say, setTfilters, pkgPane,
    setPkgPane, ptasks, whole, display, focus, selPos, openAfter, panePosition, paneKind, closeRbd, closePane,
  } = scope;
  // A position's RCM (it and everything inside it) as a CSV file, its columns
  // named as the import reads them.
  const exportRcm = (r) => {
    const name = fmeaOn ? "FMECA" : "RCM";
    getPositionRcm(r.key, "below")
      .then((ws) => {
        saveText(positionRcmCsv(ws), exportFilename(r.ref.name, { what: name, rev: ws.position?.rev || scope.designRev }));
        say(`Downloaded the ${scope.what} as CSV.`, "ok", { fade: true });
      }, (e) => say(e.message, "error"));
  };
  scope.exportRcm = exportRcm;
  // The FME(C)A as an Excel file, from the server (the button shows only when
  // the server offers the route: asked once, for the position picked).
  const exportExcel = (r) => {
    getFmeaExcelBlob(r.key)
      .then((blob) => {
        saveBlob(blob, exportFilename(r.ref.name, { what: "FMECA", ext: "xlsx", rev: scope.designRev }));
        say("Downloaded the FME(C)A as Excel.", "ok", { fade: true });
      }, (e) => say(e.message, "error"));
  };
  scope.exportExcel = exportExcel;
  useEffect(() => {
    if (!fmeaOn || excel != null || selPos == null) return;
    hasFmeaExcel(selPos).then(setExcel);
  }, [fmeaOn, excel, selPos, setExcel]);
  // After an import: the RCM and the tree read again, the position opened down
  // to its failure modes, and a few words on what was added.
  // A maintenance plan (the Maintenance tab's): the tasks read again, and how many it added.
  const sheetImported = (result) => {
    const pos = sheetFor;
    setSheetFor(null);
    if (pos.mode === "plan") {
      ptasks.load();
      say(planImportedText(result.counts, pos.name));
      return;
    }
    const { adds, nothing } = importSummary(result.counts);
    openAfter.current = pos.id;
    pending.current = pos.id;
    Promise.resolve(loadRcm()).then(() => load());
    say(nothing ? `Nothing new to add to “${pos.name}”.` : `Added ${adds.join(", ")} to “${pos.name}”.`);
  };
  // One cell changed: checked as the server checks it, then written. The
  // cell (or the panel's field) keeps the text as typed until it's saved; if
  // it isn't (no connection, a refusal), it stays as typed with the reason, to
  // try again. Resolves true once saved, else to the reason.
  const commit = (r, col, raw) => {
    // A refusal shows where the value was typed (under the cell, or the
    // field), the value kept: not as a toast that cuts the reason short.
    // The FME(C)A's columns are checked by its rules (on either tab: the
    // details panel edits them on the RCM tab too); the RCM's by the RCM's.
    const check = FMEA_COLUMN[col] && !FMEA_COLUMN[col].rcm ? checkFmeaValue : checkValue;
    const res = check(col, cellRow(r), raw);
    if (res.error) return res.error;
    // A score or word written over another: the message says both, with Undo (a blank filled in is
    // only "Saved.", so a worksheet typed in isn't a row of messages). It stays while what the new
    // score did to the order is read.
    const c = FMEA_COLUMN[col] && !FMEA_COLUMN[col].rcm ? FMEA_COLUMN[col] : null;
    const was = c ? r.ref[c.field] ?? null : null;
    return ops.set(r, col, res.value).then(() => {
      setEditing((e) => (e && e.key === r.key && e.col === col ? null : e));
      say("Saved.");
      if (was != null && was !== "") scope.setToast({ text: changedText(c, r, was, res.value), undoFn: () => ops.set(r, col, was), duration: 30000, at: Date.now() });
      return true;
    }, (e) => saveErrorText(e, { offline: navigator.onLine === false }));
  };
  // Cells copied from a sheet, pasted into a failure mode's row: [[column, text], ...], every one
  // checked before any is written.
  const commitMany = (r, cells) => {
    const values = {};
    for (const [col, raw] of cells) {
      const res = checkFmeaValue(col, cellRow(r), raw);
      if (res.error) return res.error;
      values[FMEA_COLUMN[col].field] = res.value;
    }
    return ops.setMany(r, values).then(() => {
      setEditing((e) => (e && e.key === r.key ? null : e));
      say(`Saved ${cells.length} cells.`);
      return true;
    }, (e) => saveErrorText(e, { offline: navigator.onLine === false }));
  };
  // A function, standard, failure or mode opened (a double-click on its
  // name, Open… in its menu): picked in the tree, the cell being edited
  // dropped, and its details shown filling the table's room (a phone: the
  // details sheet), the focus on their heading; `start` {add: "std" | "inside"
  // | "task"} opens one of its lists on its add row instead (the focus there).
  // The "No performance standard" and "Not under a functional failure" rows
  // open only to add inside them.
  const openItem = (key, start = null) => {
    const r = panelRow(whole.rows.get(key));
    // A position (a double-click on its row): its own panel, picked as a click does, then expanded.
    if (r?.type === "pos" && !start) {
      setEditing(null);
      setRcmFocus(null);
      setSelected((s) => ({ ...s, [mode]: key }));
      setPanel(true);
      if (!phone) setExpanded(true);
      setTimeout(() => detailsHeading.current?.focus(), 0);
      return;
    }
    if (!opensItem(r) && !(start?.add && (r?.type === "nostd" || r?.type === "unassigned"))) return;
    setEditing(null);
    setRcmFocus(key);
    if (display.rows.has(key)) setSelected((s) => ({ ...s, [mode]: positionOf(r) }));
    setPanel(true);
    if (!phone) setExpanded(true);
    setAddStart(start?.add ? { key, list: start.add, at: Date.now() } : null);
    if (!start?.add) setTimeout(() => detailsHeading.current?.focus(), 0);
  };
  scope.openItem = openItem;
  // Expanded and back: the focus goes into the details' heading, and back to the row.
  const expandDetails = () => {
    setExpanded(true);
    setTimeout(() => detailsHeading.current?.focus(), 0);
  };
  const collapseDetails = () => {
    setExpanded(false);
    setTimeout(() => document.getElementById(`tp-${focus}`)?.focus({ preventScroll: true }), 0);
  };
  // Esc anywhere on the page (the tree too, not only the details) returns
  // from expanded, unless a dialog or menu is open (Esc closes that first) or
  // a field is being typed in. The details' own Esc is handled there.
  const collapseRef = useRef(null);
  collapseRef.current = collapseDetails;
  const wideOn = tableOn && !phone && panel && expanded; // the details across the table
  useEffect(() => {
    if (!wideOn) return undefined;
    const onKey = (e) => {
      if (e.key !== "Escape" || e.defaultPrevented || hasOpenLayer(document) || isTyping(e)) return;
      collapseRef.current?.();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [wideOn]);
  // Esc with the fit or the prediction open: back to the table, unless a dialog, list or menu is
  // open over it (Esc closes that first). Capture phase, so a picker or list over the pane is still
  // seen before its own Escape takes it away.
  const closePaneRef = useRef(null);
  closePaneRef.current = paneKind === "rbd" || paneKind === "mission" ? closeRbd : closePane;
  const paneOpen = !!panePosition;
  useEffect(() => {
    if (!paneOpen) return undefined;
    const onKey = (e) => {
      if (e.key !== "Escape" || e.defaultPrevented || hasOpenLayer(document)) return;
      if (paneSaving.current) return; // saving: it closes itself once saved
      // The RBD builder's own: a block's name or a field being typed in, or its full screen.
      if (e.target?.closest?.(".rbd-shell") && isTyping(e)) return;
      if (document.querySelector(".rbd-builder.is-full") || document.fullscreenElement?.closest?.(".rbd-shell")) return;
      closePaneRef.current?.();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [paneOpen, paneSaving]);
  // Esc with Package… or Add to package… open: back to the table (a list or menu over it first).
  const pkgOpen = !!pkgPane;
  useEffect(() => {
    if (!pkgOpen) return undefined;
    const onKey = (e) => {
      if (e.key !== "Escape" || e.defaultPrevented || hasOpenLayer(document)) return;
      setPkgPane(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [pkgOpen, setPkgPane]);
  // The Maintenance tab's column filters go with it.
  useEffect(() => { if (!tasksOn) setTfilters((f) => (Object.keys(f).length ? {} : f)); }, [tasksOn, setTfilters]);
  // Esc with Excel import and export open: back to the row's details (a dialog or menu over it first).
  const sheetOpen = !!sheet;
  // Another row or another tab picked: its page takes the place of Excel import and export (it stayed
  // over whatever was picked next). Opened from a table's tab, it counts from the Summary it opens on.
  const at = `${focus}|${params.get("tab") || ""}`;
  const sheetAt = useRef(null);
  useEffect(() => {
    if (!sheetOpen) { sheetAt.current = null; return; }
    if (sheetAt.current == null) {
      if (!tableOn) sheetAt.current = at;
    } else if (sheetAt.current !== at) setSheet(null);
  }, [sheetOpen, at, tableOn, setSheet]);
  useEffect(() => {
    if (!sheetOpen) return undefined;
    const onKey = (e) => {
      if (e.key !== "Escape" || e.defaultPrevented || hasOpenLayer(document)) return;
      setSheet(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [sheetOpen, setSheet]);
  // Esc with Merge into another asset open: closes it the same way (the address loses ?merge).
  const mergeOpen = !!params.get("merge");
  const closeMergeRef = useRef(null);
  closeMergeRef.current = () => setQuery_((q) => q.delete("merge"));
  useEffect(() => {
    if (!mergeOpen) return undefined;
    const onKey = (e) => {
      if (e.key !== "Escape" || e.defaultPrevented || hasOpenLayer(document)) return;
      closeMergeRef.current?.();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mergeOpen]);
  Object.assign(scope, { sheetImported, commit, commitMany, expandDetails, collapseDetails, wideOn });
}
