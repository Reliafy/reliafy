// Printed labels: a QR code for an asset, an item, a place or a part on its shelf, with its name and code. The code is
// an address with an id in it and nothing else, so it says nothing to somebody who isn't signed in, and a label stays
// good when the asset is renamed or moved. The server's side is backend/maintenance/labels.py. No React.

export const LABELS_PATH = "/asset-register/labels";
export const MAX_LABELS = 500; // printed at once: more would hold the browser up

// The addresses a label's code opens, and which signed-out visitors come back to once they've signed in.
export const scanPath = (id) => `/a/${encodeURIComponent(id)}`;
export const scanAddress = (origin, id) => `${String(origin || "").replace(/\/+$/, "")}${scanPath(id)}`;
export const signInPath = (pathname) => (/^\/a\/[^/]+\/?$/.test(pathname || "") ? `/login?next=${encodeURIComponent(pathname)}` : "/login");

// A part where a store keeps it, by the start of each one's id: what its shelf's label has in its code.
export const shelfId = (partId, locationId) => `${String(partId).slice(0, 12)}-${String(locationId).slice(0, 12)}`;

// Where a scanned label goes, from what the server says it's on. A part has one page, whichever store it's in.
const PAGES = { position: "positions", item: "items", location: "locations" };
export const scannedPage = (found) => (found.kind === "stock" ? `/asset-register/parts/${encodeURIComponent(found.part_id)}`
  : `/asset-register/${PAGES[found.kind]}/${encodeURIComponent(found.id)}`);

export const ALL_STORES = "all";

// The page that prints them: {inside} an asset or place and what's in it (`only`: that one ticked), {item}, {store} (or
// ALL_STORES).
export function labelsPath({ inside, only, item, store } = {}) {
  const q = new URLSearchParams();
  if (inside) q.set("inside", inside);
  if (inside && only) q.set("only", "1");
  if (item) q.set("item", item);
  if (store) q.set("store", store);
  return `${LABELS_PATH}${q.toString() ? `?${q}` : ""}`;
}

// ---- the sizes (mm) ---------------------------------------------------------------------------------

// Three sheets of A4 labels that any stationer sells, and one label to a page for a label printer. `gap`: between
// columns; the labels are centred on the sheet, with none between rows, which is how these sheets are cut.
export const LABEL_SIZES = [
  { value: "21", label: "21 to an A4 sheet (63.5 × 38.1 mm)", across: 3, down: 7, w: 63.5, h: 38.1, gap: 2.5 },
  { value: "14", label: "14 to an A4 sheet (99.1 × 38.1 mm)", across: 2, down: 7, w: 99.1, h: 38.1, gap: 2.5 },
  { value: "8", label: "8 to an A4 sheet (99.1 × 67.7 mm)", across: 2, down: 4, w: 99.1, h: 67.7, gap: 2.5 },
  { value: "one", label: "One to a page, for a label printer", one: true },
];
export const ONE = { w: 100, h: 50, least: 20, most: 300 }; // a label printer's roll, unless it's said
export const labelSize = (value) => LABEL_SIZES.find((s) => s.value === value) || LABEL_SIZES[0];

// The size as printed: a sheet's own, or what was said for a label printer's roll. null where that can't be used.
export function sizeFor(value, { w, h } = {}) {
  const size = labelSize(value);
  if (!size.one) return size;
  const ok = (n) => Number.isFinite(n) && n >= ONE.least && n <= ONE.most;
  return ok(w) && ok(h) ? { ...size, w, h, across: 1, down: 1, gap: 0 } : null;
}

// The labels as sheets, each a list of as many places as a sheet has: null for one left empty. `skip`: labels already
// used on the first sheet.
export function sheetsOf(labels, size, skip = 0) {
  const each = size.across * size.down;
  const gone = size.one ? 0 : Math.min(Math.max(0, Math.floor(skip) || 0), each - 1);
  const all = [...Array(gone).fill(null), ...labels];
  const sheets = [];
  for (let i = 0; i < all.length; i += each) sheets.push(all.slice(i, i + each));
  return sheets;
}

