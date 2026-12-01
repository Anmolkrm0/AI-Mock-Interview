"use client";

import { useState } from "react";
import { toast } from "sonner";

import { LoadError, WakingNotice } from "@/components/common/states";
import { HireShell } from "@/components/hire/shell";
import { Button } from "@/components/ui/button";
import { Badge, Notice, Skeleton } from "@/components/ui/feedback";
import { Input, Label } from "@/components/ui/field";
import { useAsync } from "@/hooks/use-async";
import { ApiError, errorMessage } from "@/lib/api";
import { b2bApi } from "@/services/b2b";
import type { OrgOut } from "@/types/api";

/** Tell the admin whether the HR member got their sign-up email, with the link to share by hand if not. */
function welcomeNotice(res: unknown, email: string) {
  const out = res as OrgOut | undefined;
  if (!out?.welcome_email) return;
  const link = out.welcome_link ?? "";
  const copy = { label: "Copy sign-up link", onClick: () => void navigator.clipboard.writeText(link) };
  if (out.welcome_email === "sent") {
    toast.success(`Sign-up link emailed to ${email}`);
  } else if (out.welcome_email === "not_configured") {
    toast.warning(`Email isn't set up yet, so nothing was sent to ${email}. Copy the sign-up link and send it yourself.`, { action: copy, duration: 20000 });
  } else {
    toast.error(`The email to ${email} failed. Copy the sign-up link and send it yourself.`, { action: copy, duration: 20000 });
  }
}

function OrgCard({ org, onChange }: { org: OrgOut; onChange: () => void }) {
  const [email, setEmail] = useState("");
  const [credits, setCredits] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(fn: () => Promise<unknown>, done: string): Promise<unknown> {
    setBusy(true);
    try {
      const res = await fn();
      if (done) toast.success(done);
      onChange();
      return res;
    } catch (err) {
      toast.error(errorMessage(err));
      throw err;
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rounded-xl border border-line bg-surface p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">{org.name}</h2>
          <p className="text-sm text-slate">
            Balance <strong className="text-ink">{org.balance}</strong> · granted {org.credits_granted} · used{" "}
            {org.credits_used} · {org.screenings} screenings · {org.candidates} candidates
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge tone={org.is_active ? "go" : "neutral"}>{org.is_active ? "Active" : "Paused"}</Badge>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => run(() => b2bApi.adminSetActive(org.id, !org.is_active), "Updated").catch(() => undefined)}>
            {org.is_active ? "Pause" : "Activate"}
          </Button>
        </div>
      </div>

      <div className="mt-5 grid gap-6 md:grid-cols-2">
        <div>
          <p className="text-sm font-medium">HR members</p>
          <ul className="mt-2 space-y-1 text-sm">
            {org.members.map((m) => (
              <li key={m.email} className="flex items-center justify-between gap-2">
                <span>
                  {m.email} <span className="text-slate">({m.role})</span>
                </span>
                <span className="flex gap-1">
                  <Button size="sm" variant="ghost" disabled={busy} onClick={() => run(() => b2bApi.adminResendWelcome(org.id, m.email), "").then((res) => welcomeNotice(res, m.email), () => undefined)}>
                    Resend invite
                  </Button>
                  <Button size="sm" variant="ghost" disabled={busy} onClick={() => run(() => b2bApi.adminRemoveMember(org.id, m.email), "Removed").catch(() => undefined)}>
                    Remove
                  </Button>
                </span>
              </li>
            ))}
          </ul>
          <div className="mt-3 flex gap-2">
            <Input placeholder="hr@company.com" value={email} onChange={(e) => setEmail(e.target.value)} />
            <Button
              variant="secondary"
              disabled={busy || !email.includes("@")}
              onClick={() => {
                const added = email.trim();
                run(() => b2bApi.adminAddMember(org.id, added), "Member added").then((res) => { setEmail(""); welcomeNotice(res, added.toLowerCase()); }, () => undefined);
              }}
            >
              Add
            </Button>
          </div>
        </div>
        <div>
          <p className="text-sm font-medium">Add or remove credits</p>
          <div className="mt-2 grid grid-cols-[110px,1fr] gap-2">
            <Input type="number" placeholder="50" value={credits} onChange={(e) => setCredits(e.target.value)} />
            <Input placeholder="Note, e.g. invoice #12" value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} />
          </div>
          <Button
            className="mt-2"
            variant="secondary"
            disabled={busy || !credits || Number(credits) === 0}
            onClick={() =>
              run(() => b2bApi.adminAddCredits(org.id, Number(credits), note.trim() || undefined), "Credits updated").then(() => {
                setCredits("");
                setNote("");
              }, () => undefined)
            }
          >
            Apply
          </Button>
          <p className="mt-2 text-xs text-slate">Use a negative number to remove credits.</p>
        </div>
      </div>
    </div>
  );
}

export default function HireAdminPage() {
  const { data, error, loading, slow, reload } = useAsync(() => b2bApi.adminOrgs(), []);
  const [name, setName] = useState("");
  const [owner, setOwner] = useState("");
  const [busy, setBusy] = useState(false);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const ownerEmail = owner.trim();
      const res = await b2bApi.adminCreateOrg(name.trim(), ownerEmail);
      setName("");
      setOwner("");
      toast.success("Company created");
      welcomeNotice(res, ownerEmail.toLowerCase());
      reload();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <HireShell>
      <h1 className="text-3xl font-semibold tracking-tight">Hiring companies</h1>
      <p className="mt-1 text-slate">Admin only. Create companies, add HR emails and grant credits.</p>

      {loading && !data ? (
        <>
          {slow && <WakingNotice />}
          <Skeleton className="mt-6 h-40 w-full" />
        </>
      ) : error ? (
        error instanceof ApiError && (error.status === 403 || error.status === 404) ? (
          <Notice className="mt-6" tone="warning">
            This page is for admins only, or hiring links are switched off.
          </Notice>
        ) : (
          <LoadError error={error} onRetry={reload} />
        )
      ) : (
        <>
          <form onSubmit={create} className="mt-6 grid gap-3 rounded-xl border border-line bg-surface p-6 sm:grid-cols-[1fr,1fr,auto] sm:items-end">
            <div className="space-y-1.5">
              <Label htmlFor="org-name">Company name</Label>
              <Input id="org-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={200} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="owner">Owner HR email</Label>
              <Input id="owner" type="email" value={owner} onChange={(e) => setOwner(e.target.value)} />
            </div>
            <Button type="submit" loading={busy} disabled={name.trim().length < 2 || !owner.includes("@")}>
              Create
            </Button>
          </form>
          <div className="mt-6 space-y-4">
            {(data ?? []).map((o) => (
              <OrgCard key={o.id} org={o} onChange={reload} />
            ))}
          </div>
        </>
      )}
    </HireShell>
  );
}
