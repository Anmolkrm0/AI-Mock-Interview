"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Send } from "lucide-react";
import { useRef, useState } from "react";
import { useForm } from "react-hook-form";

import { RequiredMark } from "@/components/auth/auth-form";
import { AppHeader } from "@/components/common/app-header";
import { SiteFooter } from "@/components/common/site-footer";
import { Turnstile, type TurnstileRef, type TurnstileStatus } from "@/components/common/turnstile";
import { Button } from "@/components/ui/button";
import { FieldError, Input, Label, Textarea } from "@/components/ui/field";
import { track } from "@/lib/analytics";
import { env } from "@/lib/env";
import { contactSchema, type ContactValues } from "@/lib/validation";
import { contactApi } from "@/services/contact";

export default function ContactPage() {
  const [captchaToken, setCaptchaToken] = useState<string | null>(null);
  const [turnstileStatus, setTurnstileStatus] = useState<TurnstileStatus>("loading");
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const turnstileRef = useRef<TurnstileRef>(null);
  const hasSiteKey = Boolean(env.turnstileSiteKey);

  const {
    register,
    reset,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<ContactValues>({
    resolver: zodResolver(contactSchema),
    mode: "onTouched",
  });

  const onSubmit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    void handleSubmit(async (values) => {
      try {
        setError(null);
        await contactApi.submit({
          name: values.name,
          email: values.email,
          message: values.message,
          captcha_token: captchaToken,
        });
        setSubmitted(true);
        track("contact_form_submit");
        reset();
        setCaptchaToken(null);
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : "Failed to send message. Please try again.");
        turnstileRef.current?.reset();
        setCaptchaToken(null);
      }
    })(e);
  };

  const isSubmitDisabled = isSubmitting || (hasSiteKey && !captchaToken);

  return (
    <div className="flex min-h-screen flex-col bg-paper">
      <AppHeader />

      <main id="main" className="flex-1 py-12 sm:py-16">
        <div className="mx-auto max-w-2xl px-5 sm:px-8">
          <div className="text-center">
            <h1 className="text-3xl font-semibold tracking-tight text-ink sm:text-4xl">Contact & Support</h1>
            <p className="mt-3 text-slate">
              Questions about interviews, credits or a payment? Send us a message below and we will reply to the email
              you enter.
            </p>
            <p className="mt-2 text-sm text-slate">We reply within 1–2 working days.</p>
          </div>

          <div className="mt-8 rounded-xl border border-line bg-surface p-6 sm:p-8">
            {submitted ? (
              <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-6 text-center dark:border-emerald-800 dark:bg-emerald-950/30">
                <h2 className="text-lg font-semibold text-emerald-800 dark:text-emerald-300">Message Sent!</h2>
                <p className="mt-2 text-sm text-emerald-700 dark:text-emerald-400">
                  Thank you for reaching out. We will review your message and respond to your email as soon as possible.
                </p>
                <Button variant="secondary" size="sm" className="mt-5" onClick={() => setSubmitted(false)}>
                  Send another message
                </Button>
              </div>
            ) : (
              <form onSubmit={onSubmit} noValidate className="space-y-5">
                {error && (
                  <div className="rounded-md border border-signal/20 bg-signal/10 p-3 text-sm text-signal" role="alert">
                    {error}
                  </div>
                )}

                <div className="space-y-1.5">
                  <Label htmlFor="contact-name">
                    Your Name
                    <RequiredMark />
                  </Label>
                  <Input
                    id="contact-name"
                    type="text"
                    required
                    maxLength={128}
                    placeholder="Full Name"
                    aria-invalid={!!errors.name}
                    aria-describedby="contact-name-error"
                    {...register("name")}
                  />
                  <FieldError id="contact-name-error" message={errors.name?.message} />
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="contact-email">
                    Email Address
                    <RequiredMark />
                  </Label>
                  <Input
                    id="contact-email"
                    type="email"
                    required
                    maxLength={255}
                    placeholder="you@example.com"
                    aria-invalid={!!errors.email}
                    aria-describedby="contact-email-error"
                    {...register("email")}
                  />
                  <FieldError id="contact-email-error" message={errors.email?.message} />
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="contact-message">
                    Message
                    <RequiredMark />
                  </Label>
                  <Textarea
                    id="contact-message"
                    required
                    rows={5}
                    maxLength={5000}
                    placeholder="Describe your inquiry, order issue, or feedback in detail…"
                    aria-invalid={!!errors.message}
                    aria-describedby="contact-message-error"
                    {...register("message")}
                  />
                  <FieldError id="contact-message-error" message={errors.message?.message} />
                </div>

                {hasSiteKey && (
                  <div className="space-y-1.5 pt-1">
                    <Turnstile
                      ref={turnstileRef}
                      onVerify={(token) => {
                        setCaptchaToken(token);
                        setError(null);
                      }}
                      onExpire={() => setCaptchaToken(null)}
                      onError={() => setCaptchaToken(null)}
                      onStatus={setTurnstileStatus}
                    />
                    {!captchaToken && (turnstileStatus === "ready" || turnstileStatus === "expired") && (
                      <p className="text-xs text-slate">Tick the box above to submit</p>
                    )}
                  </div>
                )}

                <Button type="submit" loading={isSubmitting} disabled={isSubmitDisabled} className="w-full sm:w-auto">
                  <Send className="mr-2 size-4" /> Send message
                </Button>
              </form>
            )}
          </div>
        </div>
      </main>

      <SiteFooter />
    </div>
  );
}
