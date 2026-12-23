import { ClipboardList, Mail, ScrollText, UserCheck } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { JsonLd } from "@/components/common/json-ld";
import { SiteFooter } from "@/components/common/site-footer";
import { SiteHeader } from "@/components/common/site-header";
import { Faq, faqSchema, type FaqItem } from "@/components/landing/faq";
import { buttonVariants } from "@/components/ui/button";
import { SITE_NAME, SITE_URL } from "@/lib/site";
import { cn } from "@/lib/utils";

export const metadata: Metadata = {
  title: "AI screening interviews for hiring teams and placement cells",
  description:
    "Run first-round interviews with an AI interviewer. Paste a job description, invite candidates by email, and review a scored report and transcript for each one. Free trial credits, GST invoices, UPI payments.",
  alternates: { canonical: "/for-employers" },
  openGraph: {
    title: "AI screening interviews for hiring teams",
    description:
      "Paste a job description, invite candidates, and review scored voice interviews with transcripts. A person makes every hiring decision.",
    url: "/for-employers",
  },
};

const steps = [
  {
    icon: ClipboardList,
    title: "Paste the job description",
    body: "The app reads the job description, detects the role and skills, and builds an interview for it. Choose 10 to 45 minutes and how hard the interviewer should push.",
  },
  {
    icon: Mail,
    title: "Invite your candidates",
    body: "Paste a list of names and emails, up to 200 at a time. Each candidate gets an email invite with a deadline, and automatic reminders if they haven't started.",
  },
  {
    icon: ScrollText,
    title: "Review the evidence",
    body: "Each candidate takes a spoken interview when it suits them. You get a score, the full transcript and the exact lines behind every score.",
  },
  {
    icon: UserCheck,
    title: "Decide and let them know",
    body: "Shortlist, save for later or reject from the report. The candidate can be emailed about your decision automatically.",
  },
];

const packs = [
  { name: "Team 25", credits: 25, price: 1999, per: 80 },
  { name: "Team 100", credits: 100, price: 6999, per: 70 },
  { name: "Team 300", credits: 300, price: 17999, per: 60 },
];

const faqs: FaqItem[] = [
  {
    q: "What is an AI screening interview?",
    a: "It is a first-round interview run by a voice AI interviewer. The candidate answers role-specific questions out loud from any browser, the interviewer follows up on vague answers, and your team receives a scored report with the full transcript.",
  },
  {
    q: "Does the AI decide who gets hired?",
    a: "No. The AI runs the interview and scores each answer with quoted evidence. A person on your team reviews the report and makes every decision to shortlist, save or reject.",
  },
  {
    q: "How much does it cost?",
    a: "New companies get 2 free interview credits to try it. After that, credit packs cost ₹1,999 for 25 credits, ₹6,999 for 100 credits or ₹17,999 for 300 credits. One credit covers 10 minutes of interview, so a 20-minute interview uses 2 credits. You can pay by UPI or card and download GST invoices.",
  },
  {
    q: "Is the scoring fair to candidates?",
    a: "Every answer is scored on the same rubric for correctness, reasoning and relevance. Accent, appearance and speaking style are never scored, and every score shows the candidate's own words so your team can check it.",
  },
  {
    q: "Can college placement cells use it?",
    a: "Yes. Placement cells can create a screening for a role, invite a whole batch by email, and review a scored report for each student before company interviews.",
  },
];

const serviceSchema = {
  "@context": "https://schema.org",
  "@type": "Service",
  name: `${SITE_NAME} for employers`,
  serviceType: "AI screening interviews",
  url: `${SITE_URL}/for-employers`,
  provider: { "@id": `${SITE_URL}/#organization` },
  areaServed: "IN",
  offers: packs.map((p) => ({
    "@type": "Offer",
    name: `${p.name} (${p.credits} interview credits)`,
    price: String(p.price),
    priceCurrency: "INR",
  })),
};

export default function ForEmployersPage() {
  return (
    <>
      <SiteHeader />
      <main id="main">
        <section className="mx-auto max-w-4xl px-5 pb-16 pt-8 sm:px-8 lg:pt-16">
          <p className="text-sm font-semibold uppercase tracking-wider text-slate">For hiring teams and placement cells</p>
          <h1 className="mt-3 text-[2.4rem] font-semibold sm:text-5xl">
            Let an AI interviewer run your first round.
          </h1>
          <p className="mt-6 max-w-2xl text-lg text-slate">
            Paste a job description, invite candidates by email, and review a spoken interview for each one, with a
            score, the transcript and the evidence behind every score. Your team makes every decision.
          </p>
          <div className="mt-8 flex flex-col gap-3 sm:flex-row sm:items-center">
            <Link href="/signup?next=/hire" className={cn(buttonVariants({ size: "lg" }), "w-full sm:w-auto")}>
              Start with 2 free credits
            </Link>
            <Link
              href="/contact"
              className={cn(buttonVariants({ variant: "secondary", size: "lg" }), "w-full sm:w-auto")}
            >
              Talk to us
            </Link>
            <Link
              href="/login?next=/hire"
              className="py-2 text-center text-sm font-medium text-ink underline underline-offset-4 hover:text-slate sm:ml-2 sm:text-left"
            >
              Sign in
            </Link>
          </div>
        </section>

        <section aria-labelledby="how-hire" className="border-y border-line bg-surface">
          <div className="mx-auto max-w-6xl px-5 py-20 sm:px-8">
            <h2 id="how-hire" className="text-3xl font-semibold sm:text-4xl">
              How AI screening works
            </h2>
            <ol className="mt-10 grid gap-x-10 gap-y-10 sm:grid-cols-2 lg:grid-cols-4">
              {steps.map(({ icon: Icon, title, body }, i) => (
                <li key={title}>
                  <Icon aria-hidden className="size-5 text-slate" />
                  <span className="mt-3 block font-display text-sm font-semibold text-slate">Step {i + 1}</span>
                  <h3 className="mt-1 text-xl font-semibold">{title}</h3>
                  <p className="mt-2 text-[15px] text-slate">{body}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section aria-labelledby="hire-pricing" className="mx-auto max-w-6xl px-5 py-20 sm:px-8">
          <h2 id="hire-pricing" className="text-3xl font-semibold sm:text-4xl">
            Pay per interview, no subscription
          </h2>
          <p className="mt-4 max-w-2xl text-slate">
            One credit covers 10 minutes of interview. Every purchase comes with a GST invoice, and you can pay by UPI or card.
          </p>
          <div className="mt-10 grid gap-6 sm:grid-cols-3">
            {packs.map((p) => (
              <div key={p.name} className="flex flex-col justify-between rounded-lg border border-line bg-surface p-6">
                <div>
                  <h3 className="font-display text-lg font-semibold">{p.name}</h3>
                  <p className="mt-3 text-4xl font-semibold">₹{p.price.toLocaleString("en-IN")}</p>
                  <p className="mt-2 text-sm text-slate">
                    {p.credits} credits · ₹{p.per} per credit
                  </p>
                </div>
                <Link
                  href="/signup?next=/hire/billing"
                  className={cn(buttonVariants({ variant: "secondary" }), "mt-6 w-full")}
                >
                  Buy {p.name}
                </Link>
              </div>
            ))}
          </div>
          <p className="mt-4 text-sm text-slate">
            Already have an account? Buy packs from Billing after you sign in.
          </p>
        </section>

        <Faq id="employer-faq" title="Questions from hiring teams" items={faqs} />
      </main>
      <SiteFooter />
      <JsonLd data={[serviceSchema, faqSchema(faqs)]} />
    </>
  );
}
