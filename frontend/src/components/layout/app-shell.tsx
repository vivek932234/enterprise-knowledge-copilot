import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BarChart3,
  BookOpen,
  Bot,
  FileText,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquare,
  Moon,
  Plug,
  Settings,
  Sun,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { logoutAccount } from "@/services/auth-service";
import { fetchReadiness } from "@/services/health-service";
import { useAuthStore } from "@/stores/auth-store";
import { useThemeStore } from "@/stores/theme-store";
import type { UserRole } from "@/types/api";

interface NavItem {
  to: string;
  label: string;
  icon: typeof LayoutDashboard;
  roles: UserRole[];
}

const ALL_ROLES: UserRole[] = ["SUPER_ADMIN", "ADMIN", "MANAGER", "EMPLOYEE", "VIEWER"];
const NON_VIEWER_ROLES: UserRole[] = ["SUPER_ADMIN", "ADMIN", "MANAGER", "EMPLOYEE"];
const ADMIN_ROLES: UserRole[] = ["SUPER_ADMIN", "ADMIN"];

const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Overview", icon: LayoutDashboard, roles: ALL_ROLES },
  { to: "/copilot", label: "AI Copilot", icon: MessageSquare, roles: ALL_ROLES },
  { to: "/knowledge-base", label: "Knowledge Base", icon: BookOpen, roles: ALL_ROLES },
  { to: "/documents", label: "Document Library", icon: FileText, roles: ALL_ROLES },
  { to: "/agents", label: "AI Agents", icon: Bot, roles: NON_VIEWER_ROLES },
  { to: "/analytics", label: "Reports & Analytics", icon: BarChart3, roles: NON_VIEWER_ROLES },
  { to: "/integrations", label: "Integrations", icon: Plug, roles: ADMIN_ROLES },
  { to: "/history", label: "Conversation History", icon: History, roles: ALL_ROLES },
  { to: "/settings", label: "Settings", icon: Settings, roles: ALL_ROLES },
];

export function AppShell() {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { theme, toggleTheme } = useThemeStore();
  const { user, organization, clearSession } = useAuthStore();

  const readinessQuery = useQuery({
    queryKey: ["health", "ready"],
    queryFn: fetchReadiness,
    refetchInterval: 30_000,
  });

  const visibleNavItems = NAV_ITEMS.filter((item) =>
    user ? item.roles.includes(user.role) : false,
  );

  const handleLogout = async () => {
    try {
      await logoutAccount();
    } catch {
      // Clear local auth session even if server logout call fails transiently.
    }
    queryClient.clear();
    clearSession();
    navigate("/login", { replace: true });
  };

  const apiBadge = readinessQuery.isLoading
    ? { variant: "neutral" as const, label: "Checking API" }
    : readinessQuery.isError
      ? { variant: "danger" as const, label: "API Unreachable" }
      : readinessQuery.data?.status === "ready"
        ? { variant: "success" as const, label: "System Ready" }
        : { variant: "warning" as const, label: "Degraded" };

  return (
    <div className="flex min-h-screen bg-app text-primary">
      {sidebarOpen && (
        <button
          type="button"
          aria-label="Close navigation menu"
          className="fixed inset-0 z-30 bg-slate-950/40 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r border-default bg-surface transition-transform duration-200 lg:static lg:translate-x-0",
          sidebarOpen ? "translate-x-0" : "-translate-x-full",
        )}
      >
        <div className="flex h-16 items-center justify-between border-b border-default px-5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-md bg-accent text-accent-foreground text-xs font-bold">
              EK
            </div>
            <div className="min-w-0 leading-tight">
              <p className="truncate text-sm font-semibold">Knowledge Copilot</p>
              <p className="truncate text-[11px] text-muted">
                {organization?.name ?? "Enterprise Workspace"}
              </p>
            </div>
          </div>
          <Button
            variant="ghost"
            size="icon"
            className="lg:hidden"
            aria-label="Close sidebar"
            onClick={() => setSidebarOpen(false)}
          >
            <X className="h-4 w-4" />
          </Button>
        </div>

        <nav aria-label="Main navigation" className="flex-1 space-y-1 overflow-y-auto p-3">
          {visibleNavItems.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              onClick={() => setSidebarOpen(false)}
              className={({ isActive }) =>
                cn(
                  "flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors",
                  isActive
                    ? "bg-accent-soft text-accent"
                    : "text-muted hover:bg-surface-muted hover:text-primary",
                )
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span className="truncate">{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="space-y-3 border-t border-default p-4 text-xs">
          {user && (
            <div className="space-y-1">
              <p className="truncate font-semibold text-primary">{user.full_name}</p>
              <p className="truncate text-muted">{user.email}</p>
              <Badge variant="neutral">{user.role}</Badge>
            </div>
          )}
          <Button
            variant="outline"
            size="sm"
            className="w-full justify-start"
            onClick={handleLogout}
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign out
          </Button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between border-b border-default bg-surface/95 px-4 backdrop-blur lg:px-6">
          <div className="flex items-center gap-3">
            <Button
              variant="ghost"
              size="icon"
              className="lg:hidden"
              aria-label="Open navigation menu"
              onClick={() => setSidebarOpen(true)}
            >
              <Menu className="h-5 w-5" />
            </Button>
            <span className="text-sm font-medium text-muted">
              Enterprise Knowledge &amp; Action Copilot
            </span>
          </div>

          <div className="flex items-center gap-3">
            <Badge variant={apiBadge.variant}>
              <span
                className={cn(
                  "h-1.5 w-1.5 rounded-full",
                  apiBadge.variant === "success" && "bg-emerald-500",
                  apiBadge.variant === "warning" && "bg-amber-500",
                  apiBadge.variant === "danger" && "bg-rose-500",
                  apiBadge.variant === "neutral" && "bg-slate-400",
                )}
              />
              {apiBadge.label}
            </Badge>
            <Button
              variant="outline"
              size="icon"
              aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
              onClick={toggleTheme}
            >
              {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </Button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 p-4 lg:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