// How a label is laid out: the code's side (mm) and the name's size (mm), whatever the label's shape. A label as wide
// as it's tall, or narrower, has its words under the code.
export function labelLayout({ w, h }) {
  const pad = Math.min(3, w * 0.05, h * 0.08);
  const beside = w >= h * 1.3;
  const code = beside ? Math.min(h - 2 * pad, w * 0.55) : Math.min(w - 2 * pad, h * 0.66);
  const gap = pad / 3; // the code has a white margin of its own
  const room = beside ? w - code - 2 * pad - gap : w - 2 * pad;
  return { pad, gap, beside, code, name: Math.max(2.2, Math.min(5.5, room / 7, h / 9)) };
}

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

// "12 labels on 1 sheet."
export function printText(n, sheets, size) {
  if (!n) return "Tick what to print a label for.";
  return size.one ? `${plural(n, "label")}, one to a page.` : `${plural(n, "label")} on ${plural(sheets, "sheet")}.`;
}

// ---- what there is to label -------------------------------------------------------------------------

const byName = (a, b) => String(a.name || "").localeCompare(String(b.name || ""), "en", { numeric: true, sensitivity: "base" });

// One kind of the tree's rows, each under what it's in, with how deep it is.
function inOrder(rows, up) {
  const known = new Set(rows.map((r) => r.id));
  const kids = new Map();
  for (const r of rows) {
    const k = known.has(up(r)) ? up(r) : null;
    if (!kids.has(k)) kids.set(k, []);
    kids.get(k).push(r);
  }
  const out = [];
  const stack = [...(kids.get(null) || [])].sort(byName).reverse().map((r) => [r, 0]);
  while (stack.length) {
    const [r, depth] = stack.pop();
    out.push({ r, depth });
    for (const c of [...(kids.get(r.id) || [])].sort(byName).reverse()) stack.push([c, depth + 1]);
  }
  return out;
}

// What an asset tree read has to label, in the tree's order: [{id, name, code, depth, group}]. The places, then the
// assets and what's in them, then the items: a label on an item goes with it when it's moved, one on an asset stays.
export function treeLabels(tree) {
  const places = inOrder(tree?.locations || [], (r) => r.parent?.id || r.parent_id)
    .map(({ r, depth }) => ({ id: r.id, name: r.name, code: "", depth, group: "Places" }));
  const positions = inOrder(tree?.positions || [], (r) => r.parent_id);
  const assets = positions.map(({ r, depth }) => ({ id: r.id, name: r.name, code: r.tag && r.tag !== r.name ? r.tag : "", depth, group: "Assets" }));
  const items = new Map();
  for (const i of [...positions.map(({ r }) => r.item), ...(tree?.spares || []), ...(tree?.unhomed || [])]) if (i?.id) items.set(i.id, i);
  return [...places, ...assets, ...[...items.values()].sort(byName).map(itemLabel)];
}
export const itemLabel = (i) => ({ id: i.id, name: i.name, code: i.serial || "", depth: 0, group: "Items" });

// A store's shelves: each part it keeps, by shelf. "BRG-6205 · shelf A3".
export function shelfLabels(rows, storeId = ALL_STORES) {
  return rows.filter((r) => r.location && (storeId === ALL_STORES || r.location.id === storeId)).map((r) => ({
    id: shelfId(r.part.id, r.location.id), name: r.part.name || r.part.part_number, depth: 0, group: r.location.name, shelf: r.shelf || "",
    code: [r.part.part_number !== r.part.name && r.part.part_number, r.shelf && `shelf ${r.shelf}`].filter(Boolean).join(" · "),
  })).sort((a, b) => byName({ name: a.group }, { name: b.group }) || byName({ name: a.shelf }, { name: b.shelf }) || byName(a, b));
}

// Which are ticked when the page opens: the one asked for, or everything in a branch or a store except the items
// (their asset has a label already); nothing where it's the whole register.
export function tickedFirst(labels, { inside, only, item, store } = {}) {
  if (item) return new Set(labels.map((l) => l.id));
  if (inside && only) return new Set(labels.filter((l) => l.id === inside).map((l) => l.id));
  return new Set(inside || store ? labels.filter((l) => l.group !== "Items").slice(0, MAX_LABELS).map((l) => l.id) : []);
}

export function labelMatches(l, query) {
  const text = `${l.name} ${l.code} ${l.group}`.toLowerCase();
  return String(query || "").toLowerCase().split(/\s+/).filter(Boolean).every((w) => text.includes(w));
}
