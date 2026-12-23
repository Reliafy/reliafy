import { test } from "node:test";
import assert from "node:assert/strict";
import { blankTrials, readTrialsTable, seenReliability, trialsBlocks, trialsCsv, trialsProblem } from "./trialsTable.js";

const row = (name, trials, count) => ({ name, trials: String(trials), count: String(count) });

test("rows copied from a spreadsheet are read with or without their headings", () => {
  const withHead = readTrialsTable("Configuration\tTrials\tSuccesses\n1\t20\t12\n2\t20\t15\n");
  assert.equal(withHead.counted, "successes");
  assert.deepEqual(withHead.rows, [row("1", 20, 12), row("2", 20, 15)]);
  assert.deepEqual(readTrialsTable("Mk 1\t20\t8\nMk 2\t20\t5"), { rows: [row("Mk 1", 20, 8), row("Mk 2", 20, 5)], counted: null });
  assert.deepEqual(readTrialsTable("20,8\n20,5").rows, [row("", 20, 8), row("", 20, 5)]);
  // Columns in another order, found by their headings.
  assert.deepEqual(readTrialsTable("failed,version,launches\n3,A,10\n1,B,12"),
    { rows: [row("A", 10, 3), row("B", 12, 1)], counted: "failures" });
  assert.deepEqual(readTrialsTable("Lot\tUnits tested\tFailures\nL1\t1,200\t8").rows, [row("L1", 1200, 8)]);
});

test("trials counted up so far become each block's own", () => {
  assert.deepEqual(readTrialsTable("Block,Cumulative trials,Failures\nA,20,8\nB,40,5\nC,70,4").rows,
    [row("A", 20, 8), row("B", 20, 5), row("C", 30, 4)]);
});

test("one value, or words, is not a table", () => {
  assert.equal(readTrialsTable("20"), null);
  assert.equal(readTrialsTable("Configuration 1"), null);
  assert.equal(readTrialsTable("a\tb\nc\td"), null);
  assert.equal(readTrialsTable(""), null);
});

test("successes become failures, and a block with no name is numbered", () => {
  assert.deepEqual(trialsBlocks([row("", 20, 12), blankTrials(), row("Mk 2", 20, 15)], "successes"),
    [{ name: "Block 1", trials: 20, failures: 8 }, { name: "Mk 2", trials: 20, failures: 5 }]);
  assert.equal(seenReliability(row("", 20, 12), "successes"), 0.6);
  assert.equal(seenReliability(row("", 20, 5)), 0.75);
  assert.equal(seenReliability(row("", 20, "")), null);
});

test("what stops a fit is said by its block", () => {
  assert.equal(trialsProblem([row("A", 20, 8)]), "Give at least two blocks of trials.");
  assert.match(trialsProblem([row("A", 20, 8), row("B", "", 2)]), /^B: give its trials/);
  assert.match(trialsProblem([row("A", 20, 21), row("B", 20, 2)]), /can't be more than its 20 trials/);
  assert.match(trialsProblem([row("A", 20, "")]), /give its failures/);
  assert.match(trialsProblem([row("A", 20, 20), row("B", 20, 20)], "successes"), /No block has a failure/);
  assert.equal(trialsProblem([row("A", 20, 8), row("B", 20, 2), blankTrials()]), null);
});

test("the file the fit is sent counts the trials up", () => {
  assert.equal(trialsCsv(trialsBlocks([row("A", 20, 8), row("B, late", 30, 5)])).trim().replace(/\r/g, ""),
    'Block,Cumulative trials,Failures\nA,20,8\n"B, late",50,5');
});
