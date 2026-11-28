"use client";

import { ArrowLeft, Check, Copy, Download } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { LoadError, WakingNotice } from "@/components/common/states";
import { InvitesPanel } from "@/components/hire/invites";
import { HireShell, creditsFor } from "@/components/hire/shell";
import { Button } from "@/components/ui/button";
import { Badge, Notice, Skeleton } from "@/components/ui/feedback";
import { useAsync } from "@/hooks/use-async";
import { errorMessage } from "@/lib/api";
import { b2bApi, screeningLink } from "@/services/b2b";
import type { CandidateDecision, CandidateRow } from "@/types/api";

const STATUS_LABEL: Record<string, string> = {
  created: "Not started",
  preparing: "Not started",
  ready: "Not started",
  connecting: "Starting",
  in_progress: "In progress",
  paused: "In progress",
  finalizing: "Scoring",
  evaluating: "Scoring",
  completed: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
  expired: "Expired",
};

const DECISION_TONE: Record<CandidateDecision, "neutral" | "go" | "signal"> = {
  pending: "neutral",
  shortlisted: "go",
  rejected: "signal",
};

function csvCell(v: unknown): string {
  const s = v === null || v === undefined ? "" : String(v);
  const safe = /^[=+\-@]/.test(s) ? `'${s}` : s;
  return `"${safe.replace(/"/g, '""')}"`;
}

function downloadCsv(name: string, rows: CandidateRow[]) {
  const header = ["Name", "Email", "Phone", "Status", "Score", "Rating", "Decision", "Note", "Completed at"];
  const lines = rows.map((r) =>
    [r.full_name, r.email, r.phone, STATUS_LABEL[r.interview_status ?? ""] ?? "", r.overall_score, r.overall_label, r.decision, r.hr_note, r.completed_at]
      .map(csvCell)
      .join(","),
  );
  const blob = new Blob([[header.join(","), ...lines].join("\n")], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${name.replace(/[^a-z0-9]+/gi, "-").toLowerCase()}-candidates.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

export default function ScreeningPage() {
  const { id } = useParams<{ id: string }>();
  const { data, error, loading, slow, reload } = useAsync(() => b2bApi.getScreening(id), [id]);
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);

  if (loading && !data) {
    return (
      <HireShell>
        {slow && <WakingNotice />}
        <Skeleton className="h-10 w-1/2" />
        <Skeleton className="mt-6 h-64 w-full" />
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

  const link = screeningLink(data.public_token);
  const sorted = [...data.candidates].sort((a, b) => (b.overall_score ?? -1) - (a.overall_score ?? -1));

  async function copy() {
    await navigator.clipboard.writeText(link);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }

  async function toggleOpen() {
    setBusy("status");
    try {
      await b2bApi.updateScreening(id, { status: data!.status === "open" ? "closed" : "open" });
      reload();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function decide(c: CandidateRow, decision: CandidateDecision) {
    setBusy(c.id);
    try {
      await b2bApi.updateCandidate(c.id, { decision });
      reload();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  return (
    <HireShell>
      <Link href="/hire" className="inline-flex items-center gap-1 text-sm text-slate hover:text-ink">
        <ArrowLeft className="size-4" /> All screenings
      </Link>
      <div className="mt-3 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">{data.title}</h1>
          <p className="mt-1 text-slate">
            {data.org_name} · {data.job_role} · {data.duration_minutes} min · {creditsFor(data.duration_minutes)} credit
            {creditsFor(data.duration_minutes) > 1 ? "s" : ""} per candidate
          </p>
        </div>
        <Badge tone={data.status === "open" ? "go" : "neutral"}>{data.status === "open" ? "Open" : "Closed"}</Badge>
      </div>

      <div className="mt-6 rounded-xl border border-line bg-surface p-5">
        <p className="text-sm font-medium">Candidate link</p>
        <div className="mt-2 flex flex-col gap-2 sm:flex-row">
          <code className="flex-1 truncate rounded-md border border-line bg-paper px-3 py-2.5 text-sm">{link}</code>
          <Button variant="secondary" onClick={copy}>
            {copied ? <Check /> : <Copy />} {copied ? "Copied" : "Copy link"}
          </Button>
          <Button variant="ghost" onClick={toggleOpen} loading={busy === "status"}>
            {data.status === "open" ? "Close link" : "Reopen link"}
          </Button>
        </div>
        <p className="mt-2 text-sm text-slate">
          Anyone with this link can apply. To track each person and send reminders, invite them below instead. Candidates don&apos;t need an account.
          {data.max_candidates ? ` Limit: ${data.max_candidates} candidates.` : ""}
        </p>
      </div>

      <InvitesPanel screeningId={id} open={data.status === "open"} />

      <div className="mt-8 flex items-center justify-between">
        <h2 className="text-lg font-semibold">
          Candidates <span className="text-slate">({data.candidates_completed} of {data.candidates_total} completed)</span>
        </h2>
        {sorted.length > 0 && (
          <Button variant="secondary" size="sm" onClick={() => downloadCsv(data.title, sorted)}>
            <Download /> Export CSV
          </Button>
        )}
      </div>

      {sorted.length === 0 ? (
        <Notice className="mt-4">No candidates yet. Share the link to get started.</Notice>
      ) : (
        <div className="mt-4 overflow-x-auto rounded-xl border border-line bg-surface">
          <table className="w-full min-w-[720px] text-sm">
            <thead className="border-b border-line text-left text-slate">
              <tr>
                <th className="px-4 py-3 font-medium">Candidate</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 font-medium">Score</th>
                <th className="px-4 py-3 font-medium">Decision</th>
                <th className="px-4 py-3" />
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {sorted.map((c) => (
                <tr key={c.id}>
                  <td className="px-4 py-3">
                    <p className="font-medium">{c.full_name}</p>
                    <p className="text-slate">{c.email}</p>
                  </td>
                  <td className="px-4 py-3">{STATUS_LABEL[c.interview_status ?? ""] ?? "—"}</td>
                  <td className="px-4 py-3">
                    {c.overall_score !== null ? (
                      <span>
                        <strong>{Math.round(c.overall_score)}</strong>
                        <span className="text-slate">/100 {c.overall_label ? `· ${c.overall_label}` : ""}</span>
                      </span>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="px-4 py-3">
                    <Badge tone={DECISION_TONE[c.decision]}>{c.decision.charAt(0).toUpperCase() + c.decision.slice(1)}</Badge>
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex justify-end gap-1">
                      {c.report_status === "completed" && (
                        <Link href={`/hire/candidates/${c.id}`} className="rounded-sm px-3 py-1.5 font-medium underline underline-offset-4">
                          View report
                        </Link>
                      )}
                      <Button size="sm" variant="ghost" disabled={busy === c.id} onClick={() => decide(c, c.decision === "shortlisted" ? "pending" : "shortlisted")}>
                        {c.decision === "shortlisted" ? "Undo" : "Shortlist"}
                      </Button>
                      <Button size="sm" variant="ghost" disabled={busy === c.id} onClick={() => decide(c, c.decision === "rejected" ? "pending" : "rejected")}>
                        {c.decision === "rejected" ? "Undo" : "Reject"}
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </HireShell>
  );
}
