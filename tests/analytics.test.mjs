import test from "node:test";
import assert from "node:assert/strict";
import { result, summary, questions, priorities, blank } from "../src/data.ts";

const d = {
  thresholds: [
    { paper: "variant-12", verified: true, bounds: { A: 8, C: 6, E: 4 } },
  ],
  topics: [{ id: "t" }],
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
