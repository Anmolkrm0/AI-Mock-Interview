"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";

import { authErrorMessage, ConfigWarning, RequiredMark } from "@/components/auth/auth-form";
import { Button, buttonVariants } from "@/components/ui/button";
import { Notice, Skeleton } from "@/components/ui/feedback";
import { FieldError, FieldHint, Label } from "@/components/ui/field";
import { PasswordInput } from "@/components/ui/password-input";
import { getSupabaseBrowser } from "@/lib/supabase/client";
import { PASSWORD_RULES, resetPasswordSchema, type ResetPasswordValues } from "@/lib/validation";

export function ResetPasswordForm() {
  const [sessionState, setSessionState] = useState<"checking" | "valid" | "missing">("checking");
  const [formError, setFormError] = useState<string | null>(null);
  const [updated, setUpdated] = useState(false);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<ResetPasswordValues>({
    resolver: zodResolver(resetPasswordSchema),
    mode: "onTouched",
  });

  useEffect(() => {
    let active = true;
    const supabase = getSupabaseBrowser();
    if (typeof supabase?.auth?.getSession !== "function") {
      Promise.resolve().then(() => {
        if (active) setSessionState("missing");
      });
      return () => {
        active = false;
      };
    }

    supabase.auth
      .getSession()
      .then(({ data }) => {
        if (!active) return;
        const session = data?.session;
        setSessionState(session && !session.user?.is_anonymous ? "valid" : "missing");
      })
      .catch(() => {
        if (active) setSessionState("missing");
      });

    return () => {
      active = false;
    };
  }, []);

  const passwordRulesText = PASSWORD_RULES.map((rule) => rule.label).join(" · ");

  const onSubmit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    void handleSubmit(async (values) => {
      setFormError(null);
      try {
        const supabase = getSupabaseBrowser();
        const { error } = await supabase.auth.updateUser({ password: values.password });
        if (error) {
          setFormError(authErrorMessage(error.message));
          return;
        }
        setUpdated(true);
      } catch (err) {
        setFormError(err instanceof Error ? err.message : "Couldn't update your password.");
      }
    })(e);
  };

  if (sessionState === "checking") {
    return (
      <div className="space-y-4">
        <Skeleton className="h-11 w-full" />
        <Skeleton className="h-11 w-full" />
      </div>
    );
  }

  if (sessionState === "missing") {
    return (
      <Notice
        tone="error"
        action={
          <Link href="/forgot-password" className={buttonVariants({ variant: "secondary", size: "sm" })}>
            Request a new link
          </Link>
        }
      >
        This reset link has expired. Request a new one.
      </Notice>
    );
  }

  if (updated) {
    return (
      <div className="space-y-5">
        <Notice tone="success" title="Password updated">
          Your password has been changed.
        </Notice>
        <Link href="/dashboard" className={buttonVariants({ className: "w-full" })}>
          Go to dashboard
        </Link>
      </div>
    );
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-5">
      <ConfigWarning />
      {formError && <Notice tone="error">{formError}</Notice>}
      <div className="space-y-1.5">
        <Label htmlFor="password">
          New password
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
        <FieldError id="password-error" message={errors.password?.message} />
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
      <Button type="submit" className="w-full" loading={isSubmitting} disabled={isSubmitting}>
        Save new password
      </Button>
    </form>
  );
}
