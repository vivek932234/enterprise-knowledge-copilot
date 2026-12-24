import { useQuery } from "@tanstack/react-query";
import { Activity, Database, RefreshCw, Server, ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { fetchReadiness, fetchSystemStatus } from "@/services/health-service";

function statusVariant(state: string): "success" | "warning" | "danger" | "neutral" {
  if (state === "healthy" || state === "ready" || state === "configured") return "success";
  if (state === "degraded" || state === "unconfigured") return "warning";
  if (state === "unhealthy" || state === "not_ready") return "danger";
  return "neutral";
}

export function OverviewPage() {
  const readiness = useQuery({
    queryKey: ["health", "ready"],
    queryFn: fetchReadiness,
    refetchInterval: 30_000,
  });

  const system = useQuery({
    queryKey: ["system", "status"],
    queryFn: fetchSystemStatus,
  });

  const isRefreshing = readiness.isFetching || system.isFetching;

  const handleRefresh = () => {
    void readiness.refetch();
    void system.refetch();
  };

  const postgresCheck = readiness.data?.checks?.postgres;
  const redisCheck = readiness.data?.checks?.redis;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">System Overview</h1>
          <p className="mt-1 text-sm text-muted">
            Live backend readiness and configuration state from{" "}
            <code className="rounded bg-surface-muted px-1.5 py-0.5 text-xs">/api/v1</code>.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={handleRefresh} disabled={isRefreshing}>
          <RefreshCw className={`h-3.5 w-3.5 ${isRefreshing ? "animate-spin" : ""}`} />
          Refresh Status
        </Button>
      </div>

      {readiness.isError && (
        <Card className="border-rose-300 dark:border-rose-900">
          <CardContent className="flex items-center justify-between gap-4 p-4">
            <div className="text-sm">
              <p className="font-medium text-rose-700 dark:text-rose-300">
                Unable to reach FastAPI backend
              </p>
              <p className="mt-0.5 text-xs text-muted">
                Verify the backend service is running on port 8000 and retry.
              </p>
            </div>
            <Badge variant="danger">Disconnected</Badge>
          </CardContent>
        </Card>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <Card>
          <CardHeader className="flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle>API Service</CardTitle>
            <Server className="h-4 w-4 text-muted" />
          </CardHeader>
          <CardContent className="space-y-2">
            {readiness.isLoading ? (
              <div className="h-6 w-24 animate-pulse rounded bg-surface-muted" />
            ) : (
              <Badge variant={statusVariant(readiness.data?.status ?? "unhealthy")}>
                {readiness.data?.status ?? "unreachable"}
              </Badge>
            )}
            <p className="text-xs text-muted">
              {readiness.data
                ? `v${readiness.data.version} · ${readiness.data.environment}`
                : "Awaiting live response"}
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle>PostgreSQL + pgvector</CardTitle>
            <Database className="h-4 w-4 text-muted" />
          </CardHeader>
          <CardContent className="space-y-2">
            {readiness.isLoading ? (
              <div className="h-6 w-24 animate-pulse rounded bg-surface-muted" />
            ) : (
              <Badge variant={statusVariant(postgresCheck?.status ?? "unhealthy")}>
                {postgresCheck?.status ?? "unreachable"}
              </Badge>
            )}
            <p className="text-xs text-muted">
              {postgresCheck?.pgvector_enabled
                ? `pgvector ${postgresCheck.pgvector_version ?? "active"} · ${postgresCheck.latency_ms ?? "–"} ms`
                : postgresCheck?.detail ?? "Checking vector extension status"}
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex-row items-center justify-between space-y-0 pb-2">
            <CardTitle>Redis Cache &amp; Broker</CardTitle>
            <Activity className="h-4 w-4 text-muted" />
          </CardHeader>
          <CardContent className="space-y-2">
            {readiness.isLoading ? (
              <div className="h-6 w-24 animate-pulse rounded bg-surface-muted" />
            ) : (
              <Badge variant={statusVariant(redisCheck?.status ?? "unhealthy")}>
                {redisCheck?.status ?? "unreachable"}
              </Badge>
            )}
            <p className="text-xs text-muted">
              {redisCheck?.latency_ms !== null && redisCheck?.latency_ms !== undefined
                ? `PING latency ${redisCheck.latency_ms} ms`
                : redisCheck?.detail ?? "Checking Redis connectivity"}
            </p>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-accent" />
            <CardTitle>Integration &amp; Configuration Status</CardTitle>
          </div>
          <CardDescription>
            Non-secret runtime status reported by the backend configuration validator.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {system.isLoading ? (
            <div className="space-y-2">
              <div className="h-10 animate-pulse rounded bg-surface-muted" />
              <div className="h-10 animate-pulse rounded bg-surface-muted" />
            </div>
          ) : system.isError ? (
            <p className="text-sm text-muted">
              System configuration status is unavailable while the backend is unreachable.
            </p>
          ) : (
            <div className="divide-y divide-[rgb(var(--border))]">
              {system.data?.integrations.map((integration) => (
                <div
                  key={integration.name}
                  className="flex flex-col justify-between gap-2 py-3 sm:flex-row sm:items-center"
                >
                  <div>
                    <p className="text-sm font-medium">{integration.name}</p>
                    <p className="text-xs text-muted">{integration.summary}</p>
                  </div>
                  <Badge variant={statusVariant(integration.status)}>{integration.status}</Badge>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {system.data && (
        <Card>
          <CardHeader>
            <CardTitle>Active Foundation Defaults</CardTitle>
            <CardDescription>
              Configured from environment variables (secrets never transmitted).
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-3 text-sm sm:grid-cols-3">
            <div className="rounded-md bg-surface-muted p-3">
              <p className="text-xs text-muted">Embedding Model</p>
              <p className="mt-1 font-mono text-xs font-medium">{system.data.embedding_model}</p>
              <p className="mt-0.5 text-xs text-muted">
                {system.data.embedding_dimension} dimensions
              </p>
            </div>
            <div className="rounded-md bg-surface-muted p-3">
              <p className="text-xs text-muted">Target LLM Model</p>
              <p className="mt-1 font-mono text-xs font-medium">{system.data.gemini_model}</p>
              <p className="mt-0.5 text-xs text-muted">Google Gemini</p>
            </div>
            <div className="rounded-md bg-surface-muted p-3">
              <p className="text-xs text-muted">Storage Backend</p>
              <p className="mt-1 font-mono text-xs font-medium uppercase">
                {system.data.storage_backend}
              </p>
              <p className="mt-0.5 text-xs text-muted">Environment: {system.data.environment}</p>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
