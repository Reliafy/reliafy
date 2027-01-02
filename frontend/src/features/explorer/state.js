// The Explorer's own state (useState and useRef only): nothing here reads the server.
import { useUnsavedRef } from "../../useUnsavedSignal.js";
import { useCallback, useEffect, useRef, useState } from "react";
import { MEAS_TABLE_COLS } from "../../components/MeasurementTable.jsx";
import { MODEL_COLUMNS } from "../../components/ModelTable.jsx";
import { freshNow, onFresh } from "../../freshRows.js";
import { paneFromQuery } from "../../tablePane.js";
import { MODEL_USUAL } from "../../explorerModels.js";
import useFullScreen from "../../components/useFullScreen.js";
import { PANE, clampWidth } from "../../assetTree.js";

// The page's own state: what's open and picked, the pane's width, the dialogs, each table's columns, the table-area pane.
export function useExplorerState(scope) {
  const { location, params, saved, rcmOn } = scope;

  const [error, setError] = useState(null);
  const [version, setVersion] = useState(0);
  const [openBy, setOpenBy] = useState(saved.open);
  const [selected, setSelected] = useState(saved.selected);
  const [width, setWidth] = useState(() => clampWidth(saved.width, window.innerWidth));
  // A width the user dragged to (kept); until then the tree column fits its names, the same on every tab (fitWidth below).
  const [widthSet, setWidthSet] = useState(() => !!saved.widthSet);
  // The edge dragged (or ← →): kept; double-clicked (back to the usual width): fitted again.
  const onWidth = useCallback((w) => {
    setWidth(w);
    setWidthSet(w !== PANE.initial);
  }, []);
  const [collapsed, setCollapsed] = useState(saved.collapsed);
  const [query, setQuery] = useState("");
  const [chips, setChips] = useState([]);
  // The FME(C)A tab's "RPN at least" (as typed; a whole number 1 to 1,000 filters, blank doesn't).
  const [rpnRaw, setRpnRaw] = useState("");
  // The level each arrangement was last opened to from the ⋯ menu (null once
  // rows are opened or closed one by one; the usual level before any).
  const [levelBy, setLevelBy] = useState({});
  const [fopen, setFopen] = useState(null);
  const [scrollTo, setScrollTo] = useState(null);
  const [modal, setModal] = useState(null);
  // Excel import and export (TreeSheetPane): {start: "import" | "export", branch: {id, name} | null, n}, in the
  // panel's place beside the tree (no modal), or null. Not a row's: it stays open while rows are picked.
  const [sheet, setSheet] = useState(null);
  const mergeHeading = useRef(null);
  const sheetHeading = useRef(null);
  // The Summary tab's row menu: the row a new position or location goes
  // inside, and the row being renamed, moved or retired ({kind, row}).
  const [newParent, setNewParent] = useState(null);
  const [newAt, setNewAt] = useState(null); // New position here: the place it's made at
  // Positions just added (freshRows.js), newest last: marked under their parent, and asked about
  // when one looks like a sibling (treeAsk.js). Dismissed questions, and one being answered.
  const [fresh, setFresh] = useState(freshNow);
  useEffect(() => onFresh(setFresh), []);
  const [askDismissed, setAskDismissed] = useState(() => new Set());
  const [askBusy, setAskBusy] = useState(false);
  const [rowModal, setRowModal] = useState(null);
  // A failure report being filed ({id, name}: the position; select: the row
  // to show it under on the Failure reports tab once filed).
  const [reportFor, setReportFor] = useState(null);
  const [eventFor, setEventFor] = useState(null); // Log an event…: {id, name} of the position
  const [buildFor, setBuildFor] = useState(null); // the product the row menu's Build an item… is for
  const headingRef = useRef(null);
  const detailsHeading = useRef(null);
  const frame = useRef(null);
  const fullBtn = useRef(null);
  // The "…" items the tab's body gives (the failure reports', measurements',
  // signals': panelMenu.js), and the RCM's column chooser opened from it.
  const [tabMenu, setTabMenu] = useState(null);
  const [colsOpen, setColsOpen] = useState(false);
  // The Measurements tab: its columns (remembered), and a dialog its actions open.
  const [measCols, setMeasColsState] = useState(() => {
    try {
      const got = JSON.parse(localStorage.getItem("reliafy.measurements.treecols") || "null");
      if (Array.isArray(got) && got.length) return MEAS_TABLE_COLS.map((c) => c.id).filter((id) => got.includes(id));
    } catch { /* storage blocked: the usual columns */ }
    return MEAS_TABLE_COLS.map((c) => c.id);
  });
  const setMeasCols = (next) => {
    setMeasColsState(next);
    try { localStorage.setItem("reliafy.measurements.treecols", JSON.stringify(next)); } catch { /* not kept */ }
  };
  const [measModal, setMeasModal] = useState(null);
  // The Modelling tab: its columns (remembered; B10 is offered in Columns…), and a dialog its actions open.
  const [modelCols, setModelColsState] = useState(() => {
    try {
      const got = JSON.parse(localStorage.getItem("reliafy.models.treecols") || "null");
      if (Array.isArray(got) && got.length) return MODEL_COLUMNS.map((c) => c.id).filter((id) => got.includes(id));
    } catch { /* storage blocked: the usual columns */ }
    return MODEL_USUAL;
  });
  const setModelCols = (next) => {
    setModelColsState(next);
    try { localStorage.setItem("reliafy.models.treecols", JSON.stringify(next)); } catch { /* not kept */ }
  };
  const [modelModal, setModelModal] = useState(null);
  // Add a life model… (#1005): the position whose parameters form is open beside the Models tab's table.
  const [lifeAdd, setLifeAdd] = useState(null);
  // "Fit a life model…", "Add a prediction…" and a position's RBD fill the table area (?fit= /
  // ?predict=<position id>, ?rbd=<RBD id>&on=<position id>, so a reload keeps it open;
  // tablePane.js), the tree kept beside it (Derryn, 9 Nov 2026: "It shouldn't be a modal itself").
  // `paneSeed`: what the opener chose for it ({kind, id, start, link, built, n}); a reload opens it
  // fresh. `paneDirty`: whether anything in it has been changed
  // (leaving it for another row asks first only then).
  const [paneSeed, setPaneSeed] = useState(null);
  // Rows opened or closed by hand (a chevron, a level, a focus) since the page opened: nothing opens by itself after that.
  const byHand = useRef(false);
  const paneDirty = useUnsavedRef("explorer-pane"); // also the update bar's unsaved signal
  const taskDirty = useUnsavedRef("explorer-task"); // the Maintenance tab's task form, changed and not saved
  const paneKindRef = useRef(null); // the pane open now, for the leave guard (set where it's worked out)
  // The mission open in the pane with unsaved changes (its id), so its tree rows don't show the old
  // figure as if it were final.
  const [unsavedMission, setUnsavedMission] = useState(null);
  const paneSaving = useRef(false);
  const paneHeading = useRef(null);
  const { full, toggle: toggleFull } = useFullScreen(frame, { returnFocus: fullBtn });
  // A row whose details are open on the RCM tab (?fm=) is the one to bring back, before ?sel= (its position).
  const pending = useRef((rcmOn && params.get("fm")) || params.get("sel") || paneFromQuery(params)?.id || location.state?.treeReveal || null);
  Object.assign(scope, {
    error, setError, setVersion, version, byHand, openBy, setOpenBy, selected, setSelected, width, widthSet, onWidth, collapsed, setCollapsed, query,
    setQuery, chips, setChips, rpnRaw, setRpnRaw, levelBy, setLevelBy, fopen, setFopen, scrollTo, setScrollTo, modal, setModal, setSheet, sheet,
    mergeHeading, sheetHeading, newParent, setNewParent, newAt, setNewAt, fresh, askDismissed, setAskDismissed, askBusy, setAskBusy, rowModal,
    setRowModal, reportFor, setReportFor, eventFor, setEventFor, buildFor, setBuildFor, headingRef, detailsHeading, frame, fullBtn, setTabMenu,
    tabMenu, colsOpen, setColsOpen, measCols, setMeasCols, measModal, setMeasModal, modelCols, setModelCols, modelModal, setModelModal, lifeAdd,
    setLifeAdd, paneSeed, setPaneSeed, paneDirty, taskDirty, paneKindRef, setUnsavedMission, unsavedMission, paneSaving, paneHeading, full, toggleFull, pending,
  });
}
