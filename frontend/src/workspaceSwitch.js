// Where changing workspace leaves you. A page about one item (a client's diagram, a model) stayed on the
// screen under the next workspace's name, so it read as that client's. Now it gives way to the list it
// came from; a list, Home, a calculator or a blank "New…" page stays, and starts again in the new workspace.
import { MENU_ENTRIES, RBDS_PATH } from "./navigation.js";

const PAGES = new Set(MENU_ENTRIES.flatMap((e) => [e.to, ...(e.children || []).map((c) => c.to)]));
// An item's address with no page of its own above it (/a: a printed label's).
const LIST_OF = { "/systems": RBDS_PATH, "/maintenance": "/maintenance/rcm", "/a": "/asset-register" };
const NEW_DIAGRAM = "/systems/b";
// Settings of the workspace itself: Personal has none.
const TEAM_ONLY = "/team";

export function placeAfterSwitch(pathname, workspace) {
  if (pathname === TEAM_ONLY && workspace === "personal") return "/home";
  let at = pathname.replace(/\/+$/, "") || "/home";
  if (at.endsWith("/new") || at === NEW_DIAGRAM) return at;
  // Up to the nearest page in the menu; a page of one word (/settings, /changes) is its own.
  while (!PAGES.has(at) && at.lastIndexOf("/") > 0) at = at.slice(0, at.lastIndexOf("/"));
  return LIST_OF[at] || at;
}

// A workspace's name in two parts, for a bar with no room for all of it: a start that can be cut, and its last
// word or two, which stay. A consultant's teams often start alike, and "Reliability work, C…" was every client.
const END = 12;
export function nameEnds(name) {
  const text = String(name || "");
  if (text.length <= END + 4) return { start: text, end: "" };
  let at = -1;
  for (let i = text.lastIndexOf(" "); i > 0 && text.length - i - 1 <= END; i = text.lastIndexOf(" ", i - 1)) at = i + 1;
  if (at < 0) at = text.length - 8; // one long word at the end
  return { start: text.slice(0, at), end: text.slice(at) };
}
