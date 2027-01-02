import test, { mock } from "node:test";
import assert from "node:assert/strict";
import { saveBlob, saveUrl } from "./download.js";
import { downloadCsv } from "./csv.js";
import { saveBlob as sparesSaveBlob, saveText } from "./sparesPlan.js";

// A stand-in page: every step a save takes is written to `log`, in order.
function page(t) {
  const log = [];
  const before = { document: globalThis.document, create: URL.createObjectURL, revoke: URL.revokeObjectURL };
  let made = 0;
  globalThis.document = {
    createElement(tag) {
      log.push(`create ${tag}`);
      const a = {
        set href(v) { log.push(`href ${v}`); },
        set download(v) { log.push(`name ${v}`); },
        click: () => log.push("click"),
        remove: () => log.push("remove"),
      };
      return a;
    },
    body: { appendChild: () => log.push("append") },
  };
  URL.createObjectURL = () => { made += 1; log.push(`address blob:${made}`); return `blob:${made}`; };
  URL.revokeObjectURL = (url) => log.push(`revoke ${url}`);
  mock.timers.enable({ apis: ["setTimeout"] });
  t.after(() => {
    mock.timers.reset();
    if (before.document === undefined) delete globalThis.document; else globalThis.document = before.document;
    URL.createObjectURL = before.create;
    URL.revokeObjectURL = before.revoke;
  });
  return log;
}

const LINK = ["create a", "href blob:1", "name f.csv"];
const blob = () => new Blob(["x"]);

test("in the page, let go a second later (CSV, a file from the server, a script, the data model)", (t) => {
  const log = page(t);
  saveBlob(blob(), "f.csv", { append: true, revokeAfterMs: 1000 });
  assert.deepEqual(log, ["address blob:1", ...LINK, "append", "click", "remove"]);
  mock.timers.tick(999);
  assert.equal(log.length, 7);
  mock.timers.tick(1);
  assert.deepEqual(log.slice(7), ["revoke blob:1"]);
});

test("in the page, let go a minute later (a function's PDF)", (t) => {
  const log = page(t);
  saveBlob(blob(), "f.csv", { append: true, revokeAfterMs: 60_000 });
  mock.timers.tick(59_999);
  assert.deepEqual(log, ["address blob:1", ...LINK, "append", "click", "remove"]);
  mock.timers.tick(1);
  assert.equal(log.at(-1), "revoke blob:1");
});

test("in the page, let go at once (a prediction's lines)", (t) => {
  const log = page(t);
  saveBlob(blob(), "f.csv", { append: true, revokeAfterMs: null });
  assert.deepEqual(log, ["address blob:1", ...LINK, "append", "click", "remove", "revoke blob:1"]);
});

test("not in the page, let go at once (spares, a fleet forecast, an RCM study)", (t) => {
  const log = page(t);
  saveBlob(blob(), "f.csv", { append: false, revokeAfterMs: null });
  assert.deepEqual(log, ["address blob:1", ...LINK, "click", "revoke blob:1"]);
  mock.timers.tick(100_000);
  assert.equal(log.length, 6); // nothing later
});

test("a wait of 0 ms is still a wait: let go on a timer, not in the same step", (t) => {
  const log = page(t);
  saveBlob(blob(), "f.csv", { append: false, revokeAfterMs: 0 });
  assert.equal(log.at(-1), "click");
  mock.timers.tick(0);
  assert.equal(log.at(-1), "revoke blob:1");
});

test("an address the caller already has is only clicked: none made, none let go", (t) => {
  const log = page(t);
  saveUrl("data:image/png;base64,AA", "chart.png", { append: true });
  assert.deepEqual(log, ["create a", "href data:image/png;base64,AA", "name chart.png", "append", "click", "remove"]);
  log.length = 0;
  saveUrl("blob:mine", "doc.pdf");
  assert.deepEqual(log, ["create a", "href blob:mine", "name doc.pdf", "click"]);
  mock.timers.tick(100_000);
  assert.equal(log.length, 4);
});

test("downloadCsv saves in the page and lets go a second later; it answers the file name", (t) => {
  const log = page(t);
  assert.equal(downloadCsv([["a", "b"], [1, 2]], "table.csv"), "table.csv");
  assert.deepEqual(log, ["address blob:1", "create a", "href blob:1", "name table.csv", "append", "click", "remove"]);
  mock.timers.tick(1000);
  assert.equal(log.at(-1), "revoke blob:1");
});

test("the spares saves click the link where it is and let go at once", (t) => {
  const log = page(t);
  sparesSaveBlob(blob(), "f.csv");
  assert.deepEqual(log, ["address blob:1", ...LINK, "click", "revoke blob:1"]);
  log.length = 0;
  saveText("a,b\n", "t.csv");
  assert.deepEqual(log, ["address blob:2", "create a", "href blob:2", "name t.csv", "click", "revoke blob:2"]);
});
