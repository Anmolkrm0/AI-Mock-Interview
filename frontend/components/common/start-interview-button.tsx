"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { Turnstile, type TurnstileRef, type TurnstileStatus } from "@/components/common/turnstile";
import { Button } from "@/components/ui/button";
import { track } from "@/lib/analytics";
import { env } from "@/lib/env";
import { getSupabaseBrowser } from "@/lib/supabase/client";
import { cn } from "@/lib/utils";

interface StartInterviewButtonProps {
  className?: string;
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md" | "lg" | "icon";
  children?: React.ReactNode;
  hintClassName?: string;
  /** When set (e.g. on a secondary page CTA), scroll here if the visitor isn't verified yet instead of rendering a second widget. */
  scrollToTarget?: string;
}

// Share verification across multiple StartInterviewButton instances on the same page
// so only one Turnstile widget is rendered while secondary CTAs stay aware of verification.
let sharedCaptchaToken: string | null = null;
const tokenListeners = new Set<(token: string | null) => void>();
const resetListeners = new Set<() => void>();

function setSharedToken(token: string | null) {
  sharedCaptchaToken = token;
  for (const listener of tokenListeners) listener(token);
}

function resetPrimaryWidgets() {
  setSharedToken(null);
  for (const listener of resetListeners) listener();
}

export function StartInterviewButton({
  className,
  variant,
  size = "lg",
  children = "Start an interview",
  hintClassName,
  scrollToTarget,
}: StartInterviewButtonProps) {
  const [loading, setLoading] = useState(false);
  const [captchaToken, setCaptchaToken] = useState<string | null>(() => sharedCaptchaToken);
  const [turnstileStatus, setTurnstileStatus] = useState<TurnstileStatus>("loading");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const turnstileRef = useRef<TurnstileRef>(null);
  const router = useRouter();

  useEffect(() => {
    const onToken = (token: string | null) => setCaptchaToken(token);
    tokenListeners.add(onToken);
    if (!scrollToTarget) {
      const onReset = () => turnstileRef.current?.reset();
      resetListeners.add(onReset);
      return () => {
        tokenListeners.delete(onToken);
        resetListeners.delete(onReset);
        if (resetListeners.size === 0) sharedCaptchaToken = null;
      };
    }
    return () => {
      tokenListeners.delete(onToken);
    };
  }, [scrollToTarget]);

  const hasSiteKey = Boolean(env.turnstileSiteKey);

  const handleStart = async () => {
    try {
      setLoading(true);
      setErrorMessage(null);
      const supabase = getSupabaseBrowser();
      const session =
        typeof supabase?.auth?.getSession === "function"
          ? (await supabase.auth.getSession()).data?.session
          : null;

      if (scrollToTarget && hasSiteKey && !session && !captchaToken) {
        document.getElementById(scrollToTarget)?.scrollIntoView?.({ behavior: "smooth", block: "center" });
        return;
      }

      if (!session && typeof supabase?.auth?.signInAnonymously === "function") {
        const options = captchaToken ? { captchaToken } : undefined;
        const { error } = await supabase.auth.signInAnonymously(options ? { options } : undefined);
        if (error) {
          console.error("Anonymous sign-in error:", error);
          setErrorMessage("We couldn't start your free interview. Please tick the check again or refresh.");
          resetPrimaryWidgets();
          return;
        }
      }
      track("start_interview_click", { guest: !session });
      router.push("/interview/setup");
    } catch (err) {
      console.error(err);
      setErrorMessage("We couldn't start your free interview. Please tick the check again or refresh.");
      resetPrimaryWidgets();
    } finally {
      setLoading(false);
    }
  };

  const isStartDisabled = loading || (!scrollToTarget && hasSiteKey && !captchaToken);

  return (
    <div className="flex w-full flex-col items-stretch gap-2 sm:w-auto sm:items-start">
      {!scrollToTarget && hasSiteKey && (
        <div className="flex w-full flex-col items-start gap-1.5">
          <Turnstile
            ref={turnstileRef}
            onVerify={(token) => {
              setSharedToken(token);
              setErrorMessage(null);
            }}
            onExpire={() => setSharedToken(null)}
            onError={() => setSharedToken(null)}
            onStatus={setTurnstileStatus}
          />
          {!captchaToken && (turnstileStatus === "ready" || turnstileStatus === "expired") && (
            <p className={cn("text-xs text-slate", hintClassName)}>
              {turnstileStatus === "expired"
                ? "Security check expired. Please verify again."
                : "Complete the security check above to start"}
            </p>
          )}
        </div>
      )}
      <Button
        type="button"
        onClick={handleStart}
        loading={loading}
        disabled={isStartDisabled}
        variant={variant}
        size={size}
        className={cn("w-full sm:w-auto", className)}
      >
        {children}
      </Button>
      {errorMessage && (
        <p className="max-w-sm text-left text-xs text-signal" role="alert">
          {errorMessage}
        </p>
      )}
    </div>
  );
}
