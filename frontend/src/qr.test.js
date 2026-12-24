import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { qrPath, qrSquares } from "./qr.js";

// The most bytes each size of code holds, from the standard's table (versions 1 to 40, level M), and a digest of
// the code drawn for that many. Every one of these codes, and the ones in "an address", was read back to its text
// by a separate decoder (jsQR 1.4.0) when it was written down. A change here means reading them again.
const MOST = [14, 26, 42, 62, 84, 106, 122, 152, 180, 213, 251, 287, 331, 362, 412, 450, 504, 560, 624, 666, 711, 779, 857, 911, 997,
  1059, 1125, 1190, 1264, 1370, 1452, 1538, 1628, 1722, 1809, 1911, 1989, 2099, 2213, 2331];
const READ = ["513f98ce", "6ebbec0d", "0576e557", "94700e8e", "a2c83af1", "e88d99fd", "39187b44", "4f572d33", "67b603bf", "97f86fa2",
  "5680c4da", "af35bb4a", "25d359e4", "85f416a9", "a1ad9e76", "e4ff7dbc", "3b01ed4e", "bef0dbcd", "e0055a4a", "a9f78f1c",
  "39db45ea", "a7ac40d3", "2361d3d0", "5c561bc3", "0e10de9d", "87dd920c", "97dc3d6f", "3ef8a177", "3c968d06", "ecc40131",
  "a1c40c30", "2d79f488", "d2768b8c", "ab67da23", "381d7c78", "b9f65959", "407de4bf", "428bbab8", "b66bbdd4", "79905b2e"];

const text = (n) => Array.from({ length: n }, (_, i) => String.fromCharCode(33 + ((i * 31 + n) % 94))).join("");
const digest = (rows) => createHash("sha256").update(rows.map((r) => r.map(Number).join("")).join("\n")).digest("hex").slice(0, 8);
const versionOf = (rows) => (rows.length - 17) / 4;

test("every size of code, full, is the one a decoder read", () => {
  assert.deepEqual(MOST.map((n) => versionOf(qrSquares(text(n)))), MOST.map((_, i) => i + 1));
  assert.deepEqual(MOST.map((n) => digest(qrSquares(text(n)))), READ);
});

test("one byte more takes the next size, and too much is refused", () => {
  for (const [i, n] of MOST.slice(0, 12).entries()) assert.equal(versionOf(qrSquares(text(n + 1))), i + 2);
  assert.throws(() => qrPath(text(2332)), /too long for a QR code/);
});

test("an address, and text that isn't plain letters", () => {
  const address = "https://reliafy.com/a/8f14e45fceea167a5a36dedd4bea2543";
  assert.equal(digest(qrSquares(address)), "9a8c3b67");
  assert.equal(digest(qrSquares("é北京 pump №7")), "16d90ed5");
  assert.equal(digest(qrSquares("")), "a3177e31");
});

test("the path draws exactly the dark squares, with four of white around them", () => {
  for (const n of [1, 60, 200]) {
    const rows = qrSquares(text(n));
    const { size, d } = qrPath(text(n));
    assert.equal(size, rows.length + 8);
    const drawn = Array.from({ length: size }, () => Array(size).fill(false));
    assert.equal(d.replace(/M\d+ \d+h\d+v1h-\d+z/g, ""), "");
    for (const [, x, y, w, back] of d.matchAll(/M(\d+) (\d+)h(\d+)v1h-(\d+)z/g)) {
      assert.equal(w, back);
      for (let i = 0; i < Number(w); i += 1) drawn[Number(y)][Number(x) + i] = true;
    }
    const wanted = drawn.map((row, y) => row.map((_, x) => !!rows[y - 4]?.[x - 4]));
    assert.deepEqual(drawn, wanted);
  }
});
