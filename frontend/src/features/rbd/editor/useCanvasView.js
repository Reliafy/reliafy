// The RBD editor's view of its canvas: full screen, the builder's measured width, the canvas's
// height, and fitting the diagram to it (after a load, a resize, the Phased mission pane opening).
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useReactFlow } from "reactflow";
import useFullScreen from "../../../components/useFullScreen.js";
import { CANVAS_MIN, FRAME_BOTTOM, PHONE_CANVAS, fitOptionsFor } from "./constants.js";

export default function useCanvasView({ embedded, phasesOpen, phone, tab }) {
  const wrapper = useRef(null);
  // Full screen (the toolbar and canvas cover the screen). One Builder either
  // way: only its container's classes change, so nothing on the canvas resets.
  const builderRef = useRef(null);
  const fullBtnRef = useRef(null); // the button on show: on the canvas, or Exit in the toolbar
  const moreBtnRef = useRef(null); // ⋯: where Full screen sits when the toolbar is narrow
  // Focus returns to the toolbar's Full screen button, or to ⋯ when that has moved into it.
  const [fullFocusRef] = useState(() => ({
    get current() {
      const b = fullBtnRef.current;
      return b && b.getClientRects().length ? b : moreBtnRef.current;
    },
  }));
  const { full, toggle: toggleFull, exit: exitFull } = useFullScreen(builderRef, { returnFocus: fullFocusRef });
  const { screenToFlowPosition, fitView, getNodes, getEdges, deleteElements } = useReactFlow();
  // The builder's own width (NARROW_BUILDER): measured, as the pane beside the tree is narrower
  // than the screen (and full screen wider than the page). 0 while another tab shows.
  const shellRef = useRef(null);
  const [builderW, setBuilderW] = useState(0);
  useLayoutEffect(() => {
    const el = builderRef.current;
    if (!el) return undefined;
    setBuilderW(el.clientWidth);
    if (typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver(() => setBuilderW(el.clientWidth));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  // A key for the builder: on the page, anywhere; in the Explorer, only from inside the builder
  // (or with nothing focused, after a click on the canvas), so the tree's keys stay the tree's.
  const ownsKey = useCallback((e) => {
    // A key pressed in the Phased mission pane is the pane's, never the canvas's (C, F2, Delete, undo).
    if (e.target?.closest?.(".rbd-phases-pane")) return false;
    if (!embedded) return true;
    const t = e.target;
    return !t || t === document.body || t === document.documentElement || !!shellRef.current?.contains(t);
  }, [embedded]);
  // Fit once React Flow has measured the nodes just set (#309). A saved
  // diagram reopened with blocks off-screen: its load ran in a callback from
  // the first render, whose fitView was React Flow's no-op stand-in (the
  // viewport wasn't ready), and fitting in the next frame came before the
  // nodes had sizes. So: the current fitView, once every one of ``expected``
  // is in the flow with a size (a second at most).
  const fitViewRef = useRef(fitView);
  fitViewRef.current = fitView;
  // The canvas runs down to the bottom of the frame (never under CANVAS_MIN),
  // so a wide, flat diagram doesn't leave the page empty below the card; the
  // fit then centres it. A phone, or a diagram with next to nothing on it
  // (room to build), keeps the whole frame. Returns whether the canvas could
  // be measured (not while its tab is hidden).
  const [canvasH, setCanvasH] = useState(null);
  const sizedRef = useRef(false);
  const sizeCanvas = useCallback(() => {
    const el = wrapper.current;
    const W = el?.clientWidth || 0;
    if (!W) return false;
    const placed = getNodes().filter((n) => n.width && n.height);
    // In the Explorer's table area the canvas fills the pane (CSS), whatever the diagram.
    if (embedded || W < 640 || placed.length <= 3) {
      setCanvasH(null);
      return true;
    }
    const room = window.innerHeight - el.getBoundingClientRect().top - FRAME_BOTTOM;
    setCanvasH(Math.round(Math.max(CANVAS_MIN, room)));
    return true;
  }, [getNodes, embedded]);
  const fitWhenMeasured = useCallback((expected) => {
    const ids = (expected || []).map((n) => n.id);
    let frames = 0;
    const attempt = () => {
      const byId = new Map(getNodes().map((n) => [n.id, n]));
      // One left out of the drawing (a network's In and Out with nothing wired to them) is never measured.
      const ready = ids.every((id) => byId.get(id)?.hidden || (byId.get(id)?.width && byId.get(id)?.height));
      if ((ready && frames > 0) || frames > 60) {
        sizedRef.current = sizeCanvas();
        // Hidden (another tab was opened first): fitted when its tab is shown, by the effect below. A
        // fit to a canvas of no width gave it no position; nor is it animated, as the tab can change
        // before an animation starts.
        if (!sizedRef.current) return;
        // Fit once React Flow has seen the canvas's new height.
        window.requestAnimationFrame(() => window.requestAnimationFrame(() => {
          const W = wrapper.current?.clientWidth;
          if (W) fitViewRef.current({ ...fitOptionsFor(W, embedded), duration: 0 });
          else sizedRef.current = false;
        }));
      } else {
        frames += 1;
        window.requestAnimationFrame(attempt);
      }
    };
    window.requestAnimationFrame(attempt);
  }, [getNodes, sizeCanvas, embedded]);
  // Opening or closing the Phased mission pane narrows or widens the canvas: fit the diagram to it
  // again, so every block stays in view while its phases are picked.
  const phasesFitRef = useRef(phasesOpen);
  useEffect(() => {
    if (phasesFitRef.current === phasesOpen) return;
    phasesFitRef.current = phasesOpen;
    if (!phone && tab === "builder") fitWhenMeasured();
  }, [phasesOpen, phone, tab, fitWhenMeasured]);
  // A diagram loaded while another tab showed is sized when the canvas is.
  useEffect(() => {
    if (tab === "builder" && !sizedRef.current) fitWhenMeasured();
  }, [tab, fitWhenMeasured]);
  // In a pane beside the tree the canvas changes size after the diagram is first fitted (the tree
  // takes its width once its rows are read), which left the diagram fitted to a canvas that was
  // no longer there: part of it off one side. So there it is fitted again whenever the canvas
  // changes size, until the reader moves the view themselves. On its own page the canvas is only ever made
  // narrower or wider by the window (a phone turned, a window shrunk): the same, for its width. On a phone its
  // height is what the page leaves it, so a notice above that loads later takes from it: fitted to the taller
  // canvas, a new diagram sat along the bottom, under the zoom buttons.
  const movedRef = useRef(false);
  useEffect(() => {
    const el = wrapper.current;
    if (!el || typeof ResizeObserver === "undefined") return undefined;
    let w = el.clientWidth;
    let h = el.clientHeight;
    let timer = 0;
    const ro = new ResizeObserver(() => {
      const byHeight = embedded || el.clientWidth <= PHONE_CANVAS;
      if (el.clientWidth === w && (!byHeight || el.clientHeight === h)) return;
      const hidden = !w; // shown again on its own tab: the view is as it was left
      w = el.clientWidth;
      h = el.clientHeight;
      if (movedRef.current || !w || !h || (hidden && !embedded)) return;
      window.clearTimeout(timer);
      timer = window.setTimeout(() => fitViewRef.current({ ...fitOptionsFor(w, embedded), duration: 0 }), 60);
    });
    ro.observe(el);
    return () => {
      ro.disconnect();
      window.clearTimeout(timer);
    };
  }, [embedded]);
  // Fit the diagram again a moment after the canvas changes size (the Maintenance plan opening).
  const refitSoon = useCallback(() => {
    window.setTimeout(() => fitView(fitOptionsFor(wrapper.current?.clientWidth || window.innerWidth, embedded)), 80);
  }, [fitView, embedded]);

  return {
    wrapper, builderRef, shellRef, fullBtnRef, moreBtnRef, full, toggleFull, exitFull, builderW, canvasH,
    fitWhenMeasured, fitView, movedRef, ownsKey, refitSoon, screenToFlowPosition, getNodes, getEdges, deleteElements,
  };
}
