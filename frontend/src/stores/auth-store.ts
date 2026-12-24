import { create } from "zustand";
import type { OrganizationSummary, UserSummary } from "@/types/api";

interface AuthState {
  accessToken: string | null;
  user: UserSummary | null;
  organization: OrganizationSummary | null;
  isInitialized: boolean;
  setSession: (payload: {
    accessToken: string;
    user: UserSummary;
    organization: OrganizationSummary;
  }) => void;
  updateUser: (user: UserSummary) => void;
  updateOrganization: (organization: OrganizationSummary) => void;
  clearSession: () => void;
  markInitialized: () => void;
}

/**
 * Keeps the short-lived JWT access token strictly in memory (never localStorage).
 * Refresh tokens are maintained in an HttpOnly SameSite=Lax cookie set by the API.
 */
export const useAuthStore = create<AuthState>((set) => ({
  accessToken: null,
  user: null,
  organization: null,
  isInitialized: false,
  setSession: ({ accessToken, user, organization }) =>
    set({ accessToken, user, organization, isInitialized: true }),
  updateUser: (user) => set({ user }),
  updateOrganization: (organization) => set({ organization }),
  clearSession: () => set({ accessToken: null, user: null, organization: null, isInitialized: true }),
  markInitialized: () => set({ isInitialized: true }),
}));
