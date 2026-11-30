import { describe, expect, it } from "vitest";
import { ageSeconds, formatUtcTime } from "../format";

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
