import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Contact",
  description: "Questions about interviews, credits or a payment? Send the Mock Interview team a message.",
  alternates: { canonical: "/contact" },
};

export default function ContactLayout({ children }: { children: React.ReactNode }) {
  return children;
}
