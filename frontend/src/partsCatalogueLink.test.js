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
