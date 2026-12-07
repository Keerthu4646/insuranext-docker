import type { ReactNode } from "react";
import type { Role } from "../api/types";

export type View =
  | "policies" | "quote" | "claims" | "documents" | "inbox" | "profile"
  | "reviews" | "claimsQueue" | "kyc" | "reports" | "rules" | "notifications" | "staff";

const NAV: { view: View; label: string; roles: Role[] }[] = [
  { view: "policies", label: "My policies", roles: ["customer"] },
  { view: "quote", label: "Get a quote", roles: ["customer"] },
  { view: "claims", label: "Claims", roles: ["customer"] },
  { view: "documents", label: "Documents", roles: ["customer", "underwriter", "admin"] },
  { view: "inbox", label: "Messages", roles: ["customer"] },
  { view: "profile", label: "Profile", roles: ["customer"] },
  { view: "reviews", label: "Review queue", roles: ["underwriter", "admin"] },
  { view: "claimsQueue", label: "Claims", roles: ["underwriter", "admin"] },
  { view: "kyc", label: "Identity checks", roles: ["admin"] },
  { view: "reports", label: "Reports", roles: ["underwriter", "admin"] },
  { view: "rules", label: "Premium rules", roles: ["admin"] },
  { view: "notifications", label: "Notifications", roles: ["admin"] },
  { view: "staff", label: "Staff accounts", roles: ["admin"] },
];

export function defaultView(roles: Role[]): View {
  return roles.includes("customer") ? "policies" : "reviews";
}

export function Layout({ roles, view, onNavigate, onSignOut, children }: {
  roles: Role[]; view: View; onNavigate: (v: View) => void; onSignOut: () => void; children: ReactNode;
}) {
  const items = NAV.filter((n) => n.roles.some((r) => roles.includes(r)));
  const staff = !roles.includes("customer");
  return (
    <div className="shell">
      <nav className="rail" aria-label="Main">
        <div className="brand">
          <span className="brand-mark" aria-hidden>IN</span>
          <span>InsuraNext{staff && <small>Back office</small>}</span>
        </div>
        <ul>
          {items.map((n) => (
            <li key={n.view}>
              <button className={view === n.view ? "rail-link current" : "rail-link"} aria-current={view === n.view ? "page" : undefined}
                onClick={() => onNavigate(n.view)}>{n.label}</button>
            </li>
          ))}
        </ul>
        <button className="rail-link signout" onClick={onSignOut}>Sign out</button>
      </nav>
      <main className="content" id="main">{children}</main>
    </div>
  );
}
