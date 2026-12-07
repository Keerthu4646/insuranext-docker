import { Fragment, useState, type FormEvent } from "react";
import { api, download } from "../api/client";
import { DocumentViewer } from "../components/DocumentViewer";
import { DOC_TYPES } from "../lib/docContent";
import { guardrailNotes } from "../lib/guardrails";
import type { AskCitation, AskResponse, DocumentSummary } from "../api/types";
import { Empty, ErrorNote, PageHeader, useLoad } from "../components/ui";
import { date, humanize } from "../lib/format";

const EXAMPLES = ["When does my cover end?", "Is there a waiting period for existing conditions?", "How do I claim after a car accident?"];

/** Renders "text [1] more [2]" with the citation numbers as buttons that open the cited document. */
function AnswerText({ text, citations, onOpen }: { text: string; citations: AskCitation[]; onOpen: (id: string, section?: string) => void }) {
  const parts = text.split(/(\[\d{1,2}\])/g);
  return (
    <p className="answer-text">
      {parts.map((part, i) => {
        const m = part.match(/^\[(\d{1,2})\]$/);
        const c = m && citations.find((x) => x.n === Number(m[1]));
        return c ? (
          <button key={i} className="cite" title={`${c.title}, ${c.section_title}`} onClick={() => onOpen(c.document_id, c.section_id)}>{c.n}</button>
        ) : <Fragment key={i}>{part}</Fragment>;
      })}
    </p>
  );
}

export function DocumentsPage() {
  const { data, error } = useLoad(() => api<DocumentSummary[]>("/documents"));
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState<AskResponse | null>(null);
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState<unknown>(null);
  const [open, setOpen] = useState<{ id: string; section?: string } | null>(null);
  const [type, setType] = useState("");
  const [pdfError, setPdfError] = useState<unknown>(null);

  async function ask(e?: FormEvent, q = question) {
    e?.preventDefault();
    if (q.trim().length < 3) return;
    setQuestion(q);
    setAsking(true); setAskError(null); setResult(null);
    try { setResult(await api<AskResponse>("/documents/ask", { method: "POST", body: { question: q } })); }
    catch (err) { setAskError(err); }
    finally { setAsking(false); }
  }

  function view(id: string, section?: string) {
    setOpen({ id, section });
  }

  async function pdf(id: string) {
    setPdfError(null);
    try { await download(`/documents/${id}/pdf`, "InsuraNext-document.pdf"); } catch (e) { setPdfError(e); }
  }

  const shown = data?.filter((d) => !type || d.doc_type === type);

  return (
    <>
      <PageHeader title="Documents" lede="Your quotes, schedules, notices, receipts and product terms." />

      <section className="ask" aria-labelledby="ask-title">
        <h2 id="ask-title">Ask InsuraNext</h2>
        <p className="muted">Ask about your cover in your own words. Answers come only from your documents and show where they came from.</p>
        <form className="search" onSubmit={ask}>
          <input aria-label="Your question" placeholder="For example: when does my cover end?" minLength={3} maxLength={500} required
            value={question} onChange={(e) => setQuestion(e.target.value)} />
          <button className="btn primary" disabled={asking}>{asking ? "Finding the answer…" : "Ask"}</button>
        </form>
        {!result && !asking && (
          <div className="examples">
            {EXAMPLES.map((q) => <button key={q} type="button" className="btn quiet" onClick={() => ask(undefined, q)}>{q}</button>)}
          </div>
        )}
        <ErrorNote error={askError} />
        {result && (
          <div className={`answer answer-${result.status}`} aria-live="polite">
            {result.status === "extractive" && <p className="answer-label">Most relevant part of your documents</p>}
            {result.status === "answered" && !result.grounded && <p className="answer-label warn">This answer has no source. Check your documents or contact support.</p>}
            <AnswerText text={result.answer} citations={result.citations} onOpen={view} />
            {result.citations.length > 0 && (
              <ol className="sources" aria-label="Sources">
                {result.citations.map((c) => (
                  <li key={c.n} value={c.n}>
                    <button className="btn link" onClick={() => view(c.document_id, c.section_id)}>{c.title}, {c.section_title}</button>
                    <span className="muted"> (version {c.version})</span>
                  </li>
                ))}
              </ol>
            )}
            {guardrailNotes(result.guardrails).length > 0 && (
              <ul className="guardrail-notes" aria-label="Safety checks">{guardrailNotes(result.guardrails).map((n) => <li key={n}>{n}</li>)}</ul>
            )}
            {result.model && <p className="muted small">Answer written by AI from the sources above.</p>}
          </div>
        )}
      </section>

      <div className="doc-list-head">
        <h2 className="section-title">All documents</h2>
        <label className="field inline">
          <span className="field-label">Show</span>
          <select value={type} onChange={(e) => setType(e.target.value)}>
            <option value="">All documents</option>
            {Object.entries(DOC_TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
      </div>
      <ErrorNote error={error} />
      <ErrorNote error={pdfError} />
      {data?.length === 0 && <Empty><p>Documents appear here as soon as you get a quote.</p></Empty>}
      {shown && shown.length === 0 && data && data.length > 0 && <p className="muted">No documents of this type yet.</p>}
      <table className="table">
        <thead><tr><th>Document</th><th>Type</th><th>Issued</th><th><span className="visually-hidden">Actions</span></th></tr></thead>
        <tbody>
          {shown?.map((d) => (
            <tr key={d.id}>
              <td><button className="btn link doc-open" onClick={() => view(d.id)}>{d.title}</button></td>
              <td>{DOC_TYPES[d.doc_type] ?? humanize(d.doc_type.toLowerCase())}</td><td>{date(d.created_at)}</td>
              <td className="row-actions">
                <button className="btn quiet" onClick={() => view(d.id)}>Open</button>
                <button className="btn quiet" onClick={() => pdf(d.id)}>PDF</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {open && <DocumentViewer id={open.id} sectionId={open.section} onClose={() => setOpen(null)} />}
    </>
  );
}
