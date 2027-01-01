import assert from "node:assert/strict";
import { test } from "node:test";
import { eligibleYears, setupSelection } from "../src/onboardingChoices.ts";

const exam = sourceYears => ({
  sourceYears, revision: 2,
  routes: { AS: [[1, 2, 3]], A: [[1, 2, 3, 4, 5]], A2: [[4, 5]] },
});
const science = {
  years: {
    2026: exam([2025, 2026, 2027]),
    2027: exam([2025, 2026, 2027]),
    2028: exam([2028, 2029, 2030]),
    2029: exam([2028, 2029, 2030]),
    2030: exam([2028, 2029, 2030]),
  },
  series: ["May/Jun"],
  optionalPractical: true,
};
const draft = { stage: "AS", year: 2027, papers: {} };

test("available years follow the local calendar year and the actual bundled years", () => {
  const endOf2027 = new Date(2027, 11, 31, 23, 59);
  const startOf2028 = new Date(2028, 0, 1);
  assert.deepEqual(eligibleYears(science, endOf2027.getFullYear()), [2027, 2028, 2029, 2030]);
  assert.deepEqual(eligibleYears(science, startOf2028.getFullYear()), [2028, 2029, 2030]);
  assert.deepEqual(eligibleYears({ ...science, years: { 2027: science.years[2027] } }, 2028), []);
  assert.deepEqual(eligibleYears(science, 2031), []);
  assert.equal(setupSelection("9701", science, 2028, draft), undefined);
  assert.equal(setupSelection("9701", science, 2028, { ...draft, year: 2031 }), undefined);
});

test("science choices omit only Paper 3, and only when it is unchecked", () => {
  for (const code of ["9700", "9701", "9702"]) {
    assert.deepEqual(setupSelection(code, science, 2027, draft).papers, [1, 2]);
    assert.deepEqual(setupSelection(code, science, 2027, { ...draft, stage: "A" }).papers, [1, 2, 4, 5]);
    assert.deepEqual(setupSelection(code, science, 2027, { ...draft, stage: "A", includePractical: true }).papers, [1, 2, 3, 4, 5]);
    assert.deepEqual(setupSelection(code, science, 2027, { ...draft, stage: "A2", includePractical: true }).papers, [4, 5]);
  }
  assert.deepEqual(setupSelection("9231", { ...science, optionalPractical: false }, 2027, draft).papers, [1, 2, 3]);
});
