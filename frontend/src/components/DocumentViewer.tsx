import { Fragment, useEffect, useRef, useState } from "react";
import { api, download } from "../api/client";
import type { DocSummaryResult, DocumentFull } from "../api/types";
import { DOC_TYPES, isFactValue, splitFact, toBlocks, type Block } from "../lib/docContent";
import { date } from "../lib/format";
import { ErrorNote } from "./ui";

function Content({ blocks }: { blocks: Block[] }) {
  return (
    <>
      {blocks.map((b, i) => {
        if (b.kind === "p") return <p key={i}>{b.text}</p>;
        if (b.kind === "qa")
          return (
            <dl key={i} className="doc-qa">
              {b.items.map((x, j) => <Fragment key={j}><dt>{x.q}</dt><dd>{x.a}</dd></Fragment>)}
            </dl>
          );
        const facts = b.items.map(splitFact);
        // Short "Label: value" items (schedules, receipts) read best as a fact table; longer ones as a list with a bold label.
        if (facts.every((f) => f && isFactValue(f[1])))
          return (
            <dl key={i} className="doc-facts">
              {facts.map((f, j) => <Fragment key={j}><dt>{f![0]}</dt><dd>{f![1]}</dd></Fragment>)}
            </dl>
          );
        return (
          <ul key={i} className="doc-list">
            {b.items.map((x, j) => {
              const f = facts[j];
              return <li key={j}>{f ? <><strong>{f[0]}:</strong> {f[1]}</> : x}</li>;
            })}
          </ul>
        );
      })}
    </>
  );
}

/** "text [2] more [3]" with section numbers as buttons that jump to the section. */
function CitedText({ text, onJump }: { text: string; onJump: (n: number) => void }) {
  return (
    <>
      {text.split(/(\[\d{1,2}\])/g).map((part, i) => {
        const m = /^\[(\d{1,2})\]$/.exec(part);
        return m ? (
          <button key={i} type="button" className="cite" title={`Go to section ${m[1]}`} onClick={() => onJump(Number(m[1]))}>{m[1]}</button>
        ) : <Fragment key={i}>{part}</Fragment>;
      })}
    </>
  );
}

export function DocumentViewer({ id, sectionId, onClose }: { id: string; sectionId?: string; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [doc, setDoc] = useState<DocumentFull | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [summary, setSummary] = useState<DocSummaryResult | null>(null);
  const [busy, setBusy] = useState<"summary" | "pdf" | null>(null);
  const [focus, setFocus] = useState<string | undefined>(sectionId);

  useEffect(() => {
    const d = dialog.current;
    if (d && !d.open) d.showModal?.();
    setDoc(null); setSummary(null); setError(null); setFocus(sectionId);
    api<DocumentFull>(`/documents/${id}`).then(setDoc).catch(setError);
  }, [id, sectionId]);

  useEffect(() => {
    if (doc && focus) document.getElementById(`sec-${focus}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [doc, focus]);

  async function summarize() {
    setBusy("summary"); setError(null);
    try { setSummary(await api<DocSummaryResult>(`/documents/${id}/summary`, { method: "POST" })); }
    catch (e) { setError(e); }
    finally { setBusy(null); }
  }

  async function pdf() {
    setBusy("pdf"); setError(null);
    try { await download(`/documents/${id}/pdf`, "InsuraNext-document.pdf"); }
    catch (e) { setError(e); }
    finally { setBusy(null); }
  }

  const jump = (n: number) => setFocus(doc?.sections[n - 1]?.id);

  return (
    <dialog ref={dialog} className="doc-viewer" aria-labelledby="doc-title" onClose={onClose} onCancel={onClose}>
      <div className="doc-toolbar">
        <button className="btn primary" onClick={summarize} disabled={!doc || busy !== null}>
          {busy === "summary" ? "Summarizing…" : summary ? "Summarize again" : "Summarize"}
        </button>
        <button className="btn" onClick={pdf} disabled={!doc || busy !== null}>{busy === "pdf" ? "Preparing PDF…" : "Download PDF"}</button>
        <button className="btn quiet close" onClick={onClose}>Close</button>
      </div>

      <article className="doc-sheet">
        <div className="doc-letterhead"><span className="brand-mark">IN</span> InsuraNext</div>
        {!doc && !error && <p className="muted">Opening document…</p>}
        <ErrorNote error={error} />
        {doc && (
          <>
            <header className="doc-head">
              <p className="doc-type">{DOC_TYPES[doc.doc_type] ?? doc.doc_type}</p>
              <h2 id="doc-title">{doc.title}</h2>
              <p className="muted">
                Issued {date(doc.created_at)}{doc.product ? `, ${doc.product.toLowerCase()} cover` : ""}, version {doc.version}
              </p>
            </header>

            {summary && (
              <section className="doc-summary" aria-live="polite" aria-label="Summary">
                <h3>{summary.status === "ai" ? "Summary" : "Key points"}</h3>
                <p className="doc-summary-lead"><CitedText text={summary.headline} onJump={jump} /></p>
                <ul>{summary.points.map((p, i) => <li key={i}><CitedText text={p} onJump={jump} /></li>)}</ul>
                <p className="muted small">
                  {summary.status === "ai"
                    ? "Written by AI from this document only. The numbers link to the sections it used; the sections below are the binding wording."
                    : "First sentence of each section. Connect an AI model for a written summary."}
                </p>
              </section>
            )}

            <nav className="doc-toc" aria-label="Sections">
              <ol>{doc.sections.map((s) => <li key={s.id}><a href={`#sec-${s.id}`} onClick={(e) => { e.preventDefault(); setFocus(s.id); }}>{s.title}</a></li>)}</ol>
            </nav>

            {doc.sections.map((s, i) => (
              <section key={s.id} id={`sec-${s.id}`} className={`doc-section${focus === s.id ? " focused" : ""}`}>
                <h3><span className="doc-num">{i + 1}</span>{s.title}</h3>
                <Content blocks={toBlocks(s.content)} />
              </section>
            ))}

            <footer className="doc-foot muted small">
              Document version {doc.version}, template {doc.template_version}. Integrity checksum {doc.checksum.slice(0, 16)}.
              This is a computer-generated document and needs no signature.
            </footer>
          </>
        )}
      </article>
    </dialog>
  );
}
