import test from "node:test";
import assert from "node:assert/strict";
import { result, summary, questions, priorities, blank, markingTopicOptions, topicLabel } from "../src/data.ts";

const d = {
  thresholds: [
    { paper: "variant-12", verified: true, bounds: { A: 8, C: 6, E: 4 } },
  ],
  topics: [{ id: "t" }],
  papers: [],
};
const a = {
  ...blank("variant-12"),
  earned: 8,
  maximum: 10,
  status: "Completed",
};
test("exact inclusive boundaries, unavailable grades, absent and unverified variants", () => {
  for (const [earned, grade] of [
    [10, "A"],
    [8, "A"],
    [7, "C"],
    [6, "C"],
    [4, "E"],
    [3, "U"],
    [0, "U"],
  ])
    assert.equal(result({ ...a, earned }, d).grade, grade);
  for (const other of [
    { paper: "variant-13" },
    { kind: "Topical practice" },
    { earned: null },
  ])
    assert.equal(result({ ...a, ...other }, d).grade, null);
  assert.equal(
    result(a, { thresholds: [{ ...d.thresholds[0], verified: false }] }).grade,
    null,
  );
});
test("new subjects grade detailed attempts against official raw boundaries", () => {
  // Cambridge June 2025 Component 12 rows. Each is a different subject paper.
  for (const [paper, maximum, high, next] of [
    ["9700", 40, 32, 27],
    ["9708", 30, 23, 20],
    ["9609", 40, 35, 33],
    ["9990", 60, 45, 40],
  ]) {
    const thresholds = [{ paper, maximum, verified: true, bounds: { A: high, B: next } }];
    const attempt = { ...blank(paper), mode: "Detailed", rows: [{ earned: high, maximum }] };
    assert.equal(result(attempt, { thresholds }).grade, "A");
    assert.equal(result({ ...attempt, rows: [{ earned: high - 1, maximum }] }, { thresholds }).grade, "B");
    assert.equal(result({ ...attempt, rows: [{ earned: high, maximum: maximum + 1 }] }, { thresholds }).grade, null);
    assert.equal(result({ ...attempt, paper: paper + "/13" }, { thresholds }).grade, null);
  }
});
test("retakes count individually, raw percentages and ordinal half-up mean exclude drafts and practice", () => {
  const items = [
    a,
    { ...a, earned: 4 },
    { ...a, status: "Draft" },
    { ...a, kind: "Topical practice" },
    { ...a, paper: "variant-11", maximum: 11 },
  ];
  const x = summary(items, d);
  assert.equal(x.count, 3);
  assert.equal(x.grade, "C");
  assert.equal(x.known, 2);
  assert.ok(Math.abs(x.pct - (80 + 40 + 800 / 11) / 3) < 1e-10);
  assert.equal(summary([a, { ...a, earned: 0 }], d).grade, "C");
  assert.equal(summary([], d).grade, "N/A");
});
test("detailed and partial topic weighting, coverage and ignored inactive rows", () => {
  const r = { label: "1", earned: 1, maximum: 2, topic: "t" };
  const detailed = {
    ...a,
    mode: "Detailed",
    rows: [r, { ...r, earned: 3, maximum: 5, topic: null }],
  };
  const partial = {
    ...a,
    mode: "Partial",
    rows: [{ ...r, earned: 3, maximum: 8 }],
  };
  const other = [
    { ...detailed, status: "Draft" },
    { ...detailed, mode: "Quick" },
  ];
  assert.equal(result(detailed, d).maximum, 7);
  assert.equal(result(detailed, d).earned, 4);
  assert.equal(result(partial, d).maximum, 10);
  assert.equal(questions([detailed, partial, ...other]).length, 3);
  const [x] = priorities([detailed, partial, ...other], d);
  assert.equal(x.lost, 6);
  assert.equal(x.accuracy, 40);
  assert.equal(x.max, 10);
  assert.equal(x.count, 2);
});

test("blank detailed marks stay unknown until scored", () => {
  const rows = [{ label: "1", earned: null, maximum: 5 }];
  assert.equal(
    result({ ...a, status: "Draft", mode: "Detailed", rows }, d).pct,
    null,
  );
});

