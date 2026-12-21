import assert from "node:assert/strict";
import { test } from "node:test";
import { validDiscoveryPage } from "./discovery-page.ts";
import { completeLaneEntries, sameLanePage, validFirstLanePage } from "./lane-pages.ts";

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

test("lane collection binds every page to one revision-bound complete set", () => {
  const first = {
    queue_day_id: "day", queue_day_revision: 4, total_waiting: 105, limit: 100, offset: 0,
    entries: Array.from({ length: 100 }, (_, index) => ({ queue_entry_id: `e${index}` })),
  };
  const second = {
    ...first, offset: 100,
    entries: Array.from({ length: 5 }, (_, index) => ({ queue_entry_id: `e${100 + index}` })),
  };
  assert.equal(validFirstLanePage(first), true);
  assert.equal(validFirstLanePage({ ...first, entries: first.entries.slice(1) }), false);
  assert.equal(sameLanePage(first, second, 100), true);
  for (const changed of [
    { queue_day_id: "other" }, { queue_day_revision: 5 }, { total_waiting: 106 }, { entries: [] },
  ]) {
    assert.equal(sameLanePage(first, { ...second, ...changed }, 100), false);
  }
  assert.equal(sameLanePage(first, second, 0), false);
  assert.equal(completeLaneEntries(105, [...first.entries, ...second.entries]), true);
  assert.equal(completeLaneEntries(106, [...first.entries, ...second.entries]), false);
  assert.equal(
    completeLaneEntries(105, [...first.entries, ...second.entries.slice(0, 4), second.entries[0]]),
    false,
  );
});
