"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import Script from "next/script";
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Notice, Skeleton } from "@/components/ui/feedback";
import { track } from "@/lib/analytics";
import { env } from "@/lib/env";
import { cn } from "@/lib/utils";

export type TurnstileStatus = "loading" | "ready" | "verified" | "expired" | "error";

export interface TurnstileRef {
  reset: () => void;
}

interface TurnstileProps {
  onVerify: (token: string) => void;
  onExpire?: () => void;
  onError?: (code?: string) => void;
  onStatus?: (status: TurnstileStatus) => void;
  className?: string;
}

declare global {
  interface Window {
    turnstile?: {
      render: (
        container: HTMLElement,
        options: {
          sitekey: string;
          callback: (token: string) => void;
          "error-callback"?: (errorCode?: string) => void;
          "expired-callback"?: () => void;
          "timeout-callback"?: () => void;
          theme?: "light" | "dark" | "auto";
          size?: "normal" | "compact" | "flexible";
        },
      ) => string;
      reset: (widgetId: string) => void;
      remove: (widgetId: string) => void;
    };
  }
}

const SCRIPT_TIMEOUT_MS = 12_000;

export const Turnstile = forwardRef<TurnstileRef, TurnstileProps>(function Turnstile(
  { onVerify, onExpire, onError, onStatus, className },
  ref,
) {
  const pathname = usePathname();
  const containerRef = useRef<HTMLDivElement>(null);
  const widgetIdRef = useRef<string | null>(null);
  const statusRef = useRef<TurnstileStatus>("loading");
  const [status, setStatus] = useState<TurnstileStatus>("loading");
  const [retryKey, setRetryKey] = useState(0);
  const siteKey = env.turnstileSiteKey;

  // Keep the latest callbacks in refs so a parent re-render (e.g. typing in the form)
  // does not remove and re-create the widget, which left it stuck on "Verifying...".
  const onVerifyRef = useRef(onVerify);
  const onExpireRef = useRef(onExpire);
  const onErrorRef = useRef(onError);
  const onStatusRef = useRef(onStatus);
  const pathnameRef = useRef(pathname);

  useEffect(() => {
    onVerifyRef.current = onVerify;
    onExpireRef.current = onExpire;
    onErrorRef.current = onError;
    onStatusRef.current = onStatus;
    pathnameRef.current = pathname;
  }, [onVerify, onExpire, onError, onStatus, pathname]);

  const updateStatus = (next: TurnstileStatus) => {
    statusRef.current = next;
    setStatus(next);
    onStatusRef.current?.(next);
  };

  const handleFailure = (code: string) => {
    updateStatus("error");
    onExpireRef.current?.();
    onErrorRef.current?.(code);
    track("turnstile_error", { page: pathnameRef.current || "/", code });
  };

  const handleRetry = () => {
    if (widgetIdRef.current && typeof window !== "undefined" && window.turnstile) {
      updateStatus("ready");
      try {
        window.turnstile.reset(widgetIdRef.current);
        return;
      } catch {
        // Fall through to full re-render if reset throws.
      }
    }
    widgetIdRef.current = null;
    updateStatus("loading");
    setRetryKey((k) => k + 1);
  };

  useImperativeHandle(ref, () => ({
    reset: () => {
      updateStatus("ready");
      if (widgetIdRef.current && typeof window !== "undefined" && window.turnstile) {
        try {
          window.turnstile.reset(widgetIdRef.current);
        } catch {
          // ignore reset error
        }
      }
    },
  }));

  useEffect(() => {
    if (!siteKey || !containerRef.current) return;
    let cancelled = false;
    let interval: ReturnType<typeof setInterval> | undefined;
    let loadTimeout: ReturnType<typeof setTimeout> | undefined;

    function renderWidget() {
      if (cancelled || !window.turnstile || !containerRef.current || widgetIdRef.current) return;
      try {
        widgetIdRef.current = window.turnstile.render(containerRef.current, {
          sitekey: siteKey,
          size: "flexible",
          callback: (token: string) => {
            if (cancelled) return;
            updateStatus("verified");
            onVerifyRef.current(token);
          },
          "error-callback": (errorCode?: string) => {
            if (cancelled) return;
            handleFailure(errorCode ? String(errorCode) : "error");
          },
          "expired-callback": () => {
            if (cancelled) return;
            updateStatus("expired");
            onExpireRef.current?.();
          },
          "timeout-callback": () => {
            if (cancelled) return;
            handleFailure("timeout");
          },
        });
        Promise.resolve().then(() => {
          if (!cancelled && statusRef.current === "loading") {
            updateStatus("ready");
          }
        });
      } catch {
        handleFailure("render_failed");
      }
    }

    if (typeof window !== "undefined" && window.turnstile) {
      renderWidget();
    } else {
      interval = setInterval(() => {
        if (typeof window !== "undefined" && window.turnstile) {
          clearInterval(interval);
          if (loadTimeout) clearTimeout(loadTimeout);
          renderWidget();
        }
      }, 100);
      loadTimeout = setTimeout(() => {
        if (interval) clearInterval(interval);
        if (!cancelled && !widgetIdRef.current && statusRef.current === "loading") {
          handleFailure("script_timeout");
        }
      }, SCRIPT_TIMEOUT_MS);
    }

    return () => {
      cancelled = true;
      if (interval) clearInterval(interval);
      if (loadTimeout) clearTimeout(loadTimeout);
      if (widgetIdRef.current && typeof window !== "undefined" && window.turnstile) {
        try {
          window.turnstile.remove(widgetIdRef.current);
        } catch {
          // ignore remove error
        }
        widgetIdRef.current = null;
      }
    };
  }, [siteKey, retryKey]);

  if (!siteKey) return null;

  return (
    <div className={cn("w-full", className)}>
      <Script
        src="https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit"
        strategy="lazyOnload"
        onError={() => {
          if (statusRef.current === "loading") {
            handleFailure("script_load_failed");
          }
        }}
      />
      {status === "error" && (
        <div className="max-w-sm space-y-1.5">
          <Notice
            tone="error"
            action={
              <Button type="button" variant="secondary" size="sm" onClick={handleRetry}>
                Try again
              </Button>
            }
          >
            We couldn&apos;t verify your browser. Check your connection, turn off strict tracking protection or VPN for
            this site, and try again.
          </Notice>
          <p className="text-xs text-slate">
            Still stuck?{" "}
            <Link href="/contact" className="font-medium text-ink underline underline-offset-4">
              Contact us
            </Link>
          </p>
        </div>
      )}
      <div className={cn("relative min-h-[65px] w-full max-w-[300px]", status === "error" && "hidden")}>
        {status === "loading" && (
          <div className="absolute inset-0 flex items-center justify-center rounded-md border border-line bg-surface/80 px-3">
            <Skeleton className="absolute inset-0 rounded-md opacity-40" />
            <span className="relative text-xs font-medium text-slate">Loading security check…</span>
          </div>
        )}
        <div ref={containerRef} className="min-h-[65px] w-full max-w-[300px]" />
      </div>
    </div>
  );
});
