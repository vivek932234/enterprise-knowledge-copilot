import { apiRequest } from "@/lib/api-client";
import type { ReadinessResponse, SystemStatusResponse } from "@/types/api";

export function fetchReadiness(): Promise<ReadinessResponse> {
  // 503 returns a valid structured ReadinessResponse payload describing degraded dependencies.
  return apiRequest<ReadinessResponse>("/health/ready", { allowErrorStatus: [503] });
}

export function fetchSystemStatus(): Promise<SystemStatusResponse> {
  return apiRequest<SystemStatusResponse>("/system/status");
}
