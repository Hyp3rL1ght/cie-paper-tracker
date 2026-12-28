import test from "node:test";
import assert from "node:assert/strict";
import { compileErrorLog, filterErrorLog } from "../src/errorLog.ts";

const topics = [
  { id: "second", name: "Acceleration" },
  { id: "first", name: "Units" },
  { id: "archived", name: "SI units" },
];
const view = (group, label, order, historicalLabel = label) => ({
  group, label, order, historicalLabel, years: [2028],
});
const row = (note, topic, earned = 2) => ({ label: "2(a)(i)", note, topic, earned, maximum: 2 });
const attempt = (id, rows, paper = "physics", status = "Completed") => ({ id, paper, rows, status });
const d = {
  subjects: [{ id: "phy", name: "Physics", code: "9702" }, { id: "math", name: "Mathematics", code: "9709" }],
  components: [
    { id: "12", subject: "phy", name: "1", variant: "2" },
    { id: "22", subject: "phy", name: "2", variant: "2" },
    { id: "math12", subject: "math", name: "1", variant: "2" },
  ],
  papers: [
    { id: "physics", component: "12", year: 2028, session: "May/Jun" },
    { id: "second-paper", component: "22", year: 2028, session: "Oct/Nov" },
    { id: "maths", component: "math12", year: 2028, session: "May/Jun" },
  ],
  topics,
  _syllabusTopicViews: {
    first: [view("first-group", "Units", 1)],
    archived: [view("first-group", "Units", 1, "SI units")],
    second: [view("second-group", "Acceleration", 2)],
  },
  attempts: [
    attempt("original", [row("Check signs", "second", 1), row("Use SI units\nShow conversion", "archived")]),
    attempt("retake", [row("Use SI units\nShow conversion", "first"), row("Check formula", null, 0)]),
    attempt("draft", [row("Check units", "first", null), row(undefined, "first"), row("  \n", null)], "second-paper", "Draft"),
    attempt("other-subject", [row("Check units", null)], "maths"),
  ],
};

test("syllabus order, archived aliases and untagged notes keep each question exactly once", () => {
  const groups = compileErrorLog(d, "phy");
  assert.deepEqual(groups.map(group => group.label), ["Units", "Acceleration", "Untagged"]);
  assert.deepEqual(groups[0].entries.map(entry => entry.attempt.id), ["original", "retake", "draft"]);
  assert.equal(groups[0].entries[0].topic, "SI units");
  assert.equal(groups[0].entries[0].note, "Use SI units\nShow conversion");
  assert.equal(groups[0].entries[0].row.earned, 2);
  assert.equal(groups[1].entries[0].row.earned, 1);
  assert.equal(groups[2].entries.length, 1);
});

test("subject, topic, component, and note text filters compose", () => {
  const all = compileErrorLog(d, "");
  assert.equal(filterErrorLog(all, "", "", "Check units").flatMap(group => group.entries).length, 2);
  const filtered = filterErrorLog(all, "first-group", "22", "  CHECK UNITS ").flatMap(group => group.entries);
  assert.equal(filtered.length, 1);
  assert.equal(filtered[0].attempt.id, "draft");
  assert.equal(filtered[0].paperCode, "9702/22");
  assert.equal(filtered[0].session, "Oct/Nov 2028");
  assert.deepEqual(filterErrorLog(all, "untagged", "12", "9702"), []);
  assert.equal(compileErrorLog(d, "math").flatMap(group => group.entries).length, 1);
});

test("mark and note edits recalculate inclusion from the source rows", () => {
  const entries = attempts => compileErrorLog({ ...d, attempts }, "").flatMap(group => group.entries);
  assert.equal(entries([attempt("original", [row("Review this", "first", 1)])]).length, 1);
  const [cleared] = entries([attempt("original", [row("", "first", 1)])]);
  assert.equal(cleared.marksLost, 1);
  assert.equal(cleared.note, "");
  const [fullMarks] = entries([attempt("original", [row("Review this", "first")])]);
  assert.equal(fullMarks.marksLost, 0);
  assert.deepEqual(entries([attempt("original", [row("", "first")])]), []);
  assert.deepEqual(entries([]), []);
});

test("only valid recorded marks generate a lost-marks entry", () => {
  const rows = [
    { earned: 0, maximum: 2 },
    { earned: 0.5, maximum: 2 },
    { earned: 2, maximum: 2 },
    { earned: null, maximum: 2 },
    { maximum: 2 },
    { earned: 1, maximum: null },
    { earned: 1 },
    { earned: -1, maximum: 2 },
    { earned: 1, maximum: -2 },
    { earned: 3, maximum: 2 },
    { earned: "0", maximum: 2 },
    { earned: NaN, maximum: 2 },
    { earned: 0, maximum: Infinity },
    { earned: 0, maximum: 100001 },
    { earned: null, maximum: 2, note: "Wait for mark scheme" },
  ];
  const entries = compileErrorLog({
    ...d,
    attempts: [attempt("draft", rows, "physics", "Draft")],
  }, "").flatMap(group => group.entries);
  assert.deepEqual(entries.map(entry => [entry.index, entry.marksLost]), [[0, 2], [1, 1.5], [14, null]]);
});

test("note filters compose with topic, component and text search", () => {
  const workspace = {
    ...d,
    attempts: [...d.attempts,
      attempt("without", [row(undefined, "first", 0), row(" \n ", null, 1)]),
    ],
  };
  const groups = compileErrorLog(workspace, "phy");
  const matches = (topic, component, search, notes) =>
    filterErrorLog(groups, topic, component, search, notes).flatMap(group => group.entries);
  assert.equal(matches("first-group", "12", "", "all").length, 3);
  assert.equal(matches("first-group", "12", "SI units", "with").length, 2);
  assert.deepEqual(matches("", "12", "", "without").map(entry => entry.marksLost), [2, 1]);
  assert.deepEqual(matches("", "12", "No notes added", "without"), []);
  assert.deepEqual(matches("", "22", "", "without"), []);
});

test("same-titled syllabus topics remain distinguishable and filter separately", () => {
  const workspace = {
    ...d,
    _syllabusTopicViews: {
      first: [{ ...view("paper-one", "Differentiation", 1), context: "Pure Mathematics 1" }],
      second: [{ ...view("paper-three", "Differentiation", 2), context: "Pure Mathematics 3" }],
    },
    attempts: [attempt("original", [row("First method", "first"), row("Another method", "second")])],
  };
  const groups = compileErrorLog(workspace, "");
  assert.deepEqual(groups.map(group => group.label), [
    "Differentiation · Pure Mathematics 1", "Differentiation · Pure Mathematics 3",
  ]);
  assert.deepEqual(filterErrorLog(groups, "paper-three", "", "").map(group => group.entries[0].note), ["Another method"]);
});
