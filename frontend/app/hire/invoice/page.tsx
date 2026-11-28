"use client";

import { Printer } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { LoadError } from "@/components/common/states";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/feedback";
import { useAsync } from "@/hooks/use-async";
import { b2bApi } from "@/services/b2b";

const inr = (n: number) => `₹${n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

function InvoiceContent() {
  const params = useSearchParams();
  const orgId = params.get("org") ?? "";
  const orderId = params.get("order") ?? "";
  const { data: inv, error, loading, reload } = useAsync(() => b2bApi.invoice(orgId, orderId), [orgId, orderId]);

  if (loading) return <Skeleton className="h-96 w-full" />;
  if (error || !inv) return <LoadError error={error ?? new Error("Invoice not found")} onRetry={reload} />;

  const title = inv.gst_registered ? "Tax invoice" : "Invoice";
  return (
    <>
      <div className="mb-4 flex justify-end print:hidden">
        <Button variant="secondary" onClick={() => window.print()}>
          <Printer /> Print or save as PDF
        </Button>
      </div>
      <article className="rounded-xl border border-line bg-white p-8 text-[14px] text-black print:border-0 print:p-0">
        <div className="flex flex-wrap items-start justify-between gap-6">
          <div>
            <h1 className="text-2xl font-semibold">{title}</h1>
            <p className="mt-1 text-sm text-neutral-600">No. {inv.invoice_number}</p>
            <p className="text-sm text-neutral-600">Date {new Date(inv.paid_at).toLocaleDateString("en-IN", { dateStyle: "long" })}</p>
          </div>
          <div className="text-right">
            <p className="font-semibold">{inv.seller_name}</p>
            {inv.seller_address && <p className="whitespace-pre-line text-sm text-neutral-600">{inv.seller_address}</p>}
            {inv.seller_gstin && <p className="text-sm">GSTIN {inv.seller_gstin}</p>}
          </div>
        </div>

        <div className="mt-8">
          <p className="text-xs font-semibold uppercase tracking-wide text-neutral-500">Billed to</p>
          <p className="mt-1 font-semibold">{inv.buyer_name}</p>
          {inv.buyer_address && <p className="whitespace-pre-line text-sm text-neutral-600">{inv.buyer_address}</p>}
          {inv.buyer_gstin && <p className="text-sm">GSTIN {inv.buyer_gstin}</p>}
          {inv.buyer_email && <p className="text-sm text-neutral-600">{inv.buyer_email}</p>}
        </div>

        <table className="mt-8 w-full border-collapse">
          <thead>
            <tr className="border-b border-neutral-300 text-left text-xs uppercase tracking-wide text-neutral-500">
              <th className="py-2 font-semibold">Description</th>
              {inv.gst_registered && <th className="py-2 font-semibold">SAC</th>}
              <th className="py-2 text-right font-semibold">Qty</th>
              <th className="py-2 text-right font-semibold">Amount</th>
            </tr>
          </thead>
          <tbody>
            <tr className="border-b border-neutral-200">
              <td className="py-3">{inv.description}</td>
              {inv.gst_registered && <td className="py-3">998439</td>}
              <td className="py-3 text-right">1</td>
              <td className="py-3 text-right tabular-nums">{inr(inv.taxable_inr)}</td>
            </tr>
          </tbody>
        </table>

        <div className="ml-auto mt-4 w-full max-w-xs space-y-1 tabular-nums">
          {inv.gst_registered && (
            <div className="flex justify-between"><span>Taxable value</span><span>{inr(inv.taxable_inr)}</span></div>
          )}
          {inv.tax_lines.map((t) => (
            <div key={t.label} className="flex justify-between"><span>{t.label}</span><span>{inr(t.amount_inr)}</span></div>
          ))}
          <div className="flex justify-between border-t border-neutral-300 pt-2 font-semibold"><span>Total paid</span><span>{inr(inv.total_inr)}</span></div>
        </div>

        <p className="mt-10 text-xs text-neutral-500">
          Paid online via Cashfree, order {inv.order_id}.{" "}
          {inv.gst_registered ? "This is a computer-generated invoice and needs no signature." : "The seller is not registered under GST, so no GST is charged."}
        </p>
      </article>
    </>
  );
}

export default function InvoicePage() {
  return (
    <div className="min-h-screen bg-paper py-10 print:bg-white print:py-0">
      <div className="mx-auto max-w-3xl px-5">
        <Suspense fallback={<Skeleton className="h-96 w-full" />}>
          <InvoiceContent />
        </Suspense>
      </div>
    </div>
  );
}
