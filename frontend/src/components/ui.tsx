import { useCallback, useEffect, useState, type ReactNode } from "react";
import { ApiError } from "../api/client";
import { explain, STATUS_LABELS } from "../lib/format";

const STAMP_TONE: Record<string, string> = {
  ACTIVE: "seal", APPROVED: "seal", SUCCEEDED: "seal", PENDING_REVIEW: "amber", PENDING: "amber", DRAFT: "amber",
  SUBMITTED: "amber", IN_REVIEW: "amber", INFO_REQUESTED: "rubric", WITHDRAWN: "muted",
  REJECTED: "rubric", FAILED: "rubric", CANCELLED: "muted", REFUNDED: "muted", RETIRED: "muted", EXPIRED: "muted", CONVERTED: "muted",
};

/** The one expressive element: a rubber-stamp status mark, as on paper policy records. */
export function Stamp({ status }: { status: string }) {
  return <span className={`stamp stamp-${STAMP_TONE[status] ?? "muted"}`}>{STATUS_LABELS[status] ?? status}</span>;
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      {children}
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  const msg = error instanceof ApiError ? explain(error.problem) : "Couldn't reach the server. Check your connection and try again.";
  const rule = error instanceof ApiError ? error.problem.rule : undefined;
  return (
    <p className="note note-error" role="alert">
      {msg}
      {rule && <span className="rule-ref"> (rule {rule})</span>}
    </p>
  );
}

export function useLoad<T>(load: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const reload = useCallback(() => {
    setLoading(true);
    load().then((d) => { setData(d); setError(null); }).catch(setError).finally(() => setLoading(false));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => { reload(); }, [reload]);
  return { data, error, loading, reload };
}

export function PageHeader({ title, lede, children }: { title: string; lede?: string; children?: ReactNode }) {
  return (
    <header className="page-header">
      <div>
        <h1>{title}</h1>
        {lede && <p className="lede">{lede}</p>}
      </div>
      {children}
    </header>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}
