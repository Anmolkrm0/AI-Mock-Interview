"use client";

import { Plus, Users } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { LoadError, WakingNotice } from "@/components/common/states";
import { HireShell, creditsFor } from "@/components/hire/shell";
import { FileDrop } from "@/components/interview/file-drop";
import { Button } from "@/components/ui/button";
import { Badge, Notice, Skeleton } from "@/components/ui/feedback";
import { Input, Label, Textarea } from "@/components/ui/field";
import { useAsync } from "@/hooks/use-async";
import { ApiError, errorMessage } from "@/lib/api";
import { b2bApi } from "@/services/b2b";
import { documentsApi } from "@/services/interviews";
import type { B2BMe, Duration, RoleDetection, Rigor, ScreeningOut } from "@/types/api";

const DURATIONS: Duration[] = [10, 20, 30, 45];
const RIGORS: { value: Rigor; label: string }[] = [
  { value: "standard", label: "Standard" },
  { value: "target_bar", label: "Hiring bar" },
  { value: "stress_test", label: "Tough" },
];

const SELECT = "h-11 w-full rounded-md border border-line-strong bg-surface px-3";

function CreateScreening({ me, onCreated }: { me: B2BMe; onCreated: (s: ScreeningOut) => void }) {
  const [orgId, setOrgId] = useState(me.orgs[0]?.id ?? "");
  const [jdText, setJdText] = useState("");
  const [jdFile, setJdFile] = useState<File | null>(null);
  // Set once the job description has been read; the role comes from it, not from a fixed list.
  const [jd, setJd] = useState<{ id: string; roles: RoleDetection["roles"] } | null>(null);
  const [role, setRole] = useState("");
  const [title, setTitle] = useState("");
  const [duration, setDuration] = useState<Duration>(10);
  const [rigor, setRigor] = useState<Rigor>("standard");
  const [maxCandidates, setMaxCandidates] = useState("");
  const [busy, setBusy] = useState<"reading" | "creating" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const jdReady = Boolean(jdFile) || jdText.trim().length >= 80;
  const ready = orgId && jd && role.trim().length >= 2;

  function resetJd() {
    setJd(null);
    setRole("");
  }

  async function readJd() {
    if (!jdReady) return;
    setBusy("reading");
    setError(null);
    try {
      const doc = await documentsApi.uploadJobDescription(jdFile ? { file: jdFile } : { text: jdText.trim() });
      if (doc.parsing_status !== "parsed") throw new Error("We couldn't read that job description. Try pasting the text.");
      const detected = await documentsApi.detectRoles(doc.id);
      setJd({ id: doc.id, roles: detected.roles });
      setRole(detected.default_role ?? detected.roles[0]?.title ?? "");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!ready || !jd) return;
    setBusy("creating");
    setError(null);
    try {
      const jobRole = role.trim();
      const created = await b2bApi.createScreening({
        org_id: orgId,
        title: title.trim() || `${jobRole}, first round`,
        job_role: jobRole,
        job_description_document_id: jd.id,
        duration_minutes: duration,
        evaluation_rigor: rigor,
        max_candidates: maxCandidates ? Number(maxCandidates) : null,
      });
      onCreated(created);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  return (
    <form onSubmit={submit} className="mt-6 space-y-5 rounded-xl border border-line bg-surface p-6">
      <h2 className="text-lg font-semibold">New screening link</h2>
      {me.orgs.length > 1 && (
        <div className="space-y-1.5">
          <Label htmlFor="org">Company</Label>
          <select id="org" className={SELECT} value={orgId} onChange={(e) => setOrgId(e.target.value)}>
            {me.orgs.map((o) => (
              <option key={o.id} value={o.id}>
                {o.name}
              </option>
            ))}
          </select>
        </div>
      )}

      <div className="space-y-1.5">
        <Label htmlFor="jd">1. Job description</Label>
        {jd ? (
          <div className="flex items-center justify-between rounded-md border border-line px-4 py-3 text-sm">
            <span className="truncate">{jdFile ? jdFile.name : "Pasted job description"} · read</span>
            <Button type="button" variant="ghost" size="sm" onClick={resetJd} disabled={busy !== null}>
              Change
            </Button>
          </div>
        ) : (
          <>
            {jdFile ? (
              <div className="flex items-center justify-between rounded-md border border-line px-4 py-3 text-sm">
                <span className="truncate">{jdFile.name}</span>
                <Button type="button" variant="ghost" size="sm" onClick={() => setJdFile(null)}>
                  Remove
                </Button>
              </div>
            ) : (
              <>
                <Textarea id="jd" placeholder="Paste the job description…" value={jdText} onChange={(e) => setJdText(e.target.value)} />
                <FileDrop label="…or upload it" hint="PDF or Word, up to 5 MB" onFile={setJdFile} />
              </>
            )}
            <Button type="button" variant="secondary" onClick={readJd} loading={busy === "reading"} disabled={!jdReady}>
              Read job description
            </Button>
            <p className="text-sm text-slate">We read the description and suggest the role to interview for.</p>
          </>
        )}
      </div>

      {jd && (
        <>
          <div className="space-y-2">
            <Label htmlFor="role">2. Role to interview for</Label>
            {jd.roles.length > 1 && (
              <div className="flex flex-wrap gap-2">
                {jd.roles.map((r) => (
                  <button
                    key={r.title}
                    type="button"
                    onClick={() => setRole(r.title)}
                    className={`rounded-full border px-3 py-1.5 text-sm ${role === r.title ? "border-ink bg-ink text-white" : "border-line-strong hover:border-ink"}`}
                  >
                    {r.title}
                  </button>
                ))}
              </div>
            )}
            <Input id="role" value={role} onChange={(e) => setRole(e.target.value)} maxLength={200} placeholder="Role from the job description" />
            <p className="text-sm text-slate">Pick a suggestion or edit it. The questions are built from this role and the job description.</p>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="title">Title shown to candidates (optional)</Label>
            <Input
              id="title"
              placeholder={role.trim() ? `${role.trim()}, first round` : ""}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              maxLength={200}
            />
          </div>

          <div className="grid gap-5 sm:grid-cols-3">
            <div className="space-y-1.5">
              <Label htmlFor="duration">Length</Label>
              <select id="duration" className={SELECT} value={duration} onChange={(e) => setDuration(Number(e.target.value) as Duration)}>
                {DURATIONS.map((d) => (
                  <option key={d} value={d}>
                    {d} minutes ({creditsFor(d)} credit{creditsFor(d) > 1 ? "s" : ""} per candidate)
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="rigor">Difficulty</Label>
              <select id="rigor" className={SELECT} value={rigor} onChange={(e) => setRigor(e.target.value as Rigor)}>
                {RIGORS.map((r) => (
                  <option key={r.value} value={r.value}>
                    {r.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="max">Candidate limit (optional)</Label>
              <Input id="max" type="number" min={1} max={10000} value={maxCandidates} onChange={(e) => setMaxCandidates(e.target.value)} />
            </div>
          </div>
        </>
      )}

      {error && <Notice tone="error">{error}</Notice>}
      {jd && (
        <Button type="submit" loading={busy === "creating"} disabled={!ready || busy !== null}>
          Create link
        </Button>
      )}
    </form>
  );
}

function CreateCompany({ email, onCreated }: { email: string; onCreated: () => void }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (name.trim().length < 2) return;
    setBusy(true);
    setError(null);
    try {
      await b2bApi.createOrg(name.trim());
      onCreated();
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="mt-8 max-w-xl space-y-4 rounded-xl border border-line bg-surface p-6">
      <div>
        <h2 className="text-lg font-semibold">Set up your company</h2>
        <p className="mt-1 text-sm text-slate">
          You&apos;re signed in as {email}. Create your company to start sending interview links. New companies get free
          trial credits to try it out.
        </p>
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="company">Company name</Label>
        <Input id="company" value={name} onChange={(e) => setName(e.target.value)} maxLength={200} placeholder="Your company" />
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      <Button type="submit" loading={busy} disabled={name.trim().length < 2}>
        Create company
      </Button>
    </form>
  );
}

export default function HirePage() {
  const router = useRouter();
  const me = useAsync(() => b2bApi.me(), []);
  const list = useAsync(() => b2bApi.listScreenings(), []);
  const [creating, setCreating] = useState(false);

  if (me.loading || list.loading) {
    return (
      <HireShell>
        {(me.slow || list.slow) && <WakingNotice />}
        <Skeleton className="h-10 w-1/2" />
        <Skeleton className="mt-6 h-48 w-full" />
      </HireShell>
    );
  }
  const err = me.error ?? list.error;
  if (err) {
    return (
      <HireShell>
        {err instanceof ApiError && err.status === 404 ? (
          <Notice title="Hiring links aren&apos;t available yet">This feature isn&apos;t switched on for this site.</Notice>
        ) : err instanceof ApiError && err.status === 403 ? (
          <Notice tone="warning" title="Verify your email first">
            Sign in with a verified work email to use hiring links.
          </Notice>
        ) : (
          <LoadError error={err} onRetry={() => { me.reload(); list.reload(); }} />
        )}
      </HireShell>
    );
  }
  const data = me.data!;
  const screenings = list.data ?? [];

  return (
    <HireShell>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">Hiring</h1>
          <p className="mt-1 text-slate">Share a link. Candidates take an AI first-round interview, and you review the results here.</p>
        </div>
        {data.orgs.length > 0 && !creating && (
          <Button onClick={() => setCreating(true)}>
            <Plus /> New screening link
          </Button>
        )}
      </div>

      {data.orgs.length === 0 ? (
        <CreateCompany email={data.email} onCreated={() => { try { sessionStorage.removeItem("ai_mock_is_hr"); } catch {} me.reload(); list.reload(); }} />
      ) : (
        <>
          <div className="mt-6 flex flex-wrap gap-3">
            {data.orgs.map((o) => (
              <div key={o.id} className="flex items-center gap-3 rounded-lg border border-line bg-surface px-4 py-2.5 text-sm">
                <span className="font-medium">{o.name}</span>
                <span className={o.balance <= 3 ? "font-medium text-signal" : "text-slate"}>{o.balance} credits left</span>
                <Link href={`/hire/billing?org=${o.id}`} className="font-medium underline underline-offset-4">
                  Add credits
                </Link>
              </div>
            ))}
          </div>

          {creating && (
            <CreateScreening me={data} onCreated={(s) => router.push(`/hire/${s.id}`)} />
          )}

          <div className="mt-8 overflow-hidden rounded-xl border border-line bg-surface">
            {screenings.length === 0 ? (
              <p className="p-6 text-slate">No screening links yet. Create one to get started.</p>
            ) : (
              <ul className="divide-y divide-line">
                {screenings.map((s) => (
                  <li key={s.id}>
                    <Link href={`/hire/${s.id}`} className="flex flex-wrap items-center justify-between gap-3 px-5 py-4 hover:bg-paper">
                      <div className="min-w-0">
                        <p className="font-medium">{s.title}</p>
                        <p className="text-sm text-slate">
                          {s.org_name} · {s.job_role} · {s.duration_minutes} min
                        </p>
                      </div>
                      <div className="flex items-center gap-3 text-sm">
                        <span className="inline-flex items-center gap-1 text-slate">
                          <Users className="size-4" /> {s.candidates_completed}/{s.candidates_total} done
                        </span>
                        <Badge tone={s.status === "open" ? "go" : "neutral"}>{s.status === "open" ? "Open" : "Closed"}</Badge>
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </>
      )}
    </HireShell>
  );
}
