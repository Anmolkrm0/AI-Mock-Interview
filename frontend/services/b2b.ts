"use client";

import { api } from "@/lib/api";
import type {
  B2BMe,
  CandidateDecision,
  CandidateReport,
  CandidateRow,
  CandidateStartOut,
  Duration,
  InviteCreateResult,
  Invoice,
  OrgDetail,
  OrgOrder,
  OrgOut,
  OrgPackage,
  PublicScreening,
  Rigor,
  ScreeningDetail,
  ScreeningInvite,
  ScreeningOut,
} from "@/types/api";

export interface CreateScreeningInput {
  org_id: string;
  title: string;
  job_role: string;
  job_description_document_id: string;
  duration_minutes: Duration;
  evaluation_rigor: Rigor;
  expires_at?: string | null;
  max_candidates?: number | null;
}

export interface CandidateStartInput {
  full_name: string;
  email: string;
  phone?: string | null;
  consent: boolean;
  resume_document_id: string;
  invite_token?: string | null;
}

export interface BillingDetailsInput {
  name?: string;
  legal_name?: string;
  gstin?: string;
  billing_address?: string;
  billing_email?: string;
}

/** Public link for a screening, built from the current site's address. */
export function screeningLink(token: string): string {
  const origin = typeof window !== "undefined" ? window.location.origin : "";
  return `${origin}/apply/${token}`;
}

export const b2bApi = {
  // HR
  me() {
    return api<B2BMe>("/b2b/me");
  },
  listScreenings() {
    return api<ScreeningOut[]>("/b2b/screenings");
  },
  createScreening(input: CreateScreeningInput) {
    return api<ScreeningOut>("/b2b/screenings", { method: "POST", body: input });
  },
  getScreening(id: string) {
    return api<ScreeningDetail>(`/b2b/screenings/${id}`);
  },
  updateScreening(id: string, patch: { status?: "open" | "closed"; title?: string }) {
    return api<ScreeningOut>(`/b2b/screenings/${id}`, { method: "PATCH", body: patch });
  },
  candidate(id: string) {
    return api<CandidateReport>(`/b2b/candidates/${id}`);
  },
  updateCandidate(id: string, patch: { decision?: CandidateDecision; hr_note?: string; notify?: boolean }) {
    return api<CandidateRow>(`/b2b/candidates/${id}`, { method: "PATCH", body: patch });
  },

  // Candidate
  publicScreening(token: string, inviteToken?: string | null) {
    const q = inviteToken ? `?i=${encodeURIComponent(inviteToken)}` : "";
    return api<PublicScreening>(`/b2b/apply/${encodeURIComponent(token)}${q}`, { public: true });
  },
  start(token: string, input: CandidateStartInput) {
    return api<CandidateStartOut>(`/b2b/apply/${encodeURIComponent(token)}/start`, {
      method: "POST",
      body: input,
      retries: 1,
    });
  },

  // Company (self-serve)
  createOrg(name: string) {
    return api<OrgDetail>("/b2b/orgs", { method: "POST", body: { name } });
  },
  org(id: string) {
    return api<OrgDetail>(`/b2b/orgs/${id}`);
  },
  updateOrg(id: string, input: BillingDetailsInput) {
    return api<OrgDetail>(`/b2b/orgs/${id}`, { method: "PATCH", body: input });
  },
  packages() {
    return api<OrgPackage[]>("/b2b/packages");
  },
  createOrder(orgId: string, packageCode: string) {
    return api<{ order_id: string; payment_session_id: string; mode: string }>(`/b2b/orgs/${orgId}/orders`, {
      method: "POST",
      body: { package_code: packageCode },
    });
  },
  confirmOrder(orgId: string, orderId: string) {
    return api<OrgOrder>(`/b2b/orgs/${orgId}/orders/${encodeURIComponent(orderId)}/confirm`, {
      method: "POST",
      retries: 2,
    });
  },
  orders(orgId: string) {
    return api<OrgOrder[]>(`/b2b/orgs/${orgId}/orders`);
  },
  invoice(orgId: string, orderId: string) {
    return api<Invoice>(`/b2b/orgs/${orgId}/orders/${encodeURIComponent(orderId)}/invoice`);
  },

  // Invites
  invites(screeningId: string) {
    return api<ScreeningInvite[]>(`/b2b/screenings/${screeningId}/invites`);
  },
  createInvites(
    screeningId: string,
    people: { full_name: string; email: string }[],
    expiresAt?: string | null,
  ) {
    return api<InviteCreateResult>(`/b2b/screenings/${screeningId}/invites`, {
      method: "POST",
      body: { people, expires_at: expiresAt ?? null },
    });
  },
  resendInvite(id: string) {
    return api<ScreeningInvite>(`/b2b/invites/${id}/resend`, { method: "POST" });
  },
  revokeInvite(id: string) {
    return api<void>(`/b2b/invites/${id}`, { method: "DELETE" });
  },

  // Admin
  adminOrgs() {
    return api<OrgOut[]>("/b2b/admin/orgs");
  },
  adminCreateOrg(name: string, owner_email: string) {
    return api<OrgOut>("/b2b/admin/orgs", { method: "POST", body: { name, owner_email } });
  },
  adminAddMember(orgId: string, email: string, role: "owner" | "member" = "member") {
    return api<OrgOut>(`/b2b/admin/orgs/${orgId}/members`, { method: "POST", body: { email, role } });
  },
  adminRemoveMember(orgId: string, email: string) {
    return api<OrgOut>(`/b2b/admin/orgs/${orgId}/members/${encodeURIComponent(email)}`, { method: "DELETE" });
  },
  adminResendWelcome(orgId: string, email: string) {
    return api<OrgOut>(`/b2b/admin/orgs/${orgId}/members/${encodeURIComponent(email)}/welcome`, { method: "POST" });
  },
  adminAddCredits(orgId: string, credits: number, note?: string) {
    return api<OrgOut>(`/b2b/admin/orgs/${orgId}/credits`, { method: "POST", body: { credits, note } });
  },
  adminSetActive(orgId: string, active: boolean) {
    return api<OrgOut>(`/b2b/admin/orgs/${orgId}/active?active=${active}`, { method: "POST" });
  },
};
