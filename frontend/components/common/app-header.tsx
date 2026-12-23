"use client";

import { LogOut } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Wordmark } from "@/components/common/site-header-client";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { getSupabaseBrowser } from "@/lib/supabase/client";
import { cn } from "@/lib/utils";
import type { AdminMeOut } from "@/types/api";

const baseLinks = [
  { href: "/dashboard", label: "Interviews" },
  { href: "/settings", label: "Settings" },
];

export function AppHeader() {
  const pathname = usePathname();
  const router = useRouter();
  const [signingOut, setSigningOut] = useState(false);
  const [isAnonymous, setIsAnonymous] = useState(false);
  // null = still checking; false = signed out (public pages like /pricing, /contact).
  const [hasSession, setHasSession] = useState<boolean | null>(null);
  const [credits, setCredits] = useState<number | null>(null);
  const [isAdmin, setIsAdmin] = useState(() => {
    try {
      return typeof window !== "undefined" && sessionStorage.getItem("ai_mock_is_admin") === "true";
    } catch {
      return false;
    }
  });

  useEffect(() => {
    let active = true;
    const supabase = getSupabaseBrowser();
    if (typeof supabase?.auth?.getSession === "function") {
      supabase.auth.getSession().then(({ data }) => {
        if (!active) return;
        setHasSession(Boolean(data?.session));
        setIsAnonymous(Boolean(data?.session?.user?.is_anonymous));
      });
    }
    return () => {
      active = false;
    };
  }, []);

  const [isHR, setIsHR] = useState(() => {
    try {
      return typeof window !== "undefined" && sessionStorage.getItem("ai_mock_is_hr") === "true";
    } catch {
      return false;
    }
  });

  // Admins' own visits are kept out of Google Analytics from now on in this browser.
  useEffect(() => {
    if (!isAdmin) return;
    try {
      localStorage.setItem("ai_mock_internal", "1");
      (window as unknown as Record<string, unknown>)["ga-disable-G-VT5Z48EW7P"] = true;
    } catch {}
  }, [isAdmin]);

  // Show "Hiring" to people who belong to a hiring company (the endpoint 404s when hiring is off).
  useEffect(() => {
    let active = true;
    if (!hasSession || isAnonymous) return;
    try {
      if (sessionStorage.getItem("ai_mock_is_hr") !== null) return;
    } catch {}
    api<{ orgs: unknown[] }>("/b2b/me", { retries: 0 })
      .then((data) => {
        if (!active) return;
        const hr = (data?.orgs?.length ?? 0) > 0;
        setIsHR(hr);
        try {
          sessionStorage.setItem("ai_mock_is_hr", hr ? "true" : "false");
        } catch {}
      })
      .catch(() => {
        try {
          sessionStorage.setItem("ai_mock_is_hr", "false");
        } catch {}
      });
    return () => {
      active = false;
    };
  }, [hasSession, isAnonymous]);

  useEffect(() => {
    let active = true;
    if (!hasSession || isAnonymous) return;
    try {
      const cached = sessionStorage.getItem("ai_mock_is_admin");
      if (cached === "true") {
        return;
      }
    } catch {
      // Ignore storage errors
    }

    api<AdminMeOut>("/admin/me", { retries: 0 })
      .then((data) => {
        if (!active) return;
        const admin = Boolean(data?.admin);
        setIsAdmin(admin);
        try {
          sessionStorage.setItem("ai_mock_is_admin", admin ? "true" : "false");
        } catch {}
      })
      .catch(() => {
        if (!active) return;
        setIsAdmin(false);
        try {
          sessionStorage.setItem("ai_mock_is_admin", "false");
        } catch {}
      });
    return () => {
      active = false;
    };
  }, [hasSession, isAnonymous]);

  useEffect(() => {
    let active = true;
    if (hasSession && !isAnonymous) {
      api<{ balance: number; is_guest: boolean }>("/billing/balance", { retries: 0 })
        .then((data) => {
          if (!active) return;
          if (!data.is_guest) {
            setCredits(data.balance);
          }
        })
        .catch(() => {});
    }
    return () => {
      active = false;
    };
  }, [hasSession, isAnonymous, pathname]);

  const showHiring = isHR || isAdmin || pathname.startsWith("/hire");
  const links = [
    ...baseLinks,
    ...(showHiring ? [{ href: "/hire", label: "Hiring" }] : []),
    ...(isAdmin ? [{ href: "/admin", label: "Admin" }] : []),
  ];

  async function signOut() {
    setSigningOut(true);
    try {
      sessionStorage.removeItem("ai_mock_is_admin");
      sessionStorage.removeItem("ai_mock_is_hr");
    } catch {}
    await getSupabaseBrowser().auth.signOut();
    router.replace("/login");
    router.refresh();
  }

  return (
    <header className="border-b border-line bg-surface">
      <div className="mx-auto flex max-w-6xl items-center justify-between gap-2 px-4 py-3.5 sm:gap-4 sm:px-8">
        <Wordmark className="text-base sm:text-lg" />
        <nav aria-label="Main" className="flex min-w-0 items-center gap-0.5 sm:gap-1">
          {hasSession === null ? null : !hasSession ? (
            <>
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
              <Link
                href="/login"
                className="hidden min-h-[44px] items-center rounded-sm px-3 py-2 text-sm font-medium text-slate hover:text-ink sm:inline-flex"
              >
                Sign in
              </Link>
              <Link
                href="/signup"
                className="inline-flex min-h-[44px] items-center rounded-md bg-ink px-2.5 py-1.5 text-sm font-medium text-white hover:bg-ink-soft sm:px-3"
              >
                Create account
              </Link>
            </>
          ) : isAnonymous ? (
            <Link
              href={`/signup?next=${encodeURIComponent(pathname)}`}
              className="inline-flex min-h-[44px] items-center rounded-md bg-ink px-3 py-1.5 text-sm font-medium text-white hover:bg-ink-soft"
            >
              Create free account
            </Link>
          ) : (
            <>
              {credits !== null && (
                <Link
                  href="/pricing"
                  className="mr-1 inline-flex min-h-[36px] shrink-0 items-center gap-1.5 rounded-full sm:mr-2 border border-line bg-paper px-3 py-1 text-xs font-medium text-ink transition-colors hover:border-slate hover:bg-surface"
                  title="Your interview credits. Click to buy more."
                >
                  <span className="font-semibold text-ink">{credits}</span>
                  <span className="hidden text-slate sm:inline">{credits === 1 ? "credit" : "credits"}</span>
                </Link>
              )}
              {links.map((l) => (
                <Link
                  key={l.href}
                  href={l.href}
                  aria-current={pathname.startsWith(l.href) ? "page" : undefined}
                  className={cn(
                    "inline-flex min-h-[44px] items-center rounded-sm px-2 py-2 text-sm font-medium text-slate hover:text-ink sm:px-3",
                    pathname.startsWith(l.href) && "text-ink underline decoration-2 underline-offset-[10px]",
                  )}
                >
                  {l.label}
                </Link>
              ))}
              <Button
                variant="ghost"
                size="sm"
                onClick={signOut}
                loading={signingOut}
                aria-label="Sign out"
                className="min-h-[44px] min-w-[44px]"
              >
                {!signingOut && <LogOut />}
                <span className="hidden sm:inline">Sign out</span>
              </Button>
            </>
          )}
        </nav>
      </div>
    </header>
  );
}
