import { describe, expect, it } from "vitest";
import { guardrailNotes } from "./guardrails";

describe("guardrailNotes", () => {
  it("maps known flags once and ignores unknown ones", () => {
    expect(guardrailNotes(["output:unsupported_amount", "output:unsupported_amount", "something:else"])).toEqual([
      "An amount not found in the policy wording was removed.",
    ]);
    expect(guardrailNotes(undefined)).toEqual([]);
  });
});
