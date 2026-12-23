"use client";

import { Briefcase, CheckCircle2, Clock, Mic } from "lucide-react";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useRef, useState } from "react";

import { Wordmark } from "@/components/common/site-header-client";
import { LoadError, WakingNotice } from "@/components/common/states";
import { Turnstile, type TurnstileRef, type TurnstileStatus } from "@/components/common/turnstile";
import { FileDrop } from "@/components/interview/file-drop";
import { Button } from "@/components/ui/button";
import { Notice, Skeleton } from "@/components/ui/feedback";
import { FieldError, Input, Label } from "@/components/ui/field";
import { useAsync } from "@/hooks/use-async";
import { ApiError, errorMessage } from "@/lib/api";
import { env } from "@/lib/env";
import { getSupabaseBrowser } from "@/lib/supabase/client";
import { b2bApi } from "@/services/b2b";
import { documentsApi, interviewsApi } from "@/services/interviews";

type Step = "form" | "signing_in" | "reading_resume" | "registering" | "preparing";

const STEP_LABEL: Record<Step, string> = {
  form: "",
  signing_in: "Getting things ready…",
  reading_resume: "Reading your resume…",
  registering: "Registering you for this interview…",
  preparing: "Preparing your interview questions. This can take up to a minute…",
};

function CandidateShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col bg-paper">
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex h-16 max-w-3xl items-center justify-between px-5 sm:px-8">
          <Wordmark href="#" />
          <span className="text-xs text-slate">AI first-round interview</span>
        </div>
      </header>
      <main id="main" className="flex-1 py-10 sm:py-14">
        <div className="mx-auto max-w-2xl px-5 sm:px-8">{children}</div>
      </main>
    </div>
  );
}

