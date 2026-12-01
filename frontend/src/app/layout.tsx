import type { Metadata } from "next";
import type { ReactNode } from "react";

import "./globals.scss";
import { Shell } from "@/components/Shell";

export const metadata: Metadata = {
  title: "Clearview Workbench (DEMO)",
  description: "Demo complaints workbench. Synthetic data only.",
  robots: { index: false, follow: false },
};

export default function RootLayout({ children }: { children: ReactNode }): ReactNode {
  return (
    <html lang="en">
      <body>
        <Shell>{children}</Shell>
      </body>
    </html>
  );
}
