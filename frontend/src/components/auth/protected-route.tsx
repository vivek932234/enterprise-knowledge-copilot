import { useEffect } from "react";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import { attemptCookieRefresh } from "@/lib/api-client";
import { useAuthStore } from "@/stores/auth-store";

export function ProtectedRoute() {
  const location = useLocation();
  const { accessToken, isInitialized, markInitialized } = useAuthStore();

  useEffect(() => {
    if (isInitialized) return;
    if (accessToken) {
      markInitialized();
      return;
    }
    void attemptCookieRefresh();
  }, [accessToken, isInitialized, markInitialized]);

  if (!isInitialized) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-app text-primary">
        <div className="text-sm text-muted">Verifying workspace session…</div>
      </div>
    );
  }

  if (!accessToken) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  return <Outlet />;
}
