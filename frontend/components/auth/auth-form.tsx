"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { Turnstile, type TurnstileStatus } from "@/components/common/turnstile";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/feedback";
import { FieldError, FieldHint, Input, Label } from "@/components/ui/field";
import { PasswordInput } from "@/components/ui/password-input";
import { track } from "@/lib/analytics";
import { env, missingConfig } from "@/lib/env";
import { getSupabaseBrowser } from "@/lib/supabase/client";
import {
  PASSWORD_RULES,
  safeNextPath,
  signInSchema,
  signUpSchema,
  type SignInValues,
  type SignUpValues,
} from "@/lib/validation";

export function authErrorMessage(message: string): string {
  const m = message.toLowerCase();
  if (m.includes("invalid login")) return "That email and password don't match an account.";
  if (m.includes("email not confirmed")) return "Confirm your email first. Check your inbox for the link.";
  if (m.includes("already registered")) return "An account with this email already exists. Sign in instead.";
  if (m.includes("rate limit") || m.includes("too many")) return "Too many attempts. Wait a minute and try again.";
  if (m.includes("password")) return message;
  return "Couldn't complete that. Check your details and try again.";
}

export function RequiredMark() {
  return (
    <span aria-hidden="true" className="text-signal">
      {" "}
      *
    </span>
  );
}

export function ConfigWarning() {
  const missing = missingConfig();
  if (missing.length === 0) return null;
  return (
    <Notice tone="error" title="This app isn't configured yet">
      Set {missing.join(", ")} in frontend/.env.local and restart the dev server.
    </Notice>
  );
}

export function SignInForm() {
  const router = useRouter();
  const params = useSearchParams();
  const [formError, setFormError] = useState<string | null>(null);
  const [captchaToken, setCaptchaToken] = useState<string | null>(null);
  const [turnstileStatus, setTurnstileStatus] = useState<TurnstileStatus>("loading");
  const [turnstileKey, setTurnstileKey] = useState(0);
  const {
    register,
    watch,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<SignInValues>({
    resolver: zodResolver(signInSchema),
    mode: "onTouched",
    defaultValues: { email: params.get("email") ?? "" },
  });

  const emailValue = watch("email")?.trim() ?? "";
  const forgotHref = emailValue ? `/forgot-password?email=${encodeURIComponent(emailValue)}` : "/forgot-password";

  const onSubmit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    void handleSubmit(async (values) => {
      setFormError(null);
      try {
        const supabase = getSupabaseBrowser();
        // Keep anonymous guest access token in memory only
        const { data: existingSessionData } = await supabase.auth.getSession();
        const guestToken =
          existingSessionData.session?.user?.is_anonymous && existingSessionData.session?.access_token
            ? existingSessionData.session.access_token
            : null;

        const { data: newAuthData, error } = await supabase.auth.signInWithPassword({
          email: values.email,
          password: values.password,
          ...(captchaToken ? { options: { captchaToken } } : {}),
        });
        if (error) {
          setFormError(authErrorMessage(error.message));
          setCaptchaToken(null);
          setTurnstileKey((k) => k + 1);
          return;
        }

        track("login", { method: "email" });

        // If an anonymous guest session existed, claim its rows
        if (guestToken && newAuthData.session?.access_token) {
          try {
            await fetch(`${env.apiUrl}/guest/claim`, {
              method: "POST",
              headers: {
                "Content-Type": "application/json",
                Authorization: `Bearer ${newAuthData.session.access_token}`,
              },
              body: JSON.stringify({ guest_token: guestToken }),
            });
          } catch (err) {
            console.error("Claim error:", err);
          }
        }

        router.replace(safeNextPath(params.get("next")));
        router.refresh();
      } catch (e) {
        setFormError(e instanceof Error ? e.message : "Couldn't sign in.");
        setCaptchaToken(null);
        setTurnstileKey((k) => k + 1);
      }
    })(e);
  };

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-5">
      <ConfigWarning />
      {params.get("link") === "invalid" && (
        <Notice tone="error">
          That confirmation link is invalid or has expired. Sign in, or sign up again to get a new link.
        </Notice>
      )}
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
      <div className="space-y-1.5">
        <Label htmlFor="password">
          Password
          <RequiredMark />
        </Label>
        <PasswordInput
          id="password"
          autoComplete="current-password"
          required
          aria-invalid={!!errors.password}
          aria-describedby="password-error"
          {...register("password")}
        />
        <FieldError id="password-error" message={errors.password?.message} />
        <div className="pt-0.5 text-right">
          <Link href={forgotHref} className="text-xs font-medium text-slate underline underline-offset-4 hover:text-ink">
            Forgot password?
          </Link>
        </div>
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
        Sign in
      </Button>
      <p className="text-center text-sm text-slate">
        New here?{" "}
        <Link
          href={`/signup${params.get("next") ? `?next=${encodeURIComponent(params.get("next")!)}` : ""}`}
          className="font-medium text-ink underline underline-offset-4"
        >
          Create an account
        </Link>
      </p>
    </form>
  );
}

