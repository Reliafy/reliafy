// SPC-J03: a position's empty Parts list linked "parts catalogue" to partsPath() with Parts and stock
// switched off, so it landed on the Assets list. The link shows only where Parts and stock is on.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { EXPLORER_PARTS_CLASSES_TABS } from "./explorerTabs.js";
import { NO_PARTS_TEXT, partsCatalogueLinked, partsShown } from "./redirects.js";

test("the parts catalogue is linked only where Parts and stock is shown", () => {
  assert.equal(partsCatalogueLinked(), !!partsShown());
  assert.equal(partsCatalogueLinked(), EXPLORER_PARTS_CLASSES_TABS);
  assert.doesNotMatch(NO_PARTS_TEXT, /catalogue/);
  const src = readFileSync(new URL("./views/MaintenancePosition.jsx", import.meta.url), "utf8");
  assert.match(src, /partsCatalogueLinked\(\)\s*\? <>, from the <Link to=\{partsPath\(\)\}>parts catalogue<\/Link>/);
});

// SPC-J07: the part page's "Parts and stock" breadcrumb and Home's "critical spares short" figure led to
// the Assets list with Parts and stock off. Both show only where it's on.
test("the part page's breadcrumb and Home's spares figure link Parts and stock only where it's shown", () => {
  const part = readFileSync(new URL("./views/MaintenancePart.jsx", import.meta.url), "utf8");
  assert.match(part, /partsShown\(\) && \{ label: "Parts and stock", to: partsPath\(\) \}/);
  const home = readFileSync(new URL("./views/HomePage.jsx", import.meta.url), "utf8");
  assert.match(home, /sparesFigure\(maintenance, partsShown\(\) \? partsPath\(\) : null\)/);
});

// An empty catalogue sent people to Parts and stock, which lands on the Assets list while it's hidden: the
// part is made in place, and a part's number opens its own page (stock, lead time).
test("the parts forms make a part in place, and an item's part opens the part", () => {
  const read = (f) => readFileSync(new URL(f, import.meta.url), "utf8");
  assert.doesNotMatch(read("./components/PartForms.jsx"), /partsPath/);
  assert.doesNotMatch(read("./components/MaintenanceItemClasses.jsx"), /partsPath/);
  assert.match(read("./components/MaintenanceItemClasses.jsx"), /\/asset-register\/parts\/\$\{item\.part\.id\}/);
});
