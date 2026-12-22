import type { Metadata, Viewport } from "next";
import { Bricolage_Grotesque, IBM_Plex_Sans } from "next/font/google";
import Script from "next/script";
import { Toaster } from "sonner";

import { JsonLd } from "@/components/common/json-ld";
import { SITE_DESCRIPTION, SITE_NAME, SITE_URL } from "@/lib/site";

import "./globals.css";

const display = Bricolage_Grotesque({
  subsets: ["latin"],
  variable: "--font-bricolage",
  display: "swap",
});

const body = IBM_Plex_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-plex",
  display: "swap",
});

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: {
    default: "AI Mock Interview: free AI interview practice with voice feedback",
    template: "%s · AI Mock Interview",
  },
  description:
    "Practise a spoken AI mock interview for the exact job you're applying to. The AI interviewer asks questions from your resume and the job description, follows up on vague answers, and scores each answer with quotes from what you said. First 10-minute interview free, no sign-up.",
  applicationName: SITE_NAME,
  authors: [{ name: SITE_NAME, url: SITE_URL }],
  category: "education",
  keywords: [
    "AI mock interview",
    "AI interview practice",
    "mock interview online free",
    "mock interview practice",
    "interview preparation",
    "voice interview practice",
    "job interview practice India",
    "campus placement interview preparation",
    "interview feedback",
    "AI screening interview",
    "AI interviewer for hiring",
  ],
  openGraph: {
    type: "website",
    siteName: SITE_NAME,
    title: "AI Mock Interview: practise out loud, get scored on evidence",
    description:
      "A free 10-minute AI mock interview built from your resume and the job description. No sign-up needed.",
    url: "/",
    locale: "en_IN",
  },
  twitter: {
    card: "summary_large_image",
    title: "AI Mock Interview: practise out loud, get scored on evidence",
    description: "A free 10-minute AI mock interview built from your resume and the job description.",
  },
  robots: { index: true, follow: true, googleBot: { index: true, follow: true, "max-image-preview": "large", "max-snippet": -1 } },
  ...(process.env.NEXT_PUBLIC_GOOGLE_SITE_VERIFICATION
    ? { verification: { google: process.env.NEXT_PUBLIC_GOOGLE_SITE_VERIFICATION } }
    : {}),
};

export const viewport: Viewport = { themeColor: "#16213a", width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${display.variable} ${body.variable}`} suppressHydrationWarning>
      <body className="min-h-dvh" suppressHydrationWarning>
        <JsonLd
          data={[
            {
              "@context": "https://schema.org",
              "@type": "Organization",
              "@id": `${SITE_URL}/#organization`,
              name: SITE_NAME,
              url: SITE_URL,
              logo: `${SITE_URL}/apple-icon.png`,
              contactPoint: { "@type": "ContactPoint", contactType: "customer support", url: `${SITE_URL}/contact` },
            },
            {
              "@context": "https://schema.org",
              "@type": "WebSite",
              "@id": `${SITE_URL}/#website`,
              name: SITE_NAME,
              url: SITE_URL,
              description: SITE_DESCRIPTION,
              inLanguage: "en-IN",
              publisher: { "@id": `${SITE_URL}/#organization` },
            },
          ]}
        />
        <Script
          src="https://www.googletagmanager.com/gtag/js?id=G-VT5Z48EW7P"
          strategy="afterInteractive"
        />
        <Script id="google-analytics" strategy="afterInteractive">
          {`
            window.dataLayer = window.dataLayer || [];
            function gtag(){dataLayer.push(arguments);}
            gtag('js', new Date());
            // Keep the owner's own visits out of Analytics: admin pages, and any browser
            // where an admin has signed in (flag set by the app header).
            try {
              if (localStorage.getItem('ai_mock_internal') === '1' || /^\/(admin|hire\/admin)(\/|$)/.test(location.pathname)) {
                window['ga-disable-G-VT5Z48EW7P'] = true;
              }
            } catch (e) {}

            gtag('config', 'G-VT5Z48EW7P');
          `}
        </Script>
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-ink focus:px-4 focus:py-2 focus:text-white"
        >
          Skip to content
        </a>
        {children}
        <Toaster position="bottom-right" richColors closeButton toastOptions={{ duration: 6000 }} />
      </body>
    </html>
  );
}