export function SignUpForm() {
  const router = useRouter();
  const params = useSearchParams();
  const [formError, setFormError] = useState<string | null>(null);
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [captchaToken, setCaptchaToken] = useState<string | null>(null);
  const [turnstileStatus, setTurnstileStatus] = useState<TurnstileStatus>("loading");
  const [turnstileKey, setTurnstileKey] = useState(0);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<SignUpValues>({
    resolver: zodResolver(signUpSchema),
    mode: "onTouched",
    defaultValues: { email: params.get("email") ?? "" },
  });

  const passwordRulesText = PASSWORD_RULES.map((rule) => rule.label).join(" · ");

  const onSubmit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    void handleSubmit(async (values) => {
      setFormError(null);
      try {
        const next = safeNextPath(params.get("next"));
        const supabase = getSupabaseBrowser();
        const {
          data: { session: currentSession },
        } = await supabase.auth.getSession();
        const isAnonymous = Boolean(currentSession?.user?.is_anonymous);

        if (isAnonymous) {
          // Converting anonymous user to permanent user
          const { data, error } = await supabase.auth.updateUser(
            {
              email: values.email,
              password: values.password,
              data: { display_name: values.name },
            },
            {
              emailRedirectTo: `${window.location.origin}/auth/callback?next=${encodeURIComponent(next)}`,
              ...(captchaToken ? ({ captchaToken } as { captchaToken: string }) : {}),
            },
          );
          if (error) {
            const msg = error.message.toLowerCase();
            if (msg.includes("already registered") || msg.includes("already in use") || msg.includes("unique")) {
              setFormError(
                "An account with this email already exists. Sign in with your existing account to claim this interview report.",
              );
            } else {
              setFormError(authErrorMessage(error.message));
            }
            setCaptchaToken(null);
            setTurnstileKey((k) => k + 1);
            return;
          }

          track("sign_up", { method: "guest_upgrade" });
          if (data.user && !data.user.email_confirmed_at && !currentSession?.user?.email_confirmed_at) {
            setSentTo(values.email);
          } else {
            router.replace(next);
            router.refresh();
          }
          return;
        }

        // Normal signup
        const { data, error } = await supabase.auth.signUp({
          email: values.email,
          password: values.password,
          options: {
            data: { display_name: values.name },
            emailRedirectTo: `${window.location.origin}/auth/callback?next=${encodeURIComponent(next)}`,
            ...(captchaToken ? { captchaToken } : {}),
          },
        });
        if (error) {
          setFormError(authErrorMessage(error.message));
          setCaptchaToken(null);
          setTurnstileKey((k) => k + 1);
          return;
        }
        track("sign_up", { method: "email" });
        if (data.session) {
          router.replace(next);
          router.refresh();
        } else {
          setSentTo(values.email);
        }
      } catch (e) {
        setFormError(e instanceof Error ? e.message : "Couldn't create the account.");
        setCaptchaToken(null);
        setTurnstileKey((k) => k + 1);
      }
    })(e);
  };

  if (sentTo) {
    return (
      <Notice tone="success" title="Check your email">
        We sent a confirmation link to {sentTo}. Open it on this device to finish creating your account.
      </Notice>
    );
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-5">
      <ConfigWarning />
      {formError && <Notice tone="error">{formError}</Notice>}
      <div className="space-y-1.5">
        <Label htmlFor="name">
          Name
          <RequiredMark />
        </Label>
        <Input
          id="name"
          autoComplete="name"
          required
          aria-invalid={!!errors.name}
          aria-describedby="name-error"
          {...register("name")}
        />
        <FieldError id="name-error" message={errors.name?.message} />
      </div>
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
      <div className="space-y-1.5">
        <Label htmlFor="password">
          Password
          <RequiredMark />
        </Label>
        <PasswordInput
          id="password"
          autoComplete="new-password"
          required
          aria-invalid={!!errors.password}
          aria-describedby="password-rules password-error"
          {...register("password")}
        />
        <FieldHint id="password-rules" className="text-xs">
          {passwordRulesText}
        </FieldHint>
        <FieldError id="password-error" message={errors.password?.message ?? undefined} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="confirm">
          Confirm password
          <RequiredMark />
        </Label>
        <PasswordInput
          id="confirm"
          autoComplete="new-password"
          required
          aria-invalid={!!errors.confirm}
          aria-describedby="confirm-error"
          {...register("confirm")}
        />
        <FieldError id="confirm-error" message={errors.confirm?.message} />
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
      <p className="text-xs text-slate">
        By creating an account you agree to the{" "}
        <Link href="/terms" className="font-medium text-ink underline underline-offset-4">
          Terms of Service
        </Link>{" "}
        and{" "}
        <Link href="/privacy" className="font-medium text-ink underline underline-offset-4">
          Privacy Policy
        </Link>
        .
      </p>
      <Button
        type="submit"
        className="w-full"
        loading={isSubmitting}
        disabled={isSubmitting || (Boolean(env.turnstileSiteKey) && !captchaToken)}
      >
        Create account
      </Button>
      <p className="text-center text-sm text-slate">
        Already have an account?{" "}
        <Link
          href={`/login${params.get("next") ? `?next=${encodeURIComponent(params.get("next")!)}` : ""}`}
          className="font-medium text-ink underline underline-offset-4"
        >
          Sign in
        </Link>
      </p>
    </form>
  );
}
