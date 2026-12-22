/** Public site identity, used for canonical URLs, sitemaps and structured data. */
export const SITE_URL = (process.env.NEXT_PUBLIC_SITE_URL ?? "https://takeaiinterview.com").replace(/\/$/, "");
export const SITE_NAME = "AI Mock Interview";
export const SITE_DESCRIPTION =
  "AI mock interview practice for the exact job you're applying to. A voice AI interviewer asks questions from your resume and the job description, follows up on thin answers, and scores each answer with quotes from what you said.";
