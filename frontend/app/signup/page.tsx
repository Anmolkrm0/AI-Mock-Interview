import type { Metadata } from "next";
import { Suspense } from "react";

import { SignUpForm } from "@/components/auth/auth-form";
import { AuthShell } from "@/components/auth/auth-shell";

export const metadata: Metadata = {
  title: "Create account",
  description: "Create a free account to save your AI mock interviews, transcripts and reports.",
  alternates: { canonical: "/signup" },
};

export default function SignupPage() {
  return (
    <AuthShell title="Create your account" subtitle="Your interviews, transcripts and reports are private to you.">
      <Suspense>
        <SignUpForm />
      </Suspense>
    </AuthShell>
  );
}
