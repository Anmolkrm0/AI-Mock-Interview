"use client";

import { api } from "@/lib/api";
import type {
  B2BMe,
  CandidateDecision,
  CandidateReport,
  CandidateRow,
  CandidateStartOut,
  Duration,
  OrgOut,
  PublicScreening,
  Rigor,
  ScreeningDetail,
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
  updateCandidate(id: string, patch: { decision?: CandidateDecision; hr_note?: string }) {
    return api<CandidateRow>(`/b2b/candidates/${id}`, { method: "PATCH", body: patch });
  },

  // Candidate
  publicScreening(token: string) {
    return api<PublicScreening>(`/b2b/apply/${encodeURIComponent(token)}`, { public: true });
  },
  start(token: string, input: CandidateStartInput) {
    return api<CandidateStartOut>(`/b2b/apply/${encodeURIComponent(token)}/start`, {
      method: "POST",
      body: input,
      retries: 1,
    });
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
  adminAddCredits(orgId: string, credits: number, note?: string) {
    return api<OrgOut>(`/b2b/admin/orgs/${orgId}/credits`, { method: "POST", body: { credits, note } });
  },
  adminSetActive(orgId: string, active: boolean) {
    return api<OrgOut>(`/b2b/admin/orgs/${orgId}/active?active=${active}`, { method: "POST" });
  },
};
