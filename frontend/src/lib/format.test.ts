import { describe, expect, it } from "vitest";
import { date, explain, humanize, inr, pct } from "./format";

describe("format", () => {
  it("formats rupees with Indian grouping", () => {
    expect(inr("17257.50")).toBe("₹17,257.50");
    expect(inr("1000000")).toBe("₹10,00,000.00");
    expect(inr(null)).toBe("–");
  });
  it("formats percentages from fractions", () => {
    expect(pct("0.18")).toBe("18%");
    expect(pct("0.05")).toBe("5%");
  });
  it("formats ISO dates", () => {
    expect(date("2026-12-05")).toMatch(/5 Dec 2026/);
  });
  it("explains validation problems field by field", () => {
    expect(explain({ status: 422, title: "", detail: "Request validation failed", code: "validation_error",
      errors: [{ loc: ["body", "phone"], msg: "String should match pattern" }] })).toBe("Phone: String should match pattern");
    expect(explain({ status: 422, title: "", detail: "Age 70 outside eligible range 18-65", code: "ineligible_age" })).toContain("Age 70");
  });
  it("humanizes keys", () => expect(humanize("pre_existing_condition")).toBe("Pre existing condition"));
});
