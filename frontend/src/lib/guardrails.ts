/** Plain-language notes for the guardrail flags returned with AI answers and claim checks. */
const NOTES: Record<string, string> = {
  "input:redacted_aadhaar": "Aadhaar numbers in your text were hidden before the AI saw it.",
  "input:redacted_pan": "PAN numbers in your text were hidden before the AI saw it.",
  "input:redacted_card": "Card numbers in your text were hidden before the AI saw it.",
  "input:injection": "The claim text contained instructions for the AI, so the AI check was skipped.",
  "access:blocked_records": "Records that don't belong to this account were kept away from the AI.",
  "output:unsupported_amount": "An amount not found in the policy wording was removed.",
  "output:unknown_reference": "A policy or claim number not found in the documents was removed.",
  "output:promise_of_outcome": "A promise about the outcome was removed; only an admin decides claims.",
  "output:redacted_aadhaar": "An Aadhaar number in the AI output was hidden.",
  "output:redacted_pan": "A PAN in the AI output was hidden.",
  "output:redacted_card": "A card number in the AI output was hidden.",
  "output:invalid_json": "The AI answer could not be read, so the policy wording is shown instead.",
  "output:invalid_recommendation": "The AI gave an unknown verdict, so it was set to Needs review.",
  "output:instruction_echo": "The AI output repeated instructions and was discarded.",
  "output:empty": "The AI returned no answer.",
  "output:truncated": "A very long AI answer was shortened.",
};

export function guardrailNotes(flags: string[] | undefined): string[] {
  return [...new Set((flags ?? []).map((f) => NOTES[f]).filter((n): n is string => Boolean(n)))];
}
