"use client";

import { Mail } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { errorMessage } from "@/lib/api";
import { b2bApi } from "@/services/b2b";
import type { CandidateDecision, CandidateRow } from "@/types/api";

export const DECISION_LABEL: Record<CandidateDecision, string> = {
  pending: "Pending",
  shortlisted: "Shortlisted",
  rejected: "Rejected",
  saved: "Saved for future",
};

export const DECISION_TONE: Record<CandidateDecision, "neutral" | "go" | "signal" | "wait"> = {
  pending: "neutral",
  shortlisted: "go",
  rejected: "signal",
  saved: "wait",
};

const ACTIONS: { decision: Exclude<CandidateDecision, "pending">; label: string; verb: string }[] = [
  { decision: "shortlisted", label: "Shortlist", verb: "shortlist" },
  { decision: "saved", label: "Save for future", verb: "save for future roles" },
  { decision: "rejected", label: "Reject", verb: "reject" },
];

const EMAIL_WHAT: Record<Exclude<CandidateDecision, "pending">, string> = {
  shortlisted: "that they're shortlisted and the team will be in touch",
  saved: "that their profile is saved for future roles",
  rejected: "a polite note that you won't move forward",
};

function reportEmail(row: CandidateRow, name: string) {
  switch (row.decision_email) {
    case "sent":
      toast.success(`Saved, and ${name} was emailed.`);
      break;
    case "already_sent":
      toast.success(`Saved. ${name} already got this email earlier, so it wasn't sent again.`);
      break;
    case "not_configured":
      toast.warning("Saved, but email isn't set up, so the candidate wasn't emailed.");
      break;
    case "failed":
      toast.error(`Saved, but the email to ${name} failed. Try again in a minute.`);
      break;
    default:
      toast.success("Saved");
  }
}

/** Shortlist / Save for future / Reject, with an optional email to the candidate. */
export function DecisionControls({
  candidate,
  onChange,
  compact = false,
}: {
  candidate: CandidateRow;
  onChange: () => void;
  compact?: boolean;
}) {
  const [pending, setPending] = useState<Exclude<CandidateDecision, "pending"> | null>(null);
  const [notify, setNotify] = useState(true);
  const [busy, setBusy] = useState(false);
  const firstName = candidate.full_name.split(" ")[0] || candidate.full_name;

  async function apply(decision: CandidateDecision, sendEmail: boolean) {
    setBusy(true);
    try {
      const row = await b2bApi.updateCandidate(candidate.id, { decision, notify: sendEmail });
      reportEmail(row, firstName);
      setPending(null);
      onChange();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  if (pending) {
    const action = ACTIONS.find((a) => a.decision === pending)!;
    const alreadyEmailed = candidate.decision_emailed === pending;
    return (
      <div className={`rounded-lg border border-line bg-paper p-3 text-sm ${compact ? "min-w-[260px] text-left" : "max-w-md"}`}>
        <p className="font-medium">
          {action.label === "Save for future" ? "Save" : action.label} {candidate.full_name}
          {action.label === "Save for future" ? " for future roles" : ""}?
        </p>
        {alreadyEmailed ? (
          <p className="mt-2 text-slate">They were already emailed about this, so no email will be sent.</p>
        ) : (
          <label className="mt-2 flex cursor-pointer items-start gap-2">
            <input type="checkbox" className="mt-0.5 size-4" checked={notify} onChange={(e) => setNotify(e.target.checked)} disabled={busy} />
            <span>
              Email {firstName} at <span className="break-all">{candidate.email}</span> {EMAIL_WHAT[pending]}
            </span>
          </label>
        )}
        <div className="mt-3 flex flex-wrap gap-2">
          <Button size="sm" loading={busy} onClick={() => apply(pending, notify && !alreadyEmailed)}>
            {notify && !alreadyEmailed ? <Mail /> : null}
            {notify && !alreadyEmailed ? "Confirm and email" : "Confirm"}
          </Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => setPending(null)}>
            Cancel
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className={`flex flex-wrap gap-1 ${compact ? "justify-end" : "gap-2"}`}>
      {ACTIONS.map((a) =>
        candidate.decision === a.decision ? (
          <Button key={a.decision} size="sm" variant={compact ? "ghost" : "secondary"} disabled={busy} onClick={() => apply("pending", false)}>
            {compact ? "Undo" : `Undo: ${DECISION_LABEL[a.decision]}`}
          </Button>
        ) : (
          <Button
            key={a.decision}
            size="sm"
            variant={compact ? "ghost" : "secondary"}
            disabled={busy}
            onClick={() => {
              setNotify(true);
              setPending(a.decision);
            }}
          >
            {a.label}
          </Button>
        ),
      )}
    </div>
  );
}