test("saved official thresholds recalculate existing attempts and require the official raw maximum", () => {
  const withoutThresholds = { ...d, thresholds: [] };
  assert.equal(summary([a], withoutThresholds).grade, "N/A");
  const withThresholds = {
    ...d,
    thresholds: [{ ...d.thresholds[0], maximum: 10 }],
  };
  assert.equal(summary([a], withThresholds).grade, "A");
  assert.equal(result({ ...a, maximum: 11 }, withThresholds).grade, null);
  assert.equal(summary([], withThresholds).count, 0);
});

test("historical subtopic marks roll up to the main heading and the saved tag stays selectable", () => {
  const subject = { id: "physics", code: "9702" };
  const main = { id: "main", name: "1 Physical quantities and units", subject: subject.id, version: "9702-2028-2030" };
  const legacy = { id: "legacy", name: "1.2 SI units", subject: subject.id, version: main.version };
  const custom = { id: "custom", name: "Experimental review", subject: subject.id, version: "School notes" };
  const view = { group: "physics/9702-2028-2030/1", label: "Physical quantities and units", years: [2028], order: 0 };
  const workspace = {
    ...d,
    subjects: [subject],
    topics: [main, legacy, custom],
    papers: [{ id: a.paper, year: 2028 }],
    _syllabusTopicViews: {
      main: [{ ...view, historicalLabel: view.label, legacy: false }],
      legacy: [{ ...view, historicalLabel: "1.2 SI units", legacy: true }],
    },
  };
  const rows = [
    { label: "1", topic: legacy.id, earned: 2, maximum: 4 },
    { label: "2", topic: main.id, earned: 1, maximum: 2 },
    { label: "3", topic: custom.id, earned: 1, maximum: 1 },
  ];
  const result = priorities([{ ...a, mode: "Detailed", rows }], workspace);
  assert.equal(result.length, 2);
  const [group] = result;
  assert.deepEqual([group.label, group.count, group.max, group.lost, group.accuracy], [view.label, 2, 6, 3, 50]);
  assert.deepEqual(rows.map(row => row.topic), ["legacy", "main", "custom"]);
  assert.equal(topicLabel(workspace, legacy, true, 2028), view.label + " · 9702");
  const eligibility = { managed: ["main", "legacy"], eligible: [{ id: "main", label: view.label }] };
  assert.deepEqual(markingTopicOptions(workspace, workspace.topics, eligibility, null).flatMap(group => group.items), [
    ["main", view.label], ["custom", custom.name],
  ]);
  assert.deepEqual(markingTopicOptions(workspace, workspace.topics, eligibility, "legacy").flatMap(group => group.items), [
    ["main", view.label], ["legacy", "1.2 SI units"], ["custom", custom.name],
  ]);
});

test("historical maths component marks stay separate from specific topics", () => {
  const component = { id: "heading", name: "1. Pure Mathematics 1 (for Paper 1)" };
  const specific = { id: "specific", name: "1.1 Quadratics" };
  const heading = { group: "paper-one", label: "Pure Mathematics 1 (for Paper 1)", historicalLabel: "Pure Mathematics 1 (for Paper 1)", legacy: true, historicalGroup: true, order: 0, years: [2028] };
  const topic = { group: "quadratics", label: "Quadratics", historicalLabel: "Quadratics", legacy: false, order: 1, years: [2028] };
  const workspace = {
    ...d,
    topics: [component, specific],
    papers: [{ id: a.paper, year: 2028 }],
    _syllabusTopicViews: { heading: [heading], specific: [topic] },
  };
  const rows = [
    { topic: "heading", earned: 1, maximum: 3 },
    { topic: "specific", earned: 2, maximum: 3 },
  ];
  assert.deepEqual(priorities([{ ...a, mode: "Detailed", rows }], workspace).map(record => [
    record.label, record.max, record.historical,
  ]), [["Pure Mathematics 1 (for Paper 1)", 3, true], ["Quadratics", 3, false]]);
  const options = { managed: ["heading", "specific"], eligible: [
    { id: "specific", label: "Quadratics", parent: "1", parentLabel: heading.label },
  ] };
  assert.deepEqual(markingTopicOptions(workspace, workspace.topics, options, "heading"), [
    { id: "1", label: heading.label, items: [["specific", "Quadratics"]] },
    { id: "other", label: null, items: [["heading", heading.label]] },
  ]);
});
