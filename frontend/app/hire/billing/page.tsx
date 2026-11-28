"use client";

import { ArrowLeft, Check } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import Script from "next/script";
import { Suspense, useState } from "react";
import { toast } from "sonner";

import { LoadError, WakingNotice } from "@/components/common/states";
import { HireShell } from "@/components/hire/shell";
import { Button } from "@/components/ui/button";
import { Badge, Notice, Skeleton } from "@/components/ui/feedback";
import { Input, Label, Textarea } from "@/components/ui/field";
import { useAsync } from "@/hooks/use-async";
import { errorMessage } from "@/lib/api";
import { b2bApi } from "@/services/b2b";
import type { OrgDetail } from "@/types/api";

const inr = (n: number) => `₹${n.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;

function BillingDetails({ org, onSaved }: { org: OrgDetail; onSaved: () => void }) {
  const [legalName, setLegalName] = useState(org.legal_name ?? "");
  const [gstin, setGstin] = useState(org.gstin ?? "");
  const [address, setAddress] = useState(org.billing_address ?? "");
  const [email, setEmail] = useState(org.billing_email ?? "");
  const [busy, setBusy] = useState(false);
  const canEdit = org.role === "owner";

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await b2bApi.updateOrg(org.id, {
        legal_name: legalName.trim(),
        gstin: gstin.trim(),
        billing_address: address.trim(),
        billing_email: email.trim(),
      });
      toast.success("Billing details saved");
      onSaved();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save} className="space-y-4 rounded-xl border border-line bg-surface p-6">
      <div>
        <h2 className="text-lg font-semibold">Billing details</h2>
        <p className="mt-1 text-sm text-slate">Printed on your invoices. Add your GSTIN to claim input tax credit.</p>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor="legal">Legal name</Label>
          <Input id="legal" value={legalName} onChange={(e) => setLegalName(e.target.value)} disabled={!canEdit} placeholder={org.name} maxLength={200} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="gstin">GSTIN (optional)</Label>
          <Input id="gstin" value={gstin} onChange={(e) => setGstin(e.target.value.toUpperCase())} disabled={!canEdit} maxLength={15} placeholder="22AAAAA0000A1Z5" />
        </div>
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="addr">Billing address</Label>
        <Textarea id="addr" className="min-h-20" value={address} onChange={(e) => setAddress(e.target.value)} disabled={!canEdit} maxLength={1000} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="bemail">Billing email</Label>
        <Input id="bemail" type="email" value={email} onChange={(e) => setEmail(e.target.value)} disabled={!canEdit} />
      </div>
      {canEdit ? (
        <Button type="submit" variant="secondary" loading={busy}>
          Save details
        </Button>
      ) : (
        <p className="text-sm text-slate">Only the company owner can change billing details.</p>
      )}
    </form>
  );
}

function BillingContent() {
  const params = useSearchParams();
  const me = useAsync(() => b2bApi.me(), []);
  const orgId = params.get("org") ?? me.data?.orgs[0]?.id ?? null;
  const org = useAsync(() => (orgId ? b2bApi.org(orgId) : Promise.resolve(null)), [orgId]);
  const packs = useAsync(() => b2bApi.packages(), []);
  const orders = useAsync(() => (orgId ? b2bApi.orders(orgId) : Promise.resolve([])), [orgId]);
  const [buying, setBuying] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loading = me.loading || org.loading || packs.loading;
  if (loading && !org.data) {
    return (
      <>
        {(me.slow || org.slow) && <WakingNotice />}
        <Skeleton className="h-10 w-1/2" />
        <Skeleton className="mt-6 h-64 w-full" />
      </>
    );
  }
  const loadError = me.error ?? org.error ?? packs.error;
  if (loadError) return <LoadError error={loadError} onRetry={() => { me.reload(); org.reload(); packs.reload(); }} />;
  if (!org.data) {
    return (
      <Notice title="No company yet">
        <Link href="/hire">Set up your company</Link> first.
      </Notice>
    );
  }
  const o = org.data;

  async function buy(code: string) {
    setError(null);
    setBuying(code);
    try {
      const res = await b2bApi.createOrder(o.id, code);
      // @ts-expect-error Cashfree SDK global
      if (typeof window.Cashfree === "undefined") throw new Error("The payment window is still loading. Try again in a few seconds.");
      // @ts-expect-error Cashfree SDK global
      const cashfree = window.Cashfree({ mode: res.mode === "production" ? "production" : "sandbox" });
      cashfree.checkout({ paymentSessionId: res.payment_session_id, redirectTarget: "_self" });
    } catch (err) {
      setError(errorMessage(err));
      setBuying(null);
    }
  }

  return (
    <>
      <Script src="https://sdk.cashfree.com/js/v3/cashfree.js" strategy="lazyOnload" />
      <Link href="/hire" className="inline-flex items-center gap-1 text-sm text-slate hover:text-ink">
        <ArrowLeft className="size-4" /> Hiring
      </Link>
      <div className="mt-3 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">Credits for {o.name}</h1>
          <p className="mt-1 text-slate">One credit covers one 10-minute candidate interview.</p>
        </div>
        <div className="rounded-lg border border-line bg-surface px-5 py-3 text-right">
          <p className="text-sm text-slate">Balance</p>
          <p className="text-2xl font-semibold tabular-nums">{o.balance}</p>
        </div>
      </div>

      {(me.data?.orgs.length ?? 0) > 1 && (
        <div className="mt-4 flex flex-wrap gap-2 text-sm">
          {me.data!.orgs.map((x) => (
            <Link key={x.id} href={`/hire/billing?org=${x.id}`} className={`rounded-full border px-3 py-1 ${x.id === o.id ? "border-ink bg-ink text-white" : "border-line-strong"}`}>
              {x.name}
            </Link>
          ))}
        </div>
      )}

      {!o.payments_enabled && (
        <Notice className="mt-6" tone="warning" title="Online payment isn't switched on yet">
          <Link href="/contact">Contact us</Link> and we&apos;ll add credits to your company.
        </Notice>
      )}

      <div className="mt-6 grid gap-4 md:grid-cols-3">
        {(packs.data ?? []).map((p) => (
          <div key={p.code} className={`flex flex-col rounded-xl border bg-surface p-6 ${p.popular ? "border-ink" : "border-line"}`}>
            <div className="flex items-center justify-between">
              <h2 className="font-semibold">{p.name}</h2>
              {p.popular && <Badge tone="ink">Popular</Badge>}
            </div>
            <p className="mt-3 text-3xl font-semibold">{inr(p.price_inr)}</p>
            <p className="mt-1 text-sm text-slate">{p.description}</p>
            <ul className="mt-4 flex-1 space-y-1.5 text-sm">
              <li className="flex gap-2"><Check className="mt-0.5 size-4 text-go" /> {p.credits} candidate interviews (10 min)</li>
              <li className="flex gap-2"><Check className="mt-0.5 size-4 text-go" /> Credits don&apos;t expire</li>
              <li className="flex gap-2"><Check className="mt-0.5 size-4 text-go" /> Invoice with GST details</li>
            </ul>
            <Button className="mt-5" variant={p.popular ? "primary" : "secondary"} onClick={() => buy(p.code)} loading={buying === p.code} disabled={!o.payments_enabled || buying !== null}>
              Buy {p.credits} credits
            </Button>
          </div>
        ))}
      </div>
      <p className="mt-3 text-sm text-slate">Prices include all taxes. Paid securely with Cashfree (UPI, cards, net banking).</p>
      {error && <Notice className="mt-4" tone="error">{error}</Notice>}

      <div className="mt-10 grid gap-6 lg:grid-cols-2">
        <BillingDetails key={o.id} org={o} onSaved={org.reload} />
        <div className="rounded-xl border border-line bg-surface p-6">
          <h2 className="text-lg font-semibold">Payments and invoices</h2>
          {(orders.data ?? []).filter((x) => x.status === "paid").length === 0 ? (
            <p className="mt-3 text-sm text-slate">No payments yet.</p>
          ) : (
            <ul className="mt-3 divide-y divide-line text-sm">
              {orders.data!.filter((x) => x.status === "paid").map((x) => (
                <li key={x.order_id} className="flex items-center justify-between gap-3 py-3">
                  <div>
                    <p className="font-medium">{x.credits} credits · {inr(x.amount_inr)}</p>
                    <p className="text-slate">{x.paid_at ? new Date(x.paid_at).toLocaleDateString("en-IN", { dateStyle: "medium" }) : ""} · {x.invoice_number}</p>
                  </div>
                  <Link href={`/hire/invoice?org=${o.id}&order=${x.order_id}`} className="font-medium underline underline-offset-4">
                    Invoice
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </>
  );
}

export default function HireBillingPage() {
  return (
    <HireShell>
      <Suspense fallback={<Skeleton className="h-64 w-full" />}>
        <BillingContent />
      </Suspense>
    </HireShell>
  );
}