export default function ApplyPage() {
  const { token } = useParams<{ token: string }>();
  const inviteToken = useSearchParams().get("i");
  const router = useRouter();
  const { data: screening, error, loading, slow, reload } = useAsync(
    () => b2bApi.publicScreening(token, inviteToken),
    [token, inviteToken],
  );
  const invite = screening?.invite ?? null;

  // null = not typed yet, so a personal invite's name shows until the candidate edits it.
  const [typedName, setTypedName] = useState<string | null>(null);
  const [typedEmail, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [resume, setResume] = useState<File | null>(null);
  const [consent, setConsent] = useState(false);
  const [captchaToken, setCaptchaToken] = useState<string | null>(null);
  const [turnstileStatus, setTurnstileStatus] = useState<TurnstileStatus>("loading");
  const [step, setStep] = useState<Step>("form");
  const [formError, setFormError] = useState<string | null>(null);
  const [alreadyTaken, setAlreadyTaken] = useState(false);
  const turnstileRef = useRef<TurnstileRef>(null);

  // A personal invite fills in the candidate's name and fixes their email.
  const fullName = typedName ?? invite?.full_name ?? "";
  const email = invite ? invite.email : typedEmail;

  const busy = step !== "form";
  const hasSiteKey = Boolean(env.turnstileSiteKey);
  const emailValid = /^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(email.trim());
  const canSubmit =
    !busy && fullName.trim().length >= 2 && emailValid && Boolean(resume) && consent && (!hasSiteKey || Boolean(captchaToken));

  async function ensureSession(): Promise<void> {
    const supabase = getSupabaseBrowser();
    const { data } = await supabase.auth.getSession();
    if (data.session) return;
    const options = captchaToken ? { captchaToken } : undefined;
    const { error: signInError } = await supabase.auth.signInAnonymously(options ? { options } : undefined);
    if (signInError) {
      setCaptchaToken(null);
      turnstileRef.current?.reset();
      throw new Error("We couldn't start your session. Please tick the check box again and retry.");
    }
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!canSubmit || !resume) return;
    setFormError(null);
    try {
      setStep("signing_in");
      await ensureSession();

      setStep("reading_resume");
      const doc = await documentsApi.uploadResume(resume);
      if (doc.parsing_status !== "parsed") {
        throw new Error("We couldn't read your resume. Please upload a PDF or Word file with selectable text.");
      }

      setStep("registering");
      const started = await b2bApi.start(token, {
        full_name: fullName.trim(),
        email: email.trim(),
        phone: phone.trim() || null,
        consent: true,
        resume_document_id: doc.id,
        invite_token: invite ? inviteToken : null,
      });

      setStep("preparing");
      await interviewsApi.plan(started.interview_id);
      router.push(`/interview/${started.interview_id}/live`);
    } catch (err) {
      if (err instanceof ApiError && err.code === "CANDIDATE_ALREADY_TAKEN") {
        setAlreadyTaken(true);
      } else {
        setFormError(errorMessage(err));
      }
      setStep("form");
    }
  }

  if (loading) {
    return (
      <CandidateShell>
        {slow && <WakingNotice />}
        <Skeleton className="mt-4 h-10 w-2/3" />
        <Skeleton className="mt-6 h-72 w-full" />
      </CandidateShell>
    );
  }
  if (error || !screening) {
    return (
      <CandidateShell>
        {error instanceof ApiError && error.status === 404 ? (
          <Notice tone="error" title="This link isn't valid">
            Check the link you received from the recruiter, or ask them to send it again.
          </Notice>
        ) : (
          <LoadError error={error ?? new Error("Couldn't load this page.")} onRetry={reload} />
        )}
      </CandidateShell>
    );
  }

  return (
    <CandidateShell>
      <p className="text-sm font-medium text-slate">{screening.org_name}</p>
      <h1 className="mt-1 text-3xl font-semibold tracking-tight sm:text-4xl">{screening.title}</h1>

      <div className="mt-5 flex flex-wrap gap-x-6 gap-y-2 text-sm text-slate">
        <span className="inline-flex items-center gap-1.5">
          <Briefcase className="size-4" /> {screening.job_role}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <Clock className="size-4" /> {screening.duration_minutes} minutes
        </span>
        <span className="inline-flex items-center gap-1.5">
          <Mic className="size-4" /> Voice interview, in your browser
        </span>
      </div>
      {invite?.expires_at && !invite.expired && (
        <p className="mt-3 text-sm font-medium text-wait">
          Please complete by{" "}
          {new Date(invite.expires_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}
        </p>
      )}

      {alreadyTaken ? (
        <Notice tone="success" title="You've already completed this interview" className="mt-8">
          Thank you. Your responses were sent to {screening.org_name}, and the recruiter will contact you about next
          steps.
        </Notice>
      ) : !screening.is_open ? (
        <Notice tone="warning" title="This interview isn't accepting candidates" className="mt-8">
          {screening.closed_reason ?? "Please contact the recruiter."}
        </Notice>
      ) : invite?.expired ? (
        <Notice tone="warning" title="The deadline for this interview has passed" className="mt-8">
          Please contact the recruiter at {screening.org_name} if you&apos;d still like to take it.
        </Notice>
      ) : (
        <>
          <div className="mt-8 rounded-xl border border-line bg-surface p-6">
            <h2 className="font-semibold">How this round works</h2>
            <ul className="mt-3 space-y-2 text-[15px] text-ink/85">
              {[
                "An AI interviewer asks questions about this role and your resume, one at a time, out loud.",
                "Answer by speaking, as you would in a real interview. You can type an answer if your microphone fails.",
                "You get one attempt. Find a quiet place and allow microphone access when your browser asks.",
                `Your answers are scored on the same rubric for every candidate and shared with ${screening.org_name}. Accent, appearance and speaking style are never scored.`,
              ].map((line) => (
                <li key={line} className="flex gap-2.5">
                  <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-go" />
                  <span>{line}</span>
                </li>
              ))}
            </ul>
          </div>

          <form onSubmit={handleSubmit} className="mt-6 space-y-5 rounded-xl border border-line bg-surface p-6" noValidate>
            <div className="grid gap-5 sm:grid-cols-2">
              <div className="space-y-1.5 sm:col-span-2">
                <Label htmlFor="full_name">Full name</Label>
                <Input
                  id="full_name"
                  autoComplete="name"
                  value={fullName}
                  onChange={(e) => setTypedName(e.target.value)}
                  disabled={busy}
                  maxLength={200}
                  required
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="email">Email</Label>
                <Input
                  id="email"
                  type="email"
                  autoComplete="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  disabled={busy}
                  readOnly={Boolean(invite)}
                  aria-invalid={email.length > 0 && !emailValid}
                  required
                />
                <FieldError message={email.length > 3 && !emailValid ? "Enter a valid email address." : undefined} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="phone">Phone (optional)</Label>
                <Input
                  id="phone"
                  type="tel"
                  autoComplete="tel"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  disabled={busy}
                  maxLength={32}
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <Label>Resume</Label>
              {resume ? (
                <div className="flex items-center justify-between rounded-md border border-line px-4 py-3 text-sm">
                  <span className="truncate">{resume.name}</span>
                  <Button type="button" variant="ghost" size="sm" onClick={() => setResume(null)} disabled={busy}>
                    Change
                  </Button>
                </div>
              ) : (
                <FileDrop label="Upload your resume" hint="PDF or Word, up to 5 MB" disabled={busy} onFile={setResume} />
              )}
            </div>

            <label className="flex cursor-pointer items-start gap-3 rounded-md border border-line p-4 text-sm">
              <input
                type="checkbox"
                className="mt-0.5 size-4"
                checked={consent}
                onChange={(e) => setConsent(e.target.checked)}
                disabled={busy}
              />
              <span>
                I agree that my resume, interview answers and the AI evaluation are shared with{" "}
                <strong>{screening.org_name}</strong> for this hiring process. The interview is transcribed but not
                recorded on video. See our{" "}
                <a href="/privacy" target="_blank" className="underline">
                  privacy policy
                </a>
                .
              </span>
            </label>

            {hasSiteKey && (
              <div className="space-y-1.5">
                <Turnstile
                  ref={turnstileRef}
                  onVerify={(t) => setCaptchaToken(t)}
                  onExpire={() => setCaptchaToken(null)}
                  onError={() => setCaptchaToken(null)}
                  onStatus={setTurnstileStatus}
                />
                {!captchaToken && (turnstileStatus === "ready" || turnstileStatus === "expired") && (
                  <p className="text-xs text-slate">Tick the box above to enable Start interview</p>
                )}
              </div>
            )}

            {formError && <Notice tone="error">{formError}</Notice>}

            <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
              <Button type="submit" size="lg" loading={busy} disabled={!canSubmit}>
                Start interview
              </Button>
              {busy && <p className="text-sm text-slate">{STEP_LABEL[step]}</p>}
            </div>
          </form>
        </>
      )}
    </CandidateShell>
  );
}
