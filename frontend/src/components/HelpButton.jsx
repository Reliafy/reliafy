import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useLocation } from "react-router-dom";
import { portalHost } from "../fullScreen.js";
import { guides, guidesByCategory, getGuide } from "../guides.js";
import { filterGuideGroups, guideForPath } from "../guideFilter.js";
import { getEntry } from "../reference.js";
import { publicUrl } from "../firebase.js";
import GuideBody from "./GuideBody.jsx";
import ReferenceEntry from "./ReferenceEntry.jsx";
import ListSearch from "./ListSearch.jsx";
import { trapTab, useDialogFocus } from "./focusTrap.js";
import EmptyState from "./ui/EmptyState.jsx";
import IconButton from "./ui/IconButton.jsx";
import { CloseIcon } from "./icons.jsx";

// Open the Help drawer at a specific guide from anywhere (contextual
// "How do I…?" links on features), at a section of it when ``anchor`` names one (an id="…" in its
// text). No shared store needed — a window event. A page with no drawer (a shared link) has nobody
// listening: the public guide opens in a tab instead of nothing happening.
export function openGuide(slug, anchor = null) {
  const e = new CustomEvent("reliafy:help", { detail: { guide: slug, anchor }, cancelable: true });
  if (window.dispatchEvent(e)) window.open(publicUrl(`/guides/${slug}${anchor ? `#${anchor}` : ""}`), "_blank", "noopener");
}

// The same drawer, opened at a model-reference entry — used by the "?" beside
// the distribution and life-stress pickers, so "what actually is expo_weibull?"
// gets answered without leaving the fit you're setting up.
export function openReference(entryId) {
  window.dispatchEvent(new CustomEvent("reliafy:help", { detail: { reference: entryId } }));
}

// The guide of the page on show (its header's "Read the guide": SectionHeader sets it while the
// page is up), for the top bar's "?" to open at. A page without one is matched by its address.
let pageGuide = null;
export function usePageGuide(slug) {
  useEffect(() => {
    if (!slug) return undefined;
    pageGuide = slug;
    return () => { if (pageGuide === slug) pageGuide = null; };
  }, [slug]);
}

const QIcon = () => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"
       strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <circle cx="12" cy="12" r="9" />
    <path d="M9.1 9.2a3 3 0 0 1 5.8 1c0 2-3 2.5-3 4" />
    <path d="M12 17h.01" />
  </svg>
);

// A "?" in the top bar that opens a Help drawer of the product guides, viewable
// in-app next to the UI, at the guide for the page you're on when there is one
// (guideFilter.js guideForPath). Optionally opened straight to a specific guide (used by
// contextual "How do I…" links on complex features), or to a reference entry.
// The list has a filter box (guideFilter.js): what's typed stays while a guide
// is read, so "← All guides" comes back to the same short list; opening the
// drawer afresh clears it.
export default function HelpButton({ openSlug = null }) {
  const { pathname, search } = useLocation();
  const [open, setOpen] = useState(false);
  const [slug, setSlug] = useState(openSlug);
  const [refId, setRefId] = useState(null);
  const [anchor, setAnchor] = useState(null); // the section of the guide asked for
  const [query, setQuery] = useState("");
  const guide = slug ? getGuide(slug) : null;
  const entry = refId ? getEntry(refId) : null;
  const listed = !guide && !entry;
  const groups = listed ? filterGuideGroups(guidesByCategory(), query) : [];

  useEffect(() => {
    const onHelp = (e) => {
      const d = e.detail;
      // Older callers passed a bare slug string; keep that working.
      const next = typeof d === "string" ? { guide: d } : d || {};
      e.preventDefault(); // this page has a drawer (openGuide)
      setAnchor(next.anchor || null);
      setSlug(next.guide || null);
      setRefId(next.reference || null);
      setQuery("");
      setOpen(true);
    };
    window.addEventListener("reliafy:help", onHelp);
    return () => window.removeEventListener("reliafy:help", onHelp);
  }, []);

  // The drawer holds the keyboard like a modal: focus moves in when it opens,
  // Tab stays inside, and focus goes back to the opener when it closes.
  const drawer = useRef(null);
  useDialogFocus(drawer, open);

  // At the section asked for, and again as the pictures above it load, until the reader moves.
  useEffect(() => {
    const root = drawer.current;
    const target = open && slug && anchor ? root?.querySelector(`[id="${CSS.escape(anchor)}"]`) : null;
    if (!target) return undefined;
    const show = () => target.scrollIntoView({ block: "start" });
    const stop = () => root.removeEventListener("load", show, true);
    show();
    root.addEventListener("load", show, true);
    ["wheel", "touchstart", "keydown", "pointerdown"].forEach((t) => root.addEventListener(t, stop, { once: true, passive: true }));
    return stop;
  }, [open, slug, anchor]);

  // Escape closes the drawer, as it does a modal (#302).
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  const back = () => { setSlug(null); setRefId(null); setAnchor(null); };

  return (
    <>
      <button className="plain nav-help-btn" title="Guides & help" aria-label="Help"
              onClick={() => {
                // The guide for the page you're on ("← All guides" lists the rest); none: the list.
                setSlug(openSlug || guideForPath(guides, pathname, search, pageGuide));
                setRefId(null); setAnchor(null); setQuery(""); setOpen(true);
              }}>
        <QIcon />
      </button>
      {open && createPortal(
        <>
          <div className="help-drawer-backdrop" onClick={() => setOpen(false)} />
          <aside className="help-drawer" role="dialog" aria-modal="true" aria-label="Help" ref={drawer} tabIndex={-1}
                 onKeyDown={(e) => trapTab(e, drawer.current)}>
            <div className="help-drawer-head">
              {guide || entry ? (
                <button className="secondary" onClick={back}>← All guides</button>
              ) : (
                <strong>Guides</strong>
              )}
              <IconButton className="modal-close" onClick={() => setOpen(false)} label="Close"><CloseIcon /></IconButton>
            </div>
            {/* Above the scrolling list, so it stays in reach. */}
            {listed && (
              <div className="help-filter">
                <ListSearch value={query} onChange={setQuery} placeholder="Filter guides…" />
              </div>
            )}
            <div className="help-drawer-body">
              {entry ? (
                <>
                  <ReferenceEntry entry={entry} />
                  <p className="mt-4">
                    <a className="link quiet sm"
                       href={publicUrl(`/reference/${entry.family.id}#${entry.id}`)}
                       target="_blank" rel="noreferrer">
                      All {entry.family.title.toLowerCase()} ↗
                    </a>
                  </p>
                </>
              ) : guide ? (
                <>
                  <GuideBody guide={guide} compact />
                  <p className="mt-4">
                    <a className="link quiet sm" href={publicUrl(`/guides/${guide.slug}`)} target="_blank" rel="noreferrer">
                      Open the full guide ↗
                    </a>
                  </p>
                </>
              ) : groups.length === 0 ? (
                <EmptyState inline status className="help-nomatch">
                  No guide matches “{query.trim()}”.{" "}
                  <button type="button" className="link" onClick={() => setQuery("")}>Show all guides</button>
                </EmptyState>
              ) : (
                // Same grouping as the public /guides index, so the two read
                // the same way round.
                groups.map((group) => (
                  <div className="help-group" key={group.category}>
                    <h3 className="help-group-h">{group.category}</h3>
                    <ul className="help-list">
                      {group.items.map((g) => (
                        <li key={g.slug}>
                          <button onClick={() => setSlug(g.slug)}>
                            {g.title}
                            <span className="help-item-task text-muted sm">{g.task}</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                ))
              )}
            </div>
          </aside>
        </>,
        portalHost()
      )}
    </>
  );
}
