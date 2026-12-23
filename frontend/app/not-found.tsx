import type { Metadata } from "next";
import Link from "next/link";

import { SiteFooter } from "@/components/common/site-footer";
import { SiteHeader } from "@/components/common/site-header";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export const metadata: Metadata = {
  title: "Page not found",
  robots: { index: false },
};

export default function NotFound() {
  return (
    <div className="flex min-h-dvh flex-col">
      <SiteHeader />
      <main id="main" className="mx-auto flex w-full max-w-xl flex-1 flex-col justify-center px-5 py-16">
        <h1 className="text-4xl font-semibold">This page doesn&apos;t exist</h1>
        <p className="mt-3 text-slate">The link may be broken, or the interview may belong to a different account.</p>
        <div className="mt-8 flex flex-wrap gap-3">
          <Link href="/" className={cn(buttonVariants({ variant: "primary" }))}>
            Go to the home page
          </Link>
          <Link href="/pricing" className={cn(buttonVariants({ variant: "secondary" }))}>
            See pricing
          </Link>
        </div>
        <p className="mt-6 text-sm text-slate">
          <Link href="/dashboard" className="font-medium text-ink underline underline-offset-4 hover:text-slate">
            Go to your interviews
          </Link>
        </p>
      </main>
      <SiteFooter />
    </div>
  );
}
