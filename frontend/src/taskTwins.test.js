import { test } from "node:test";
import assert from "node:assert/strict";
import { twinApplyLabel, twinOfferText, twinWrites, twinsToOffer } from "./taskTwins.js";

const OUT = {
  twins: [
    { id: "t2", interval: 12000, unit: "hours", position: { name: "Pump B" } },
    { id: "t3", interval: 14800, unit: "hours", position: { name: "Pump C" } },
  ],
};

test("only twins at another interval are offered", () => {
  const offer = twinsToOffer(OUT, 14800, "hours");
  assert.deepEqual(offer.map((t) => t.id), ["t2"]);
  assert.equal(twinOfferText("Replace the seal", offer, 14800, "hours"),
    "Pump B has “Replace the seal” every 12,000 hours. Give it every 14,800 hours too?");
  assert.deepEqual(twinWrites(offer, 14800, "hours"), [{ id: "t2", body: { interval: 14800, unit: "hours" } }]);
});

test("a change of unit counts as different; none left means no offer", () => {
  assert.equal(twinsToOffer(OUT, 14800, "days").length, 2);
  assert.equal(twinOfferText("x", [], 1, "days"), "");
  assert.match(twinOfferText("Grease", twinsToOffer(OUT, 3, "months"), 3, "months"), /^2 identical positions have “Grease” at another interval \(Pump B: 12,000 hours; Pump C: 14,800 hours\)\. Give them every 3 months too\?$/);
});

test("a twin on a built item names the item, never just the position (PLN-HND-01)", () => {
  const twin = { id: "t9", interval: 6, unit: "months", position: { name: "Plate heat exchanger" },
    built: { id: "p1", name: "HX-20 heat-exchanger skid", serial: "HX-0451" } };
  assert.equal(twinOfferText("Clean the plates", [twin], 4, "months"),
    "Plate heat exchanger on HX-0451 has “Clean the plates” every 6 months. Give it every 4 months too?");
  assert.equal(twinApplyLabel([twin]), "Apply to Plate heat exchanger on HX-0451");
  assert.equal(twinApplyLabel([{ ...twin, built: { name: "Skid 1", serial: "" } }]), "Apply to Plate heat exchanger on Skid 1");
  assert.equal(twinApplyLabel([twin, { ...twin, id: "t10" }]), "Apply to all 2");
  assert.equal(twinApplyLabel([{ position: { name: "Pump B" } }]), "Apply to Pump B");
});
