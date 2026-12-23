import assert from "node:assert/strict";
import { test } from "node:test";

import { appRoutes, hasParam } from "../smoke/routes.js";
import { nameEnds, placeAfterSwitch } from "./workspaceSwitch.js";

test("an item's page gives way to its list; a list stays", () => {
  assert.equal(placeAfterSwitch("/systems/b/65f1", "team1"), "/systems/rbds");
  assert.equal(placeAfterSwitch("/models/m/65f1", "team1"), "/models");
  assert.equal(placeAfterSwitch("/models/recurrent/65f1", "personal"), "/models/recurrent");
  assert.equal(placeAfterSwitch("/asset-register/items/i1", "team1"), "/asset-register");
  assert.equal(placeAfterSwitch("/maintenance/work-orders/w1", "team1"), "/maintenance/work-orders");
  for (const page of ["/home", "/models", "/data", "/reports", "/settings", "/changes", "/strategy/replacement", "/team",
    "/systems/b", "/models/new", "/models/recurrent/new"]) {
    assert.equal(placeAfterSwitch(page, "team1"), page);
  }
  assert.equal(placeAfterSwitch("/team", "personal"), "/home");
});

test("no page about one item is left open, wherever it is", () => {
  const routes = appRoutes().filter((r) => !r.redirect).map((r) => r.path);
  const plain = new Set(routes.filter((r) => !hasParam(r)));
  for (const route of routes.filter(hasParam)) {
    const at = placeAfterSwitch(route.replace(/:\w+/g, "x1"), "team1");
    assert.ok(plain.has(at), `${route} goes to ${at}, which isn't a page`);
  }
});

test("a long workspace name keeps its last words when the bar has no room for it", () => {
  assert.deepEqual(nameEnds("Reliability work, Client A"), { start: "Reliability work, ", end: "Client A" });
  assert.deepEqual(nameEnds("Northern Water, pumping stations"), { start: "Northern Water, pumping ", end: "stations" });
  assert.deepEqual(nameEnds("Reliability_programme_2027_north"), { start: "Reliability_programme_20", end: "27_north" });
  assert.deepEqual(nameEnds("Acme Pumps"), { start: "Acme Pumps", end: "" });
  assert.deepEqual(nameEnds(null), { start: "", end: "" });
});
