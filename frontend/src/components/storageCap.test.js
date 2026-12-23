// ---- The Free plan's limits, where something new is saved -------------------------
// A save that's going to be refused is greyed with the reason, never offered and then
// refused, and a dialog that could only be refused shows the ways on instead of its form (CapDialog)
// (docs/design-system/components/ProPrompt.md). This names the forms that save
// something a plan counts, and what each reads to know there's no place left.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (p) => readFileSync(new URL(`../${p}`, import.meta.url), "utf8");

const SAVES = {
  "components/FitFlow.jsx": 'usePlaces("models")',
  "views/RecurrentNewPage.jsx": 'usePlaces("models")',
  "views/AltNewPage.jsx": 'usePlaces("models")',
  "views/JointNewPage.jsx": 'usePlaces("models")',
  "views/DegradationNewPage.jsx": 'usePlaces("degradation_models")',
  "views/MaintainabilityNewPage.jsx": 'usePlaces("maintainability_predictions"',
  "views/ReliabilityPredictionNew.jsx": 'usePlaces("reliability_predictions")',
  "views/FaultTreeEditor.jsx": 'usePlaces("fault_trees"',
  "views/FleetForecasts.jsx": 'usePlaces("fleets"',
  "views/RcmHome.jsx": 'usePlaces("rcm_studies"',
  "components/NewDatasetModal.jsx": 'usePlaces("datasets")',
  "components/RbdSaveModal.jsx": 'usePlaces("rbds")',
};
const TREE = ["views/MaintenanceHome.jsx", "views/MaintenanceLists.jsx", "views/MaintenanceItem.jsx", "views/MaintenancePosition.jsx"];

test("every form that saves something new knows when there's no place left, and says why its save is greyed", () => {
  for (const [file, hook] of Object.entries(SAVES)) {
    const src = read(file);
    assert.ok(src.includes(hook), `${file} doesn't read ${hook}`);
    assert.match(src, /capReason\(|<CapDialog /, `${file} doesn't say why`);
  }
});

test("the save that takes the last place says so with the one notice, never its own line", () => {
  for (const file of Object.keys(SAVES)) {
    const src = read(file);
    assert.doesNotMatch(src, /note=\{[^}]*\blast\}|<(p|span)[^>]*>\{(room\.)?last\}/, `${file}: use LastPlaceNote`);
  }
  for (const file of ["components/RbdSaveModal.jsx", "components/NewDatasetModal.jsx", "views/FaultTreeEditor.jsx", "views/FleetForecasts.jsx"]) {
    assert.match(read(file), /<LastPlaceNote last=/, file);
  }
});

test("a fit's pasted values and its file need a place for a dataset, which is asked before they're read", () => {
  const src = read("components/FitFlow.jsx");
  assert.ok(src.includes('usePlaces("datasets")'));
  assert.match(src, /disabled=\{!!dataFull \|\| loading/);
  assert.match(src, /source === "upload" && !dataFull/);
  assert.match(src, /source !== "saved" && dataFull\) && limitNote/, "one limit's note at a time");
});

test("a dialog that adds to the asset tree is greyed when the tree is full", () => {
  for (const file of TREE) {
    const src = read(file);
    // Every notice in a dialog comes with a greyed submit: the notice alone let the form be filled in and refused.
    const notices = src.match(/<TreeCapNotice hit=\{full\.hit\} \/>/g)?.length || 0;
    const greyed = src.match(/canSubmit=\{!full\.why && /g)?.length || 0;
    assert.ok(notices > 0 && notices === greyed, `${file}: ${notices} notices, ${greyed} greyed`);
    assert.doesNotMatch(src, /<TreeCapNotice \/>/, file);
  }
});
