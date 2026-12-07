import { useEffect, useState, useSyncExternalStore } from "react";
import { restoreSession, session, signOut } from "./api/client";
import { defaultView, Layout, type View } from "./components/Layout";
import { ClaimsQueuePage } from "./pages/admin/ClaimsQueue";
import { NotificationsPage } from "./pages/admin/Notifications";
import { ReportsPage } from "./pages/admin/Reports";
import { ReviewsPage } from "./pages/admin/Reviews";
import { RulesPage } from "./pages/admin/Rules";
import { KycPage } from "./pages/admin/Kyc";
import { StaffPage } from "./pages/admin/Staff";
import { AuthPage } from "./pages/Auth";
import { ClaimsPage } from "./pages/Claims";
import { DocumentsPage } from "./pages/Documents";
import { InboxPage } from "./pages/Inbox";
import { PoliciesPage } from "./pages/Policies";
import { ProfilePage } from "./pages/Profile";
import { QuotePage } from "./pages/Quote";

export default function App() {
  const authed = useSyncExternalStore(session.subscribe, () => session.isAuthenticated);
  const [ready, setReady] = useState(false);
  const [view, setView] = useState<View>("policies");

  useEffect(() => { restoreSession().finally(() => setReady(true)); }, []);
  useEffect(() => { if (authed) setView(defaultView(session.roles)); }, [authed]);

  if (!ready) return null;
  if (!authed) return <AuthPage />;

  const page: Record<View, JSX.Element> = {
    policies: <PoliciesPage onQuote={() => setView("quote")} />,
    quote: <QuotePage onPurchased={() => setView("policies")} />,
    claims: <ClaimsPage />,
    documents: <DocumentsPage />,
    inbox: <InboxPage />,
    profile: <ProfilePage />,
    reviews: <ReviewsPage />,
    claimsQueue: <ClaimsQueuePage />,
    reports: <ReportsPage />,
    rules: <RulesPage />,
    notifications: <NotificationsPage />,
    staff: <StaffPage />,
    kyc: <KycPage />,
  };
  return (
    <Layout roles={session.roles} view={view} onNavigate={setView} onSignOut={() => void signOut()}>
      {page[view]}
    </Layout>
  );
}
