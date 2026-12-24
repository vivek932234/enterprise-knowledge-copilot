import { Route, Routes } from "react-router-dom";
import { ProtectedRoute } from "@/components/auth/protected-route";
import { AppShell } from "@/components/layout/app-shell";
import { AcceptInvitePage } from "@/pages/accept-invite-page";
import { LoginPage } from "@/pages/login-page";
import { ModulePendingPage } from "@/pages/module-pending-page";
import { OverviewPage } from "@/pages/overview-page";
import { RegisterPage } from "@/pages/register-page";
import { SettingsPage } from "@/pages/settings-page";

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/accept-invite" element={<AcceptInvitePage />} />

      <Route element={<ProtectedRoute />}>
        <Route element={<AppShell />}>
          <Route index element={<OverviewPage />} />
          <Route
            path="/copilot"
            element={
              <ModulePendingPage
                title="AI Copilot"
                phase="Phase 5"
                description="Streaming RAG workspace with source citations, follow-up memory, and document previews will be connected once document processing and Gemini integration are complete."
              />
            }
          />
          <Route
            path="/knowledge-base"
            element={
              <ModulePendingPage
                title="Knowledge Base"
                phase="Phase 3"
                description="Multi-file drag-and-drop uploads, collections, access classifications, and real-time processing status will be enabled in Phase 3."
              />
            }
          />
          <Route
            path="/documents"
            element={
              <ModulePendingPage
                title="Document Library"
                phase="Phase 3"
                description="Searchable document catalog with filters, metadata drawers, version history, and previews will be wired to /api/v1/documents."
              />
            }
          />
          <Route
            path="/agents"
            element={
              <ModulePendingPage
                title="AI Agents"
                phase="Phase 6"
                description="LangGraph Knowledge, SQL, Action, and Report agents with execution logs and human-in-the-loop approval queues will be added in Phase 6."
              />
            }
          />
          <Route
            path="/analytics"
            element={
              <ModulePendingPage
                title="Reports & Analytics"
                phase="Phase 8"
                description="Real query telemetry, token consumption, processing metrics, downloadable reports, and Ragas RAG evaluation trends will be enabled in Phase 8."
              />
            }
          />
          <Route
            path="/integrations"
            element={
              <ModulePendingPage
                title="Integrations"
                phase="Phase 7"
                description="MCP-compatible tool discovery, schema inspection, permission rules, and tool execution logs will be added in Phase 7."
              />
            }
          />
          <Route
            path="/history"
            element={
              <ModulePendingPage
                title="Conversation History"
                phase="Phase 5"
                description="Searchable, pinned, tenant-isolated conversation threads will connect to /api/v1/conversations in Phase 5."
              />
            }
          />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="*" element={<OverviewPage />} />
        </Route>
      </Route>
    </Routes>
  );
}

export default App;
