import { describe, expect, it } from "vitest";
import { ageSeconds, formatAge, formatBytes, formatPercent, formatUtcTime } from "./format";

describe("formatBytes", () => {
  it("formats B/KiB/MiB/GiB/TiB correctly", () => {
    expect(formatBytes(0)).toBe("0.0 B");
    expect(formatBytes(512)).toBe("512.0 B");    expect(formatBytes(2048)).toBe("2.0 KiB");
    expect(formatBytes(8_000_000_000)).toBe("7.5 GiB");
    expect(formatBytes(1099511627776)).toBe("1.0 TiB");
  });
  it("returns em dash for missing data, never 0", () => {
    expect(formatBytes(null)).toBe("—");
    expect(formatBytes(undefined)).toBe("—");
  });
});

describe("formatPercent", () => {
  it("formats with one decimal", () => {
    expect(formatPercent(42.04)).toBe("42.0%");
    expect(formatPercent(0)).toBe("0.0%");
    expect(formatPercent(100)).toBe("100.0%");
  });
  it("returns em dash for missing data", () => {
    expect(formatPercent(null)).toBe("—");
    expect(formatPercent(undefined)).toBe("—");
  });
});

describe("formatUtcTime", () => {
  it("renders UTC timestamp with suffix", () => {
    expect(formatUtcTime("2026-11-08T12:00:00Z")).toBe("2026-11-08 12:00:00 UTC");
  });
  it("returns em dash for null", () => {
    expect(formatUtcTime(null)).toBe("—");
  });
  it("returns 'unknown' for garbage", () => {
    expect(formatUtcTime("not-a-date")).toBe("unknown");
  });
});

describe("age/formatAge", () => {
  it("computes non-negative age and human string", () => {
    const now = Date.parse("2026-11-08T12:05:00Z");
    expect(ageSeconds("2026-11-08T12:04:30Z", now)).toBeCloseTo(30, 0);
    expect(formatAge(30)).toBe("30s ago");
    expect(formatAge(90)).toBe("1m 30s ago");
    expect(formatAge(4525)).toBe("1h 15m ago");
  });
  it("returns null/— for missing", () => {
    expect(ageSeconds(null)).toBeNull();
    expect(formatAge(null)).toBe("—");
  });
});
