import Link from "next/link";

import { Wordmark } from "@/components/common/site-header-client";
import { buttonVariants } from "@/components/ui/button";
import { getSupabaseServer } from "@/lib/supabase/server";
import { cn } from "@/lib/utils";

export { Wordmark };

export async function SiteHeader() {
  let signedIn = false;
  let isGuest = false;
  try {
    const supabase = await getSupabaseServer();
    const { data } = await supabase.auth.getClaims();
    signedIn = Boolean(data?.claims?.sub);
    isGuest = Boolean(data?.claims?.is_anonymous);
  } catch {
    signedIn = false;
  }
  return (
    <header className="mx-auto flex w-full max-w-6xl items-center justify-between gap-2 px-4 py-5 sm:gap-3 sm:px-8">
      <Wordmark className="text-base sm:text-lg" />
      <nav aria-label="Main" className="flex min-w-0 items-center gap-1.5 sm:gap-2">
        <Link
          href="/pricing"
          className="inline-flex min-h-[44px] items-center whitespace-nowrap rounded-sm px-2 py-2 text-sm font-medium text-slate hover:text-ink sm:px-3"
        >
          Pricing
        </Link>
        <Link
          href="/for-employers"
          className="hidden min-h-[44px] items-center whitespace-nowrap rounded-sm px-3 py-2 text-sm font-medium text-slate hover:text-ink sm:inline-flex"
        >
          For employers
        </Link>
        {signedIn && !isGuest ? (
          <Link href="/dashboard" className={cn(buttonVariants({ variant: "secondary", size: "sm" }), "px-2.5 sm:px-3")}>
            Your interviews
          </Link>
        ) : (
          <>
            <Link href="/login" className={cn(buttonVariants({ variant: "ghost", size: "sm" }), "hidden sm:inline-flex")}>
              Sign in
            </Link>
            <Link href="/signup" className={cn(buttonVariants({ variant: "secondary", size: "sm" }), "px-2.5 sm:px-3")}>
              Create account
            </Link>
          </>
        )}
      </nav>
    </header>
  );
}
