import { describe, expect, it } from "vitest";

import { canApprove, gbp, ms, parseAmount, pct, reasonLabel, reasonValid, when } from "@/lib/format";

describe("approve gate (DR-17)", () => {
  it("needs PendingHumanReview and no unacknowledged reasons", () => {
    expect(canApprove([], "PendingHumanReview")).toBe(true);
    expect(canApprove(["legal_threat"], "PendingHumanReview")).toBe(false);
    expect(canApprove([], "ExceptionQueue")).toBe(false);
    expect(canApprove([], "Dispatched")).toBe(false);
  });
});

describe("reason validation (DR-13, DR-23)", () => {
  it("rejects blank and over-long", () => {
    expect(reasonValid("")).toBe(false);
    expect(reasonValid("   ")).toBe(false);
    expect(reasonValid("needs another look")).toBe(true);
    expect(reasonValid("x".repeat(500))).toBe(true);
    expect(reasonValid("x".repeat(501))).toBe(false);
  });
});

describe("amount parsing", () => {
  it("accepts pounds with up to two decimals", () => {
    expect(parseAmount("0")).toBe(0);
    expect(parseAmount("150")).toBe(150);
    expect(parseAmount("150.01")).toBe(150.01);
    expect(parseAmount(" 25.5 ")).toBe(25.5);
  });
  it("rejects everything else", () => {
    for (const bad of ["", "-1", "1e3", "12.345", "abc", "1,000", "1000001", "NaN", "0x10", "1.", ".5"]) {
      expect(parseAmount(bad)).toBeNull();
    }
  });
});

describe("formatting", () => {
  it("formats money, percent and time", () => {
    expect(gbp(150)).toBe("£150.00");
    expect(gbp(null)).toBe("n/a");
    expect(pct(0.9)).toBe("90.0%");
    expect(pct(undefined)).toBe("n/a");
    expect(ms(250)).toBe("250 ms");
    expect(ms(1500)).toBe("1.50 s");
    expect(when("2026-11-30T12:00:00Z")).toBe("2026-11-30 12:00:00 UTC");
    expect(when("garbage")).toBe("n/a");
    expect(when(null)).toBe("n/a");
  });
  it("labels every review reason and falls back to the code", () => {
    expect(reasonLabel("redress_above_150")).toContain("£150");
    expect(reasonLabel("something_new")).toBe("something_new");
  });
});
