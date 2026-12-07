import { api } from "../../api/client";
import type { Summary } from "../../api/types";
import { ErrorNote, PageHeader, useLoad } from "../../components/ui";
import { inr, PRODUCT_NAMES, STATUS_LABELS } from "../../lib/format";

export function ReportsPage() {
  const { data, error, reload } = useLoad(() => api<Summary>("/admin/reports/summary"));
  const total = data ? Object.values(data.policies_by_status).reduce((a, b) => a + b, 0) : 0;
  return (
    <>
      <PageHeader title="Reports"><button className="btn" onClick={reload}>Refresh</button></PageHeader>
      <ErrorNote error={error} />
      {data && (
        <>
          <dl className="facts wide">
            <div><dt>Premium in force (yearly)</dt><dd>{inr(data.gross_written_premium)}</dd></div>
            <div><dt>Payments collected</dt><dd>{inr(data.payments_collected)}</dd></div>
            <div><dt>Refunded</dt><dd>{inr(data.payments_refunded)}</dd></div>
            <div><dt>Failed payments</dt><dd>{data.failed_payments}</dd></div>
            <div><dt>Waiting for review</dt><dd>{data.pending_reviews}</dd></div>
            <div><dt>Approval rate</dt><dd>{data.approval_rate === null ? "–" : `${Math.round(data.approval_rate * 100)}%`}</dd></div>
            <div><dt>Average time to decide</dt><dd>{data.avg_review_hours === null ? "–" : `${data.avg_review_hours} h`}</dd></div>
          </dl>
          <div className="two-col">
            <table className="table">
              <caption>Policies by status</caption>
              <tbody>{Object.entries(data.policies_by_status).map(([k, v]) => (
                <tr key={k}><th>{STATUS_LABELS[k] ?? k}</th><td className="num">{v}</td><td className="bar-cell"><span className="bar" style={{ width: `${(v / Math.max(total, 1)) * 100}%` }} /></td></tr>
              ))}</tbody>
            </table>
            <table className="table">
              <caption>Policies by product</caption>
              <tbody>{Object.entries(data.policies_by_product).map(([k, v]) => (
                <tr key={k}><th>{PRODUCT_NAMES[k] ?? k}</th><td className="num">{v}</td><td className="bar-cell"><span className="bar" style={{ width: `${(v / Math.max(total, 1)) * 100}%` }} /></td></tr>
              ))}</tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
