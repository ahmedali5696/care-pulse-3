import assert from "node:assert/strict";
import { test } from "node:test";
import { formatCairoDate, formatCairoInstant } from "./format.ts";

test("R01 equivalent qualified instants display the same Cairo date and time in both locales", () => {
  const instants = [
    "2026-12-12T09:30:00+02:00", "2026-12-12T07:30:00Z", "2026-12-12T07:30:00+00:00",
    "2026-12-12T02:30:00-05:00", "2026-12-12T13:00:00+05:30", "2026-12-12T07:30:00.000000Z",
  ];
  for (const locale of ["en", "ar"]) {
    const wallTime = new Intl.DateTimeFormat(locale, {
      dateStyle: "medium", timeStyle: "short", timeZone: "UTC", calendar: "gregory",
    }).format(new Date("2026-12-12T09:30:00Z"));
    for (const instant of instants) assert.equal(formatCairoInstant(instant, locale), wallTime, instant);
    const nextDay = new Intl.DateTimeFormat(locale, {
      dateStyle: "medium", timeStyle: "short", timeZone: "UTC", calendar: "gregory",
    }).format(new Date("2026-12-13T00:30:00Z"));
    assert.equal(formatCairoInstant("2026-12-12T22:30:00Z", locale), nextDay);
  }
});

test("R01 invalid or unqualified instants are rejected rather than normalized", () => {
  for (const instant of [
    "", "2026-12-12", "2026-12-12T09:30:00", "2026-12-12 09:30:00Z",
    "2026-02-30T09:30:00+02:00", "2026-13-12T09:30:00Z", "2026-12-12T24:00:00Z",
    "2026-12-12T09:60:00Z", "2026-12-12T09:30:00+24:00", "2026-12-12T09:30:00+02:60",
    "2026-12-12T09:30:00+02", "2026-12-12T09:30:00Z trailing",
  ]) assert.throws(() => formatCairoInstant(instant, "en"), RangeError, instant);
});

test("R01 date-only service days stay untimed in both locales", () => {
  for (const locale of ["en", "ar"]) {
    const expected = new Intl.DateTimeFormat(locale, {
      dateStyle: "medium", timeZone: "UTC", calendar: "gregory",
    }).format(new Date("2026-12-12T00:00:00Z"));
    assert.equal(formatCairoDate("2026-12-12", locale), expected);
    assert.throws(() => formatCairoDate("2026-02-30", locale), RangeError);
    assert.throws(() => formatCairoDate("2026-12-12T00:00:00Z", locale), RangeError);
  }
});
