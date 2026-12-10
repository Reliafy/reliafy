// The design-side editors on the shared Panel (panel.md): the fault tree's node panel, the RCM
// study's details and the data model's details are Panels; the RBD block dialogs stay dialogs (Modal or FormModal) but
// group their inside with Panel.Section; and no native <details> fold is left in these files.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (rel) => readFileSync(new URL(rel, import.meta.url), "utf8");

test("the editors' detail panels use Panel", () => {
  for (const f of ["../views/FaultTreeEditor.jsx", "RcmStudyWorksheet.jsx", "../views/DataModelPage.jsx"]) {
    const src = read(f);
    assert.match(src, /from "(\.\.\/components|\.)\/Panel\.jsx"/, f);
    assert.match(src, /<Panel mode=/, f);
  }
  assert.doesNotMatch(read("RcmStudyWorksheet.jsx"), /rsw-panel-(head|kind|title|acts)|rsw-scrim/);
  assert.doesNotMatch(read("../views/FaultTreeEditor.jsx"), /className="card ft-panel"/);
  assert.doesNotMatch(read("../views/DataModelPage.jsx"), /className="card dm-details"/);
});

test("the RBD block dialogs stay modals, their groups Panel sections", () => {
  for (const f of ["LifeModelModal.jsx", "StandbyModal.jsx", "KNodeModal.jsx", "CountModal.jsx"]) {
    const src = read(f);
    assert.match(src, /<(?:Form)?Modal /, f); // a dialog: FormModal for a form (FormModal.md)
    assert.match(src, /Panel\.Section/, f);
    assert.doesNotMatch(src, /rbd-dlg-(sec|fold)/, f);
  }
});

test("the phased mission editor is a pane beside the canvas, not a dialog", () => {
  const src = read("RbdPhasesPane.jsx");
  assert.match(src, /<Panel mode=\{phone \? "sheet" : "side"\}/);
  assert.doesNotMatch(src, /FormModal|<Modal /);
  for (const words of ["Save phases", "Cancel", "Remove the phases", "Add phase", "In this phase"]) assert.ok(src.includes(words), words);
  const editor = read("../features/rbd/editor/RbdEditor.jsx");
  assert.match(editor, /<RbdPhasesPane/);
  assert.match(editor, /className=\{"rbd-stage"/);
  assert.doesNotMatch(editor, /RbdPhasesModal|modal === "phases"|setModal\("phases"\)/);
});

test("no native <details> fold left in these files", () => {
  const files = ["LifeModelModal.jsx", "RbdCapacityFields.jsx", "RbdBlockCosts.jsx", "RbdRepairQuality.jsx",
    "RbdRepairsReplacement.jsx", "RbdMeasures.jsx", "RbdTargets.jsx", "RbdValidation.jsx", "RbdPhasesPane.jsx",
    "RbdMaintenancePlan.jsx", "StandbySettings.jsx", "MissionSetup.jsx", "MissionAnswers.jsx",
    // The RBD calculator (features/rbd/calculator/).
    ...["RbdCalculator.jsx", "Inputs.jsx", "Results.jsx", "AvailabilityView.jsx", "AvailabilityAnswers.jsx",
      "AvailabilityCharts.jsx", "SimulationActions.jsx"].map((f) => `../features/rbd/calculator/${f}`)];
  for (const f of files) assert.doesNotMatch(read(f), /<details|<summary/, f);
});
