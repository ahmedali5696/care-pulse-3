import assert from "node:assert/strict";
import { test } from "node:test";
import { validDiscoveryPage } from "./discovery-page.ts";

test("empty discovery page beyond a shrunk total stays valid for offset clamping", () => {
  assert.equal(validDiscoveryPage(10, 9, 10, 0), true);
  assert.equal(validDiscoveryPage(9, 9, 10, 0), true);
});

test("discovery page rejects rows beyond the limit or the remaining total", () => {
  assert.equal(validDiscoveryPage(10, 9, 10, 1), false);
  assert.equal(validDiscoveryPage(5, 9, 10, 5), false);
  assert.equal(validDiscoveryPage(0, 9, 10, 10), false);
  assert.equal(validDiscoveryPage(0, 9, 10, 9), true);
});
