"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { authErrorMessage, ConfigWarning, RequiredMark } from "@/components/auth/auth-form";
import { Turnstile, type TurnstileStatus } from "@/components/common/turnstile";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/feedback";
import { FieldError, Input, Label } from "@/components/ui/field";
import { env } from "@/lib/env";
import { getSupabaseBrowser } from "@/lib/supabase/client";
import { forgotPasswordSchema, type ForgotPasswordValues } from "@/lib/validation";

const RESET_SENT_MESSAGE =
  "If an account exists for that email, we've sent a reset link. Check your inbox and spam folder.";

export function ForgotPasswordForm() {
  const params = useSearchParams();
  const [formError, setFormError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);
  const [captchaToken, setCaptchaToken] = useState<string | null>(null);
  const [turnstileStatus, setTurnstileStatus] = useState<TurnstileStatus>("loading");
  const [turnstileKey, setTurnstileKey] = useState(0);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<ForgotPasswordValues>({
    resolver: zodResolver(forgotPasswordSchema),
    mode: "onTouched",
    defaultValues: { email: params.get("email") ?? "" },
  });

  const onSubmit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    void handleSubmit(async (values) => {
      setFormError(null);
      try {
        const supabase = getSupabaseBrowser();
        const { error } = await supabase.auth.resetPasswordForEmail(values.email, {
          redirectTo: `${window.location.origin}/auth/callback?next=/reset-password`,
          ...(captchaToken ? { captchaToken } : {}),
        });
        if (error) {
          const msg = error.message.toLowerCase();
          if (msg.includes("rate limit") || msg.includes("too many")) {
            setFormError(authErrorMessage(error.message));
            setCaptchaToken(null);
            setTurnstileKey((k) => k + 1);
            return;
          }
        }
        setSent(true);
      } catch {
        // Never leak account existence or internal details on submit errors.
        setSent(true);
      }
    })(e);
  };

  if (sent) {
    return (
      <div className="space-y-5">
        <Notice tone="success" title="Check your email">
          {RESET_SENT_MESSAGE}
        </Notice>
        <p className="text-center text-sm text-slate">
          <Link href="/login" className="font-medium text-ink underline underline-offset-4">
            Back to sign in
          </Link>
        </p>
      </div>
    );
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-5">
      <ConfigWarning />
      {formError && <Notice tone="error">{formError}</Notice>}
      <div className="space-y-1.5">
        <Label htmlFor="email">
          Email
          <RequiredMark />
        </Label>
        <Input
          id="email"
          type="email"
          autoComplete="email"
          required
          aria-invalid={!!errors.email}
          aria-describedby="email-error"
          {...register("email")}
        />
        <FieldError id="email-error" message={errors.email?.message} />
      </div>
      {env.turnstileSiteKey && (
        <div className="flex flex-col items-center gap-1.5">
          <Turnstile
            key={turnstileKey}
            onVerify={(token) => {
              setCaptchaToken(token);
              setFormError(null);
            }}
            onExpire={() => setCaptchaToken(null)}
            onError={() => setCaptchaToken(null)}
            onStatus={setTurnstileStatus}
          />
          {!captchaToken && (turnstileStatus === "ready" || turnstileStatus === "expired") && (
            <p className="text-xs text-slate">Tick the box above to continue</p>
          )}
        </div>
      )}
      <Button
        type="submit"
        className="w-full"
        loading={isSubmitting}
        disabled={isSubmitting || (Boolean(env.turnstileSiteKey) && !captchaToken)}
      >
        Send reset link
      </Button>
      <p className="text-center text-sm text-slate">
        Remembered it?{" "}
        <Link href="/login" className="font-medium text-ink underline underline-offset-4">
          Sign in
        </Link>
      </p>
    </form>
  );
}
