/** Turns stored section text into display blocks: paragraphs, bullet lists and question/answer pairs. */
export type Block =
  | { kind: "p"; text: string }
  | { kind: "list"; items: string[] }
  | { kind: "qa"; items: { q: string; a: string }[] };

const QA = /^Q:\s*(.+?)\s+A:\s*(.+)$/;

export function toBlocks(content: string): Block[] {
  const blocks: Block[] = [];
  for (const raw of content.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    const item = line.startsWith("- ") ? line.slice(2).trim() : null;
    const qa = item ? QA.exec(item) : null;
    const last = blocks[blocks.length - 1];
    if (qa) {
      if (last?.kind === "qa") last.items.push({ q: qa[1], a: qa[2] });
      else blocks.push({ kind: "qa", items: [{ q: qa[1], a: qa[2] }] });
    } else if (item !== null) {
      if (last?.kind === "list") last.items.push(item);
      else blocks.push({ kind: "list", items: [item] });
    } else {
      blocks.push({ kind: "p", text: line });
    }
  }
  return blocks;
}

/** "Label: value" bullet items (as on schedules) are shown as a two-column fact list. */
export function splitFact(item: string): [string, string] | null {
  const m = /^([A-Z][^:]{1,40}):\s+(.+)$/.exec(item);
  return m ? [m[1], m[2]] : null;
}

/** A value short and data-like enough for the fact table (amounts, dates, names), not a sentence of explanation. */
export function isFactValue(value: string): boolean {
  const definition = /^[a-z]/.test(value) && value.split(/\s+/).length >= 6;
  return value.length <= 70 && !definition;
}

export const DOC_TYPES: Record<string, string> = {
  POLICY_SCHEDULE: "Policy schedule",
  QUOTE: "Quote",
  NOTICE: "Notice",
  RECEIPT: "Receipt",
  PRODUCT_TERMS: "Product terms",
  CLAIM_DECISION: "Claim decision",
};
