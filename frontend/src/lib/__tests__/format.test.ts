import { describe, expect, it } from "vitest";
import { ageSeconds, formatTimestamp, formatUtcTime } from "../format";

describe("backend UTC timestamps (run in UTC and Asia/Jakarta)", () => {
  const equivalents = [
    "2026-11-23T02:40:56.123456",
    "2026-11-23T02:40:56.123456Z",
    "2026-11-23T09:40:56.123456+07:00",
    "2026-11-22T21:40:56.123456-05:00",
  ];
  it.each(equivalents)("formats the same instant for %s", timestamp => {
    expect(formatUtcTime(timestamp)).toBe("2026-11-23 02:40:56 UTC");
    expect(ageSeconds(timestamp, Date.parse("2026-11-23T02:41:56.123Z"))).toBe(60);
  });
  it.each([null, undefined, ""])("preserves missing fallback for %s", timestamp => {
    expect(formatUtcTime(timestamp)).toBe("—");
    expect(ageSeconds(timestamp)).toBeNull();
  });
  it("preserves invalid and future fallbacks", () => {
    expect(formatUtcTime("not-a-date")).toBe("unknown");
    expect(ageSeconds("not-a-date")).toBeNull();
    expect(ageSeconds(equivalents[0], Date.parse("2026-11-23T02:00:00Z"))).toBe(0);
  });
});

describe("formatTimestamp (UTC + WIB)", () => {
  it("renders UTC with the WIB time in parentheses", () => {
    expect(formatTimestamp("2026-11-30T08:44:04Z")).toBe(
      "2026-11-30 08:44:04 UTC (15:44:04 WIB)",
    );
    expect(formatTimestamp("2026-12-02T06:45:12Z")).toBe(
      "2026-12-02 06:45:12 UTC (13:45:12 WIB)",
    );
  });
  it("preserves missing and invalid fallbacks", () => {
    expect(formatTimestamp(null)).toBe("—");
    expect(formatTimestamp(undefined)).toBe("—");
    expect(formatTimestamp("not-a-date")).toBe("unknown");
  });
});
