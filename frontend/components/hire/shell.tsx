"use client";

import { AppHeader } from "@/components/common/app-header";

export function HireShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col bg-paper">
      <AppHeader />
      <main id="main" className="flex-1 py-10">
        <div className="mx-auto max-w-5xl px-5 sm:px-8">{children}</div>
      </main>
    </div>
  );
}

export const creditsFor = (minutes: number) => Math.ceil(minutes / 10);
