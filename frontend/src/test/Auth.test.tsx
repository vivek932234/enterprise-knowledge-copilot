import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "@/App";
import { useAuthStore } from "@/stores/auth-store";

function renderRoute(initialPath: string) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[initialPath]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Login and Registration forms", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    useAuthStore.setState({
      accessToken: null,
      user: null,
      organization: null,
      isInitialized: false,
    });
  });

  it("validates login form and surfaces server authentication errors", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          error: { code: "INVALID_CREDENTIALS", message: "Invalid email or password." },
        }),
        { status: 401, headers: { "Content-Type": "application/json" } },
      ),
    );
    const user = userEvent.setup();
    renderRoute("/login");

    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Enter a valid work email address.")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Work email"), "bad@acme.test");
    await user.type(screen.getByLabelText("Password"), "wrongpass");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid email or password.");
  });

  it("submits registration form and enters authenticated workspace", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/auth/register")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              access_token: "fresh-access",
              refresh_token: "fresh-refresh",
              token_type: "bearer",
              expires_in: 1800,
              user: {
                id: "u1",
                organization_id: "o1",
                full_name: "Ada Lovelace",
                email: "ada@acme.test",
                role: "ADMIN",
                department: "Engineering",
                is_active: true,
                created_at: "2026-12-25T00:00:00Z",
                updated_at: "2026-12-25T00:00:00Z",
              },
              organization: {
                id: "o1",
                name: "Acme AI",
                slug: "acme-ai",
                created_at: "2026-12-25T00:00:00Z",
                updated_at: "2026-12-25T00:00:00Z",
              },
            }),
            { status: 201, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            status: "ready",
            service: "Enterprise_Knowledge_Copilot",
            version: "0.1.0",
            environment: "development",
            timestamp: "2026-12-25T00:00:00Z",
            checks: {},
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );
    });
    const user = userEvent.setup();
    renderRoute("/register");

    await user.type(screen.getByLabelText("Organization name"), "Acme AI");
    await user.type(screen.getByLabelText("Full name"), "Ada Lovelace");
    await user.type(screen.getByLabelText("Work email"), "ada@acme.test");
    await user.type(screen.getByLabelText("Password"), "StrongPass1");
    await user.click(screen.getByRole("button", { name: "Create workspace" }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "System Overview" })).toBeInTheDocument();
    });
    expect(useAuthStore.getState().accessToken).toBe("fresh-access");
  });
});
