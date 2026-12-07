import { describe, expect, it } from "vitest";
import { isFactValue, splitFact, toBlocks } from "./docContent";

describe("toBlocks", () => {
  it("groups bullets and keeps paragraphs", () => {
    expect(toBlocks("Intro line.\n- a\n- b\n\nAfter.")).toEqual([
      { kind: "p", text: "Intro line." },
      { kind: "list", items: ["a", "b"] },
      { kind: "p", text: "After." },
    ]);
  });
  it("turns Q/A bullets into question and answer pairs", () => {
    expect(toBlocks("- Q: Is it covered? A: Yes, after 30 days.\n- Q: Cashless? A: At network hospitals.")).toEqual([
      { kind: "qa", items: [{ q: "Is it covered?", a: "Yes, after 30 days." }, { q: "Cashless?", a: "At network hospitals." }] },
    ]);
  });
});

describe("splitFact", () => {
  it("splits label: value items only", () => {
    expect(splitFact("Sum insured: INR 500,000.00")).toEqual(["Sum insured", "INR 500,000.00"]);
    expect(splitFact("Own damage from accidents, fire and lightning.")).toBeNull();
  });
});

describe("isFactValue", () => {
  it("accepts amounts and dates, rejects definitions and long sentences", () => {
    expect(isFactValue("INR 500,000.00")).toBe(true);
    expect(isFactValue("2027-12-04")).toBe(true);
    expect(isFactValue("none")).toBe(true);
    expect(isFactValue("multi year term -5%")).toBe(true);
    expect(isFactValue("the person who receives the sum insured")).toBe(false);
    expect(isFactValue("Contact InsuraNext support by email or phone (see Contact on your schedule); we acknowledge within 24 hours.")).toBe(false);
  });
});
