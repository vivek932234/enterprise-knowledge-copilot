import { apiRequest } from "@/lib/api-client";
import type {
  AuthMeResponse,
  InvitationResponse,
  InviteCreatedResponse,
  OrganizationDetail,
  PaginatedUsersResponse,
  TokenResponse,
  UserRole,
  UserSummary,
} from "@/types/api";

export interface RegisterPayload {
  organization_name: string;
  full_name: string;
  email: string;
  password: string;
  department?: string;
}

export interface LoginPayload {
  email: string;
  password: string;
}

export interface AcceptInvitePayload {
  token: string;
  full_name: string;
  password: string;
}

export function registerAccount(payload: RegisterPayload): Promise<TokenResponse> {
  return apiRequest<TokenResponse>("/auth/register", {
    method: "POST",
    body: payload,
    skipAuth: true,
    skipRefreshRetry: true,
  });
}

export function loginAccount(payload: LoginPayload): Promise<TokenResponse> {
  return apiRequest<TokenResponse>("/auth/login", {
    method: "POST",
    body: payload,
    skipAuth: true,
    skipRefreshRetry: true,
  });
}

export function logoutAccount(): Promise<{ status: string }> {
  return apiRequest<{ status: string }>("/auth/logout", {
    method: "POST",
    body: {},
    skipRefreshRetry: true,
  });
}

export function acceptInvitation(payload: AcceptInvitePayload): Promise<TokenResponse> {
  return apiRequest<TokenResponse>("/auth/accept-invite", {
    method: "POST",
    body: payload,
    skipAuth: true,
    skipRefreshRetry: true,
  });
}

export function fetchCurrentProfile(): Promise<AuthMeResponse> {
  return apiRequest<AuthMeResponse>("/auth/me");
}

export function updateOwnProfile(payload: {
  full_name?: string;
  department?: string;
}): Promise<UserSummary> {
  return apiRequest<UserSummary>("/auth/me", { method: "PATCH", body: payload });
}

export function fetchCurrentOrganization(): Promise<OrganizationDetail> {
  return apiRequest<OrganizationDetail>("/organizations/current");
}

export function updateCurrentOrganization(name: string): Promise<OrganizationDetail> {
  return apiRequest<OrganizationDetail>("/organizations/current", {
    method: "PATCH",
    body: { name },
  });
}

export function listOrganizationUsers(page = 1, pageSize = 20): Promise<PaginatedUsersResponse> {
  return apiRequest<PaginatedUsersResponse>(`/users?page=${page}&page_size=${pageSize}`);
}

export function inviteOrganizationUser(payload: {
  email: string;
  role: UserRole;
  department?: string;
}): Promise<InviteCreatedResponse> {
  return apiRequest<InviteCreatedResponse>("/users/invite", { method: "POST", body: payload });
}

export function deactivateOrganizationUser(userId: string): Promise<{ status: string }> {
  return apiRequest<{ status: string }>(`/users/${userId}`, { method: "DELETE" });
}

export function listInvitations(): Promise<InvitationResponse[]> {
  return apiRequest<InvitationResponse[]>("/organizations/current/invitations");
}

export function revokeInvitation(invitationId: string): Promise<{ status: string }> {
  return apiRequest<{ status: string }>(`/organizations/current/invitations/${invitationId}`, {
    method: "DELETE",
  });
}
