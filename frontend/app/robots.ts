import type { MetadataRoute } from "next";

import { SITE_URL } from "@/lib/site";

const PRIVATE = [
  "/dashboard",
  "/interview/",
  "/settings",
  "/admin",
  "/auth/",
  "/forgot-password",
  "/reset-password",
  "/pricing/return",
  "/hire",
  "/apply/",
];

/** Search and AI answer engines that may read the public pages (they are listed so a blanket rule elsewhere never blocks them). */
const AI_CRAWLERS = [
  "GPTBot",
  "OAI-SearchBot",
  "ChatGPT-User",
  "PerplexityBot",
  "Perplexity-User",
  "ClaudeBot",
  "Claude-SearchBot",
  "Claude-User",
  "Google-Extended",
  "Applebot-Extended",
  "Bingbot",
];

/** Public marketing and policy pages are crawlable; private app pages are not. */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      { userAgent: "*", allow: "/", disallow: PRIVATE },
      { userAgent: AI_CRAWLERS, allow: "/", disallow: PRIVATE },
    ],
    sitemap: `${SITE_URL}/sitemap.xml`,
    host: SITE_URL,
  };
}
