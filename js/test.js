import { test } from "node:test";
import assert from "node:assert/strict";
import { wilsonInterval } from "./index.js";

const close = (got, want) => {
  for (let i = 0; i < 2; i++) {
    assert.ok(Math.abs(got[i] - want[i]) <= 1e-8 * Math.max(1, Math.abs(want[i])), `${got} vs ${want}`);
  }
};

test("matches the Python reference values", () => {
  close(wilsonInterval(8, 10), [0.49016247153664183, 0.9433178485456247]);
  close(wilsonInterval(481, 500), [0.9414152274693561, 0.9755398819441696]);
  close(wilsonInterval(1, 1, { confidence: 0.99 }), [0.1309775432801859, 1]);
});

test("edges are exact", () => {
  assert.equal(wilsonInterval(0, 10)[0], 0);
  assert.equal(wilsonInterval(10, 10)[1], 1);
});

test("rejects bad input", () => {
  for (const [s, n, c] of [[1, 0], [-1, 5], [6, 5], [1, 5, 0], [1, 5, 1]]) {
    assert.throws(() => wilsonInterval(s, n, c === undefined ? {} : { confidence: c }), RangeError);
  }
  assert.throws(() => wilsonInterval(1.5, 5), TypeError);
});
