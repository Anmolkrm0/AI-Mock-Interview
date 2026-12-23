import { z } from "zod";

export const PASSWORD_RULES = [
  {
    id: "length",
    label: "At least 8 characters",
    error: "Use at least 8 characters",
    test: (value: string) => value.length >= 8,
  },
  {
    id: "letter",
    label: "At least one letter",
    error: "Include at least one letter",
    test: (value: string) => /[A-Za-z]/.test(value),
  },
  {
    id: "number",
    label: "At least one number",
    error: "Include at least one number",
    test: (value: string) => /[0-9]/.test(value),
  },
] as const;

export const passwordSchema = z
  .string()
  .min(8, PASSWORD_RULES[0].error)
  .regex(/[A-Za-z]/, PASSWORD_RULES[1].error)
  .regex(/[0-9]/, PASSWORD_RULES[2].error);

const emailField = z.string().trim().min(1, "Enter your email").email("Enter a valid email address");

export const signInSchema = z.object({
  email: emailField,
  password: z.string().min(1, "Enter your password"),
});

export const signUpSchema = z
  .object({
    name: z.string().trim().min(1, "Enter your name").max(80, "Use 80 characters or fewer"),
    email: emailField,
    password: passwordSchema,
    confirm: z.string().min(1, "Confirm your password"),
  })
  .refine((v) => v.password === v.confirm, { path: ["confirm"], message: "Passwords don't match" });

export const forgotPasswordSchema = z.object({
  email: emailField,
});

export const resetPasswordSchema = z
  .object({
    password: passwordSchema,
    confirm: z.string().min(1, "Confirm your password"),
  })
  .refine((v) => v.password === v.confirm, { path: ["confirm"], message: "Passwords don't match" });

export const contactSchema = z.object({
  name: z.string().trim().min(1, "Enter your name").max(128, "Use 128 characters or fewer"),
  email: emailField.max(255, "Use 255 characters or fewer"),
  message: z.string().trim().min(1, "Enter a message").max(5000, "Use 5000 characters or fewer"),
});

export type SignInValues = z.infer<typeof signInSchema>;
export type SignUpValues = z.infer<typeof signUpSchema>;
export type ForgotPasswordValues = z.infer<typeof forgotPasswordSchema>;
export type ResetPasswordValues = z.infer<typeof resetPasswordSchema>;
export type ContactValues = z.infer<typeof contactSchema>;

export const MAX_UPLOAD_BYTES = 5 * 1024 * 1024;
export const ACCEPTED_DOCS = {
  ".pdf": "application/pdf",
  ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
} as const;

export function validateDocumentFile(file: File): string | null {
  const name = file.name.toLowerCase();
  const ext = Object.keys(ACCEPTED_DOCS).find((e) => name.endsWith(e));
  if (!ext) return "Upload a PDF or Word (.docx) file.";
  if (file.size === 0) return "This file is empty.";
  if (file.size > MAX_UPLOAD_BYTES) return "This file is larger than 5 MB. Upload a smaller file.";
  return null;
}

export const MIN_JD_CHARS = 200;
export const MAX_JD_CHARS = 30_000;

export function validateJobText(text: string): string | null {
  const t = text.trim();
  if (t.length === 0) return "Paste the job description or upload it as a file.";
  if (t.length < MIN_JD_CHARS) return `Paste the full job description (at least ${MIN_JD_CHARS} characters).`;
  if (t.length > MAX_JD_CHARS) return "That's longer than 30,000 characters. Trim it to the role description.";
  return null;
}

export const setupSchema = z.object({
  jobRole: z.string().trim().min(2, "Choose or enter a job role").max(200),
  duration: z.union([z.literal(10), z.literal(20), z.literal(30), z.literal(45)]),
  rigor: z.enum(["standard", "target_bar", "stress_test"]),
  recordingMode: z.enum(["video", "audio", "none"]),
  consent: z.literal(true, { error: "Confirm you understand how the interview works" }),
});

export type SetupValues = z.infer<typeof setupSchema>;

/** Only allow same-site relative redirects after login (including query string). */
export function safeNextPath(next: string | null | undefined): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) return "/dashboard";
  try {
    const parsed = new URL(next, "https://app.local");
    if (parsed.origin !== "https://app.local") return "/dashboard";
    return `${parsed.pathname}${parsed.search}${parsed.hash}`;
  } catch {
    return "/dashboard";
  }
}
