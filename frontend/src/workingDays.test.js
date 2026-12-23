import test from "node:test";
import assert from "node:assert/strict";
import {
  WEEK, daysText, holidayProblem, newHoliday, takenText, workingDaysBody, workingDaysForm, workingDaysProblem, workingDaysText,
} from "./workingDays.js";

const VIEW = {
  location: null, days: WEEK.slice(0, 5), moves: "after", set: true, from: { kind: "workspace" }, places: [],
  holidays: [{ from: "2027-01-01", to: "2027-01-01", name: "New Year's Day" }, { from: "2027-12-24", to: "2027-12-31", name: "" }],
};

test("the days in words", () => {
  assert.equal(daysText(WEEK.slice(0, 5)), "Monday to Friday");
  assert.equal(daysText(WEEK), "Every day");
  assert.equal(daysText(["Friday", "Monday", "Wednesday"]), "Monday, Wednesday and Friday");
  assert.equal(daysText(["Saturday", "Sunday"]), "Saturday and Sunday");
  assert.equal(daysText(["Monday"]), "Monday");
});

test("what's in force, for the workspace and a place", () => {
  assert.equal(workingDaysText(VIEW), "Monday to Friday, 2 holidays. A visit on another day moves to the working day after.");
  assert.equal(workingDaysText({ ...VIEW, holidays: [], moves: "stay" }), "Monday to Friday. A visit on another day stays on its day.");
  assert.equal(workingDaysText({ ...VIEW, from: null }), "Every day is a working day, so no visit moves.");
  assert.match(takenText(VIEW), /^Uses the workspace's: Monday to Friday/);
  assert.match(takenText({ ...VIEW, from: { kind: "location", name: "Plant A" } }), /^Uses Plant A's: /);
  assert.match(takenText({ ...VIEW, from: null }), /^Every day/);
});

test("the form: back to what was set, its checks, and what's sent", () => {
  const f = workingDaysForm(VIEW);
  assert.deepEqual(f.holidays[0], { from: "2027-01-01", to: "", name: "New Year's Day" });
  assert.equal(workingDaysProblem(f), null);
  assert.equal(workingDaysProblem({ ...f, days: [] }), "Pick at least one working day.");
  assert.equal(workingDaysProblem({ ...f, holidays: [newHoliday()] }), "Check the holidays' dates.");
  assert.equal(holidayProblem({ from: "2027-01-02", to: "2027-01-01" }), "Its last day comes after its first.");
  assert.deepEqual(workingDaysBody({ ...f, days: ["Friday", "Monday"] }), {
    days: ["Monday", "Friday"], moves: "after", holidays: VIEW.holidays });
  assert.equal(workingDaysBody(f, "loc1").location_id, "loc1");
});
