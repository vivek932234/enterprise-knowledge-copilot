import { useAuthStore } from "@/stores/auth-store";
import type { ApiErrorBody, TokenResponse } from "@/types/api";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "/api/v1";

export class ApiError extends Error {
  public readonly status: number;
  public readonly code: string;
  public readonly requestId?: string;
  public readonly details?: unknown;

  constructor(
    message: string,
    status: number,
    code = "API_ERROR",
    requestId?: string,
    details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.details = details;
  }
}

interface RequestOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  allowErrorStatus?: number[];
  skipAuth?: boolean;
  skipRefreshRetry?: boolean;
}

let inFlightRefresh: Promise<boolean> | null = null;

async function attemptCookieRefresh(): Promise<boolean> {
  if (inFlightRefresh) return inFlightRefresh;

  inFlightRefresh = (async () => {
    try {
      const response = await fetch(`${API_BASE_URL}/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers: { Accept: "application/json", "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      if (!response.ok) {
        useAuthStore.getState().clearSession();
        return false;
      }
      const data = (await response.json()) as TokenResponse;
      useAuthStore.getState().setSession({
        accessToken: data.access_token,
        user: data.user,
        organization: data.organization,
      });
      return true;
    } catch {
      useAuthStore.getState().clearSession();
      return false;
    } finally {
      inFlightRefresh = null;
    }
  })();

  return inFlightRefresh;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const {
    body,
    headers,
    allowErrorStatus = [],
    skipAuth = false,
    skipRefreshRetry = false,
    ...rest
  } = options;
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const url = `${API_BASE_URL}${normalizedPath}`;
  const accessToken = skipAuth ? null : useAuthStore.getState().accessToken;

  const response = await fetch(url, {
    ...rest,
    credentials: "include",
    headers: {
      Accept: "application/json",
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      ...headers,
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  const isAuthEndpoint =
    normalizedPath.startsWith("/auth/login") ||
    normalizedPath.startsWith("/auth/register") ||
    normalizedPath.startsWith("/auth/refresh") ||
    normalizedPath.startsWith("/auth/logout") ||
    normalizedPath.startsWith("/auth/accept-invite");

  if (response.status === 401 && !skipAuth && !skipRefreshRetry && !isAuthEndpoint) {
    const refreshed = await attemptCookieRefresh();
    if (refreshed) {
      return apiRequest<T>(path, { ...options, skipRefreshRetry: true });
    }
  }

  if (!response.ok && !allowErrorStatus.includes(response.status)) {
    let message = `Request failed (${response.status})`;
    let code = `HTTP_${response.status}`;
    let requestId: string | undefined;
    let details: unknown;

    try {
      const data = (await response.json()) as ApiErrorBody;
      if (data.error?.message) message = data.error.message;
      if (data.error?.code) code = data.error.code;
      requestId = data.error?.request_id;
      details = data.error?.details;
    } catch {
      // Response body was not JSON; preserve fallback message.
    }
    throw new ApiError(message, response.status, code, requestId, details);
  }

  return (await response.json()) as T;
}

export { attemptCookieRefresh };
