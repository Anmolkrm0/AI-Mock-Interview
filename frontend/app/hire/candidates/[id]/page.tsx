"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { LoadError, WakingNotice } from "@/components/common/states";
import { HireShell } from "@/components/hire/shell";
import { Button } from "@/components/ui/button";
import { Badge, Notice, Skeleton } from "@/components/ui/feedback";
import { Label, Textarea } from "@/components/ui/field";
import { useAsync } from "@/hooks/use-async";
import { errorMessage } from "@/lib/api";
import { b2bApi } from "@/services/b2b";
import type { CandidateDecision, ReportOut } from "@/types/api";

function Bar({ value }: { value: number }) {
  return (
    <div className="mt-1.5 h-2 rounded-full bg-line" aria-hidden>
      <div className="h-2 rounded-full bg-ink" style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
    </div>
  );
}

function List({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return (
    <div>
      <h3 className="font-semibold">{title}</h3>
      <ul className="mt-2 list-disc space-y-1 pl-5 text-[15px] text-ink/85">
        {items.map((s) => (
          <li key={s}>{s}</li>
        ))}
      </ul>
    </div>
  );
}

function ReportBody({ report }: { report: ReportOut }) {
  return (
    <div className="space-y-6">
      <div className="grid gap-6 rounded-xl border border-line bg-surface p-6 sm:grid-cols-[auto,1fr]">
        <div>
          <p className="text-sm text-slate">Overall</p>
          <p className="text-5xl font-semibold tabular-nums">
            {report.overall_score !== null ? Math.round(report.overall_score) : "—"}
            <span className="text-xl text-slate">/100</span>
          </p>
          {report.overall_label && <p className="mt-1 font-medium">{report.overall_label}</p>}
        </div>
        <div className="space-y-3">
          {report.summary && <p className="text-[15px] leading-relaxed">{report.summary}</p>}
          {report.evidence_sufficiency && report.evidence_sufficiency !== "sufficient" && (
            <Notice tone="warning">
              Evidence was {report.evidence_sufficiency}: the candidate gave short or few answers, so treat the score with
              care.
            </Notice>
          )}
        </div>
      </div>

      {report.competency_scores.length > 0 && (
        <div className="rounded-xl border border-line bg-surface p-6">
          <h2 className="text-lg font-semibold">Competencies</h2>
          <ul className="mt-4 space-y-4">
            {report.competency_scores.map((c) => (
              <li key={c.competency}>
                <div className="flex justify-between gap-4 text-sm">
                  <span className="font-medium">{c.competency}</span>
                  <span className="tabular-nums text-slate">{c.score !== null ? `${Math.round(c.score)}/100` : "Not assessed"}</span>
                </div>
                {c.score !== null && <Bar value={c.score} />}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="grid gap-6 rounded-xl border border-line bg-surface p-6 sm:grid-cols-2">
        <List title="Strengths" items={report.strengths} />
        <List title="Gaps" items={report.improvement_areas} />
      </div>

      <div className="rounded-xl border border-line bg-surface p-6">
        <h2 className="text-lg font-semibold">Answers</h2>
        <ol className="mt-4 space-y-6">
          {report.question_evaluations.map((q) => (
            <li key={q.question_id} className="border-t border-line pt-5 first:border-0 first:pt-0">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <p className="font-medium">
                  Q{q.sequence_number}. {q.question_text}
                </p>
                <Badge tone={q.score >= 4 ? "go" : q.score <= 2 ? "signal" : "wait"}>
                  {q.score}/5 · {q.rubric_label}
                </Badge>
              </div>
              <p className="mt-1 text-xs uppercase tracking-wide text-slate">{q.competency}</p>
              <blockquote className="mt-3 border-l-2 border-line-strong pl-4 text-[15px] text-ink/80">
                {q.answer_transcript || "No answer"}
              </blockquote>
              <p className="mt-3 text-[15px]">{q.rationale}</p>
              {q.gaps.length > 0 && <p className="mt-2 text-sm text-slate">Missing: {q.gaps.join("; ")}</p>}
            </li>
          ))}
          {report.unevaluated_questions.map((q) => (
            <li key={q.question_id} className="border-t border-line pt-5 text-slate">
              Q{q.sequence_number}. {q.question_text} — not scored ({q.reason})
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}

export default function CandidateReportPage() {
  const { id } = useParams<{ id: string }>();
  const { data, error, loading, slow, reload } = useAsync(() => b2bApi.candidate(id), [id]);
  const [note, setNote] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [showTranscript, setShowTranscript] = useState(false);

  if (loading && !data) {
    return (
      <HireShell>
        {slow && <WakingNotice />}
        <Skeleton className="h-10 w-1/2" />
        <Skeleton className="mt-6 h-96 w-full" />
      </HireShell>
    );
  }
  if (error || !data) {
    return (
      <HireShell>
        <LoadError error={error ?? new Error("Not found")} onRetry={reload} />
      </HireShell>
    );
  }
  const c = data.candidate;
  const noteValue = note ?? c.hr_note ?? "";

  async function save(patch: { decision?: CandidateDecision; hr_note?: string }) {
    setSaving(true);
    try {
      await b2bApi.updateCandidate(c.id, patch);
      toast.success("Saved");
      reload();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <HireShell>
      <Link href={`/hire/${data.screening_id}`} className="inline-flex items-center gap-1 text-sm text-slate hover:text-ink">
        <ArrowLeft className="size-4" /> {data.screening_title}
      </Link>
      <div className="mt-3 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">{c.full_name}</h1>
          <p className="mt-1 text-slate">
            {c.email}
            {c.phone ? ` · ${c.phone}` : ""} · {data.job_role}
          </p>
        </div>
        <div className="flex gap-2">
          <Button
            variant={c.decision === "shortlisted" ? "primary" : "secondary"}
            loading={saving}
            onClick={() => save({ decision: c.decision === "shortlisted" ? "pending" : "shortlisted" })}
          >
            {c.decision === "shortlisted" ? "Shortlisted" : "Shortlist"}
          </Button>
          <Button
            variant={c.decision === "rejected" ? "danger" : "secondary"}
            disabled={saving}
            onClick={() => save({ decision: c.decision === "rejected" ? "pending" : "rejected" })}
          >
            {c.decision === "rejected" ? "Rejected" : "Reject"}
          </Button>
        </div>
      </div>

      <div className="mt-6">
        {data.report && data.report.report_status === "completed" ? (
          <ReportBody report={data.report} />
        ) : (
          <Notice>The report isn&apos;t ready yet. Scoring usually finishes within a few minutes of the interview.</Notice>
        )}
      </div>

      <div className="mt-6 rounded-xl border border-line bg-surface p-6">
        <Label htmlFor="note">Private note</Label>
        <Textarea id="note" className="mt-2 min-h-24" maxLength={2000} value={noteValue} onChange={(e) => setNote(e.target.value)} />
        <Button className="mt-3" size="sm" variant="secondary" disabled={saving || note === null} onClick={() => save({ hr_note: noteValue })}>
          Save note
        </Button>
      </div>

      {data.transcript.length > 0 && (
        <div className="mt-6 rounded-xl border border-line bg-surface p-6">
          <button type="button" className="font-semibold underline-offset-4 hover:underline" onClick={() => setShowTranscript((v) => !v)}>
            {showTranscript ? "Hide" : "Show"} full transcript
          </button>
          {showTranscript && (
            <div className="mt-4 space-y-3 text-[15px]">
              {data.transcript.map((t, i) => (
                <p key={i}>
                  <span className="font-medium">{t.role === "candidate" ? c.full_name : "Interviewer"}:</span>{" "}
                  <span className="text-ink/85">{t.text}</span>
                </p>
              ))}
            </div>
          )}
        </div>
      )}
    </HireShell>
  );
}
