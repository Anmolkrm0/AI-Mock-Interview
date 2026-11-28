"use client";

import { CheckCircle2, Clock, XCircle } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { LoadError } from "@/components/common/states";
import { HireShell } from "@/components/hire/shell";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/feedback";
import { useAsync } from "@/hooks/use-async";
import { b2bApi } from "@/services/b2b";

function ReturnContent() {
  const params = useSearchParams();
  const orgId = params.get("org") ?? "";
  const orderId = params.get("order_id") ?? "";
  const { data, error, loading, reload } = useAsync(() => b2bApi.confirmOrder(orgId, orderId), [orgId, orderId]);

  if (loading) {
    return (
      <div className="text-center">
        <Skeleton className="mx-auto size-12 rounded-full" />
        <p className="mt-4 text-slate">Confirming your payment…</p>
      </div>
    );
  }
  if (error || !data) return <LoadError error={error ?? new Error("Couldn't confirm the payment.")} onRetry={reload} />;

  const billing = `/hire/billing?org=${orgId}`;
  if (data.status === "paid") {
    return (
      <div className="text-center">
        <CheckCircle2 className="mx-auto size-12 text-go" />
        <h1 className="mt-4 text-2xl font-semibold">Payment received</h1>
        <p className="mt-2 text-slate">{data.credits} credits were added to your company.</p>
        <div className="mt-6 flex justify-center gap-3">
          <Link href="/hire" className={buttonVariants()}>Go to hiring</Link>
          <Link href={`/hire/invoice?org=${orgId}&order=${orderId}`} className={buttonVariants({ variant: "secondary" })}>View invoice</Link>
        </div>
      </div>
    );
  }
  if (data.status === "created") {
    return (
      <div className="text-center">
        <Clock className="mx-auto size-12 text-wait" />
        <h1 className="mt-4 text-2xl font-semibold">Payment is still processing</h1>
        <p className="mt-2 text-slate">This can take a minute. Credits are added automatically once it completes.</p>
        <button type="button" onClick={reload} className={`${buttonVariants({ variant: "secondary" })} mt-6`}>Check again</button>
      </div>
    );
  }
  return (
    <div className="text-center">
      <XCircle className="mx-auto size-12 text-signal" />
      <h1 className="mt-4 text-2xl font-semibold">Payment didn&apos;t go through</h1>
      <p className="mt-2 text-slate">No money was taken. You can try again.</p>
      <Link href={billing} className={`${buttonVariants()} mt-6`}>Back to credits</Link>
    </div>
  );
}

export default function HireBillingReturnPage() {
  return (
    <HireShell>
      <div className="mx-auto max-w-lg py-10">
        <Suspense fallback={<Skeleton className="h-40 w-full" />}>
          <ReturnContent />
        </Suspense>
      </div>
    </HireShell>
  );
}
