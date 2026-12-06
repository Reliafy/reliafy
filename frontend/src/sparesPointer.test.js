// SPC-J05: the fleet spares card pointed at "the Calculator's stock to hold on a
// repairable model", which no screen called that. It now names the panel that
// gives it: a repairable model's Calculator, Over a window, once a start is entered.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");

test("the spares card's pointer names a panel the repairable Calculator has", () => {
  const card = read("./components/FleetSparesCard.jsx");
  assert.doesNotMatch(card, /Calculator's\s+stock to hold/);
  assert.match(card, /Calculator and enter a start under\s+Over a window/);
  const calc = read("./components/RecurrentCalculator.jsx");
  assert.match(calc, /title="Over a window"/);
  // The window's rows (CountRows) carry the stock to hold.
  assert.match(calc, /sWin && <CountRows res=\{sWin\}/);
  assert.match(calc, /<dt>Stock to hold<\/dt>/);
});
