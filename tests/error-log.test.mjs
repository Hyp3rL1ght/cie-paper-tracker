import test from "node:test";
import assert from "node:assert/strict";
import { compileErrorLog, filterErrorLog } from "../src/errorLogCore.ts";
import { errorType, errorTypeLabel } from "../src/errorTypes.ts";
import { errorLogMarkdown, prepareErrorLogReport } from "../src/errorLogReport.ts";

const topics = [
  { id: "second", name: "Acceleration" },
  { id: "first", name: "Units" },
  { id: "archived", name: "SI units" },
];
const view = (group, label, order, historicalLabel = label) => ({
  group, label, order, historicalLabel, years: [2028],
});
const row = (note, topic, earned = 2) => ({ label: "2(a)(i)", note, topic, earned, maximum: 2 });
const attempt = (id, rows, paper = "physics", status = "Completed") => ({ id, paper, rows, status, day: "2028-06-01" });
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

test("the error filter preserves standard, legacy and unclassified values", () => {
  const legacy = "Careless error";
  assert.equal(errorType(legacy), "Other");
  assert.equal(errorTypeLabel(legacy), "Other (Careless error)");
  assert.equal(errorTypeLabel(null), null);
  const attempts = [attempt("original", [
    { ...row("", null, 0), category: "Conceptual error" },
    { ...row("Recheck", null), category: legacy },
    row("", null, 1),
  ])];
  const groups = compileErrorLog({ ...d, attempts }, "");
  for (const [filter, index] of [["Conceptual error", 0], ["Other", 1], ["Unclassified", 2]]) {
    const [entry] = filterErrorLog(groups, "", "", "", "all", filter)[0].entries;
    assert.equal(entry.index, index);
  }
  assert.equal(attempts[0].rows[1].category, legacy);
});

test("export scopes, notes-only option, ordering and summary share one prepared report", () => {
  const fullNote = "Check α and café\n~~ Markdown * and <tags>\n~~~\nLast line";
  const workspace = {
    ...d,
    attempts: [
      ...d.attempts,
      { ...attempt("more", [row("", "first", 0), row(fullNote, null)]), day: "2028-06-05" },
    ],
  };
  const visible = filterErrorLog(compileErrorLog(workspace, "phy"), "first-group", "12", "conversion");
  const prepare = (scope, summary = true, notesOnly = false, selected = "phy") => prepareErrorLogReport(
    workspace, visible, selected, ["Search notes: conversion"], { scope, summary, notesOnly }, undefined, "2028-12-28",
  );
  const filtered = prepare("filtered");
  assert.equal(filtered.count, 2);
  assert.deepEqual(filtered.summary, ["Unique question entries: 2", "Total marks lost: 0", "Represented topics: 1"]);
  assert.equal(filtered.subjects[0].topics[0].entries[1].details[0], "Attempt 2 · 2028-06-01 · Completed");
  const subject = prepare("subject");
  assert.deepEqual(subject.subjects[0].topics.map(topic => topic.label), ["Units", "Acceleration", "Untagged"]);
  assert.equal(subject.count, 7);
  assert.ok(subject.metadata.includes("Page filters: Not applied"));
  assert.equal(prepare("subject", true, false, "").count, 0);
  const all = prepare("all", false, true);
  assert.equal(all.count, 7);
  assert.deepEqual(all.summary, []);
  assert.deepEqual(all.subjects.map(section => section.label), ["Mathematics (9709)", "Physics (9702)"]);
  assert.equal(all.filename, "cie-error-log-all-subjects-2028-12-28");
  assert.ok(errorLogMarkdown(all).includes(`~~~~text\n${fullNote}\n~~~~`));
  assert.match(errorLogMarkdown(subject), /_No notes added_/);
  assert.match(errorLogMarkdown(subject), /## Summary/);
  assert.doesNotMatch(errorLogMarkdown(all), /## Summary/);
  assert.match(errorLogMarkdown(prepare("all")), /Marks lost: Unavailable/);
});
