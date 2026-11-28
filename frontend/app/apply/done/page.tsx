import { CheckCircle2 } from "lucide-react";

import { Wordmark } from "@/components/common/site-header-client";

export const metadata = { title: "Interview submitted", robots: { index: false } };

export default function ApplyDonePage() {
  return (
    <div className="flex min-h-screen flex-col bg-paper">
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex h-16 max-w-3xl items-center px-5 sm:px-8">
          <Wordmark href="#" />
        </div>
      </header>
      <main id="main" className="flex flex-1 items-center py-16">
        <div className="mx-auto max-w-lg px-5 text-center sm:px-8">
          <CheckCircle2 className="mx-auto size-12 text-go" aria-hidden />
          <h1 className="mt-5 text-3xl font-semibold tracking-tight">Thank you, your interview is submitted</h1>
          <p className="mt-3 text-slate">
            Your answers have been saved and sent to the hiring team. They will review them and contact you about the
            next steps. You can close this page now.
          </p>
        </div>
      </main>
    </div>
  );
}
