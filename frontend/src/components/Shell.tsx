"use client";

import {
  Header,
  HeaderGlobalAction,
  HeaderGlobalBar,
  HeaderName,
  HeaderNavigation,
  HeaderMenuItem,
  SkipToContent,
} from "@carbon/react";
import { Logout } from "@carbon/icons-react";
import { usePathname, useRouter } from "next/navigation";
import type { ReactNode } from "react";

const NAV: ReadonlyArray<readonly [string, string]> = [
  ["/", "Dashboard"],
  ["/complaints", "Complaints"],
  ["/monitor", "Agent monitor"],
  ["/exceptions", "Exceptions"],
  ["/audit", "Audit"],
  ["/demo-rules", "Demo rules"],
];

export function Shell({ children }: { children: ReactNode }): ReactNode {
  const path = usePathname();
  const router = useRouter();
  if (path === "/login") return <main id="main-content">{children}</main>;

  async function signOut(): Promise<void> {
    await fetch("/api/session", { method: "DELETE", credentials: "same-origin" });
    router.push("/login");
  }

  return (
    <>
      <Header aria-label="Clearview Workbench">
        <SkipToContent />
        <HeaderName href="/" prefix="Clearview">
          Workbench
        </HeaderName>
        <HeaderNavigation aria-label="Main">
          {NAV.map(([href, label]) => (
            <HeaderMenuItem
              key={href}
              href={href}
              isCurrentPage={href === "/" ? path === "/" : path.startsWith(href)}
            >
              {label}
            </HeaderMenuItem>
          ))}
        </HeaderNavigation>
        <HeaderGlobalBar>
          <span className="demo-header-label" role="note">DEMO · synthetic data</span>
          <HeaderGlobalAction aria-label="Sign out" tooltipAlignment="end" onClick={() => void signOut()}>
            <Logout size={20} />
          </HeaderGlobalAction>
        </HeaderGlobalBar>
      </Header>
      <main id="main-content" className="app-main">
        {children}
      </main>
    </>
  );
}
