import type { ReactNode } from "react";

import { AppSidebar } from "@/components/sidebar/app-sidebar";
import { TopNav } from "@/components/navbar/top-nav";

interface AppLayoutProps {
  children: ReactNode;
}

export default function AppLayout({
  children,
}: AppLayoutProps) {
  return (
    <div className="flex h-screen gap-3 bg-primary-50 p-3">
      <AppSidebar />

      <div className="flex min-w-0 flex-1 flex-col overflow-hidden rounded-2xl border border-neutral-200 bg-white shadow-sm">
        <TopNav />
        <main className="app-canvas min-h-0 flex-1 overflow-y-auto">
          {children}
        </main>
      </div>
    </div>
  );
}