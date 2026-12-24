export interface DependencyCheck {
  status: "healthy" | "degraded" | "unhealthy";
  latency_ms: number | null;
  detail: string | null;
  pgvector_enabled?: boolean;
  pgvector_version?: string | null;
}

export interface ReadinessResponse {
  status: "ready" | "not_ready";
  service: string;
  version: string;
  environment: string;
  timestamp: string;
  checks: Record<string, DependencyCheck>;
}

export interface IntegrationStatus {
  name: string;
  status: "configured" | "disabled" | "unconfigured";
  summary: string;
}

export interface SystemStatusResponse {
  app_name: string;
  version: string;
  environment: string;
  storage_backend: string;
  embedding_model: string;
  embedding_dimension: number;
  gemini_model: string;
  integrations: IntegrationStatus[];
  timestamp: string;
}

export interface ApiErrorBody {
  error?: {
    code?: string;
    message?: string;
    request_id?: string;
    details?: unknown;
  };
}

export type UserRole = "SUPER_ADMIN" | "ADMIN" | "MANAGER" | "EMPLOYEE" | "VIEWER";

export interface OrganizationSummary {
  id: string;
  name: string;
  slug: string;
  created_at: string;
  updated_at: string;
}

export interface OrganizationSettings {
  id: string;
  organization_id: string;
  chunk_size: number;
  chunk_overlap: number;
  max_retrieval_results: number;
  embedding_model: string;
  llm_model: string;
  updated_at: string;
}

export interface OrganizationDetail extends OrganizationSummary {
  settings: OrganizationSettings | null;
}

export interface UserSummary {
  id: string;
  organization_id: string;
  full_name: string;
  email: string;
  role: UserRole;
  department: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  user: UserSummary;
  organization: OrganizationSummary;
}

export interface AuthMeResponse {
  user: UserSummary;
  organization: OrganizationSummary;
}

export interface InvitationResponse {
  id: string;
  organization_id: string;
  email: string;
  role: UserRole;
  department: string | null;
  status: "PENDING" | "ACCEPTED" | "REVOKED" | "EXPIRED";
  expires_at: string;
  created_at: string;
}

export interface InviteCreatedResponse {
  invitation: InvitationResponse;
  invite_token: string;
  delivery_status: string;
}

export interface PaginatedUsersResponse {
  items: UserSummary[];
  total: number;
  page: number;
  page_size: number;
}
