import { api } from "../api/client";
import type { Notification } from "../api/types";
import { Empty, ErrorNote, PageHeader, useLoad } from "../components/ui";
import { date } from "../lib/format";

export function InboxPage() {
  const { data, error, reload } = useLoad(() => api<Notification[]>("/notifications/me"));
  async function markRead(id: string) {
    await api(`/notifications/me/${id}/read`, { method: "POST" });
    reload();
  }
  return (
    <>
      <PageHeader title="Messages" />
      <ErrorNote error={error} />
      {data?.length === 0 && <Empty><p>No messages yet. Updates about your applications and payments will show up here.</p></Empty>}
      <ul className="inbox">
        {data?.map((n) => (
          <li key={n.id} className={n.read_at ? "read" : "unread"}>
            <div className="inbox-head">
              <strong>{n.subject}</strong>
              <time>{date(n.created_at)}</time>
            </div>
            <p>{n.body}</p>
            {!n.read_at && <button className="btn link" onClick={() => markRead(n.id)}>Mark as read</button>}
          </li>
        ))}
      </ul>
    </>
  );
}
