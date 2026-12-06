import { test } from "node:test";
import assert from "node:assert/strict";
import { likeParts, likePartsText } from "./likeParts.js";

test("like parts inside: numbered names first, then a shared class (#1013)", () => {
  const motors = Array.from({ length: 8 }, (_, i) => ({ name: `Motor ${i + 1}` }));
  const legs = Array.from({ length: 4 }, (_, i) => ({ name: `Landing leg ${i + 1}` }));
  assert.deepEqual(likeParts([...legs, ...motors, { name: "Camera gimbal" }]), { label: "Motor", n: 8 });
  assert.deepEqual(likeParts([{ name: "Pump A", position_class: "Pump" }, { name: "Pump B", position_class: "Pump" }]), { label: "Pump", n: 2 });
  assert.equal(likeParts([{ name: "Motor 1" }, { name: "Frame" }]), null);
  assert.equal(likeParts([]), null);
  assert.equal(likePartsText({ label: "Motor", n: 8 }), "8 alike inside (Motor). If fewer than all can do the job, or some wait on standby, say so:");
});

test("a bare name and the same name numbered are alike (SYS-J02)", () => {
  assert.deepEqual(likeParts([{ name: "Controller" }, { name: "Controller 2" }, { name: "Frame" }]), { label: "Controller", n: 2 });
});
