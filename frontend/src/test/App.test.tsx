import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "@/App";
import { useAuthStore } from "@/stores/auth-store";
import type { UserRole } from "@/types/api";

function seedAuth(role: UserRole = "ADMIN") {
  useAuthStore.getState().setSession({
    accessToken: "test-access-token",
    user: {
      id: "user-1",
      organization_id: "org-1",
      full_name: "Alex Admin",
      email: "alex@acme.test",
      role,
      department: "Engineering",
      is_active: true,
      created_at: "2026-12-25T00:00:00Z",
      updated_at: "2026-12-25T00:00:00Z",
    },
    organization: {
      id: "org-1",
      name: "Acme Corp",
      slug: "acme-corp",
      created_at: "2026-12-25T00:00:00Z",
      updated_at: "2026-12-25T00:00:00Z",
    },
  });
}

function renderApp(initialPath = "/") {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[initialPath]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Authenticated app shell & Phase 1 overview regression", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    document.documentElement.classList.remove("dark");
    useAuthStore.setState({
      accessToken: null,
      user: null,
      organization: null,
      isInitialized: false,
    });
  });

  it("redirects unauthenticated visitors to login when refresh fails", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response("{}", { status: 401 }));
    renderApp("/");

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Sign in to your workspace" })).toBeInTheDocument();
    });
  });

  it("renders live readiness and integration statuses for authenticated ADMIN", async () => {
    seedAuth("ADMIN");
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/health/ready")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              status: "ready",
              service: "Enterprise_Knowledge_Copilot",
              version: "0.1.0",
              environment: "development",
              timestamp: "2026-12-25T00:00:00Z",
              checks: {
                postgres: {
                  status: "healthy",
                  latency_ms: 1.4,
                  detail: "Connected",
                  pgvector_enabled: true,
                  pgvector_version: "1.0.0",
                },
                redis: {
                  status: "healthy",
                  latency_ms: 0.9,
                  detail: "Connected",
                },
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            app_name: "Enterprise_Knowledge_Copilot",
            version: "0.1.0",
            environment: "development",
            storage_backend: "local",
            embedding_model: "BAAI/bge-small-en-v1.5",
            embedding_dimension: 384,
            gemini_model: "gemini-2.5-flash",
            integrations: [
              {
                name: "Langfuse Observability",
                status: "disabled",
                summary: "Gracefully disabled (LANGFUSE_ENABLED=false).",
              },
            ],
            timestamp: "2026-12-25T00:00:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );
    });

    renderApp("/");

    expect(screen.getByRole("heading", { name: "System Overview" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Integrations" })).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText("System Ready")).toBeInTheDocument();
    });
    expect(screen.getByText("Langfuse Observability")).toBeInTheDocument();
    expect(screen.getByText("BAAI/bge-small-en-v1.5")).toBeInTheDocument();
  });

  it("hides admin-only and agent nav items for VIEWER role", () => {
    seedAuth("VIEWER");
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Offline"));
    renderApp("/");

    expect(screen.getByRole("link", { name: "Overview" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Integrations" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "AI Agents" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Reports & Analytics" })).not.toBeInTheDocument();
  });

  it("displays an error card when backend is unreachable and toggles dark mode", async () => {
    seedAuth("EMPLOYEE");
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Network error"));
    const user = userEvent.setup();
    renderApp("/");

    await waitFor(() => {
      expect(screen.getByText("Unable to reach FastAPI backend")).toBeInTheDocument();
    });
    await user.click(screen.getByRole("button", { name: /switch to dark mode/i }));
    expect(document.documentElement.classList.contains("dark")).toBe(true);
  });
});
