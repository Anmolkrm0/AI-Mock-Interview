"use client";

import { Check, Copy, Mail, Send, Trash2, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Badge, Notice } from "@/components/ui/feedback";
import { Input, Label, Textarea } from "@/components/ui/field";
import { useAsync } from "@/hooks/use-async";
import { errorMessage } from "@/lib/api";
import { b2bApi } from "@/services/b2b";
import type { InviteStatus, ScreeningInvite } from "@/types/api";

const EMAIL = /[^\s,;<>"']+@[^\s,;<>"']+\.[^\s,;<>"']{2,}/;

/** Parse "Name, email" lines, CSV rows or bare emails into people to invite. */
export function parsePeople(text: string): { people: { full_name: string; email: string }[]; bad: string[] } {
  const people: { full_name: string; email: string }[] = [];
  const bad: string[] = [];
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    const match = line.match(EMAIL);
    if (!match) {
      if (!/^(name|full name)\s*[,;\t]/i.test(line)) bad.push(line);
      continue;
    }
    const email = (match[0] ?? "").toLowerCase();
    let name = line.replace(match[0], "").replace(/[<>"]/g, "").replace(/[,;\t]+/g, " ").trim();
    if (!name) name = (email.split("@")[0] ?? email).replace(/[._-]+/g, " ");
    people.push({ full_name: name.slice(0, 200), email });
  }
  return { people, bad };
}

const STATUS: Record<InviteStatus, { label: string; tone: "neutral" | "go" | "wait" | "signal" | "ink" }> = {
  invited: { label: "Invited", tone: "neutral" },
  opened: { label: "Opened link", tone: "wait" },
  started: { label: "In progress", tone: "wait" },
  completed: { label: "Completed", tone: "go" },
  expired: { label: "Deadline passed", tone: "signal" },
};

function emailLabel(inv: ScreeningInvite): string {
  switch (inv.email_status) {
    case "sent":
      return inv.reminders_sent > 0 ? `Emailed · ${inv.reminders_sent} reminder${inv.reminders_sent > 1 ? "s" : ""}` : "Emailed";
    case "pending":
      return "Sending…";
    case "failed":
      return "Email failed";
    default:
      return "Share link yourself";
  }
}

export function InvitesPanel({ screeningId, open }: { screeningId: string; open: boolean }) {
  const { data, reload } = useAsync(() => b2bApi.invites(screeningId), [screeningId]);
  const [text, setText] = useState("");
  const [deadline, setDeadline] = useState("");
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const parsed = parsePeople(text);
  const invites = data ?? [];
  const counts = invites.reduce<Record<string, number>>((acc, i) => ({ ...acc, [i.status]: (acc[i.status] ?? 0) + 1 }), {});

  async function send() {
    if (parsed.people.length === 0) return;
    setBusy(true);
    try {
      const expires = deadline ? new Date(`${deadline}T23:59:00`).toISOString() : null;
      const res = await b2bApi.createInvites(screeningId, parsed.people, expires);
      const skipped = res.skipped.length ? ` ${res.skipped.length} skipped (already invited or applied).` : "";
      toast.success(
        res.email_enabled
          ? `${res.created} invite${res.created === 1 ? "" : "s"} sending by email.${skipped}`
          : `${res.created} personal link${res.created === 1 ? "" : "s"} created. Copy and share them.${skipped}`,
      );
      setText("");
      setShowForm(false);
      reload();
      setTimeout(reload, 4000);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function copy(inv: ScreeningInvite) {
    await navigator.clipboard.writeText(inv.link);
    setCopied(inv.id);
    setTimeout(() => setCopied(null), 1500);
  }

  async function act(fn: () => Promise<unknown>, done: string) {
    try {
      await fn();
      toast.success(done);
      reload();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  function onFile(file: File | undefined) {
    if (!file) return;
    if (file.size > 1_000_000) {
      toast.error("That file is too large. Use a CSV under 1 MB.");
      return;
    }
    file.text().then((t) => setText((prev) => (prev ? `${prev}\n${t}` : t)));
    if (fileRef.current) fileRef.current.value = "";
  }

  return (
    <section className="mt-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">
          Invites{" "}
          {invites.length > 0 && (
            <span className="text-slate">
              ({invites.length} · {counts.completed ?? 0} completed · {(counts.invited ?? 0) + (counts.opened ?? 0)} waiting)
            </span>
          )}
        </h2>
        {open && !showForm && (
          <Button size="sm" onClick={() => setShowForm(true)}>
            <Mail /> Invite candidates
          </Button>
        )}
      </div>

      {showForm && (
        <div className="mt-4 space-y-4 rounded-xl border border-line bg-surface p-6">
          <div className="space-y-1.5">
            <Label htmlFor="people">Candidates, one per line</Label>
            <Textarea
              id="people"
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder={"Asha Rao, asha@example.com\nRavi Kumar, ravi@example.com"}
            />
            <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-slate">
              <span>
                {parsed.people.length} candidate{parsed.people.length === 1 ? "" : "s"} found
                {parsed.bad.length > 0 && <span className="text-signal"> · {parsed.bad.length} line{parsed.bad.length === 1 ? "" : "s"} without an email ignored</span>}
              </span>
              <button type="button" className="inline-flex items-center gap-1 font-medium text-ink underline underline-offset-4" onClick={() => fileRef.current?.click()}>
                <Upload className="size-4" /> Upload CSV
              </button>
              <input ref={fileRef} type="file" accept=".csv,text/csv,text/plain" className="hidden" onChange={(e) => onFile(e.target.files?.[0])} />
            </div>
          </div>
          <div className="max-w-xs space-y-1.5">
            <Label htmlFor="deadline">Deadline (optional)</Label>
            <Input id="deadline" type="date" value={deadline} min={new Date().toISOString().slice(0, 10)} onChange={(e) => setDeadline(e.target.value)} />
            <p className="text-xs text-slate">Links stop working after 11:59 pm on this day.</p>
          </div>
          <div className="flex gap-2">
            <Button onClick={send} loading={busy} disabled={parsed.people.length === 0}>
              <Send /> Send {parsed.people.length || ""} invite{parsed.people.length === 1 ? "" : "s"}
            </Button>
            <Button variant="ghost" onClick={() => setShowForm(false)} disabled={busy}>
              Cancel
            </Button>
          </div>
        </div>
      )}

      {invites.length === 0 ? (
        !showForm && (
          <Notice className="mt-4">
            Invite candidates by email to send each one a personal link, with automatic reminders and an optional deadline.
          </Notice>
        )
      ) : (
        <div className="mt-4 overflow-x-auto rounded-xl border border-line bg-surface">
          <table className="w-full min-w-[720px] text-sm">
            <thead className="border-b border-line text-left text-slate">
              <tr>
                <th className="px-4 py-3 font-medium">Candidate</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 font-medium">Email</th>
                <th className="px-4 py-3 font-medium">Deadline</th>
                <th className="px-4 py-3" />
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {invites.map((inv) => (
                <tr key={inv.id}>
                  <td className="px-4 py-3">
                    <p className="font-medium">{inv.full_name}</p>
                    <p className="text-slate">{inv.email}</p>
                  </td>
                  <td className="px-4 py-3">
                    <Badge tone={STATUS[inv.status].tone}>{STATUS[inv.status].label}</Badge>
                  </td>
                  <td className={`px-4 py-3 ${inv.email_status === "failed" ? "text-signal" : "text-slate"}`}>{emailLabel(inv)}</td>
                  <td className="px-4 py-3 text-slate">
                    {inv.expires_at ? new Date(inv.expires_at).toLocaleDateString("en-IN", { dateStyle: "medium" }) : "—"}
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex justify-end gap-1">
                      <Button size="sm" variant="ghost" onClick={() => copy(inv)} aria-label={`Copy ${inv.full_name}'s link`}>
                        {copied === inv.id ? <Check /> : <Copy />} Link
                      </Button>
                      {!inv.candidate_id && inv.status !== "expired" && (inv.email_status === "sent" || inv.email_status === "failed") && (
                        <Button size="sm" variant="ghost" onClick={() => act(() => b2bApi.resendInvite(inv.id), "Invite sent again")}>
                          Resend
                        </Button>
                      )}
                      {!inv.candidate_id && (
                        <Button size="sm" variant="ghost" aria-label={`Withdraw ${inv.full_name}'s invite`} onClick={() => act(() => b2bApi.revokeInvite(inv.id), "Invite withdrawn")}>
                          <Trash2 />
                        </Button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
