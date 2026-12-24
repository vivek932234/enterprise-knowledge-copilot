import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError } from "@/lib/api-client";
import {
  deactivateOrganizationUser,
  fetchCurrentOrganization,
  inviteOrganizationUser,
  listInvitations,
  listOrganizationUsers,
  revokeInvitation,
  updateCurrentOrganization,
  updateOwnProfile,
} from "@/services/auth-service";
import { useAuthStore } from "@/stores/auth-store";
import type { UserRole } from "@/types/api";

export function SettingsPage() {
  const queryClient = useQueryClient();
  const { user, organization, updateUser, updateOrganization } = useAuthStore();
  const isAdmin = user?.role === "ADMIN" || user?.role === "SUPER_ADMIN";
  const canViewTeam = isAdmin || user?.role === "MANAGER";

  const [fullName, setFullName] = useState(user?.full_name ?? "");
  const [department, setDepartment] = useState(user?.department ?? "");
  const [orgName, setOrgName] = useState(organization?.name ?? "");
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<UserRole>("EMPLOYEE");
  const [inviteDepartment, setInviteDepartment] = useState("");
  const [latestInviteToken, setLatestInviteToken] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const orgQuery = useQuery({
    queryKey: ["organization", "current"],
    queryFn: fetchCurrentOrganization,
  });

  const usersQuery = useQuery({
    queryKey: ["users"],
    queryFn: () => listOrganizationUsers(1, 50),
    enabled: canViewTeam,
  });

  const invitationsQuery = useQuery({
    queryKey: ["invitations"],
    queryFn: listInvitations,
    enabled: isAdmin,
  });

  const profileMutation = useMutation({
    mutationFn: () =>
      updateOwnProfile({
        full_name: fullName.trim(),
        department: department.trim() || undefined,
      }),
    onSuccess: (updated) => {
      updateUser(updated);
      setErrorMsg(null);
      setNotice("Profile updated.");
    },
    onError: (err) => setErrorMsg(err instanceof ApiError ? err.message : "Update failed."),
  });

  const orgMutation = useMutation({
    mutationFn: () => updateCurrentOrganization(orgName.trim()),
    onSuccess: (updated) => {
      updateOrganization(updated);
      void queryClient.invalidateQueries({ queryKey: ["organization", "current"] });
      setErrorMsg(null);
      setNotice("Organization updated.");
    },
    onError: (err) => setErrorMsg(err instanceof ApiError ? err.message : "Update failed."),
  });

  const inviteMutation = useMutation({
    mutationFn: () =>
      inviteOrganizationUser({
        email: inviteEmail.trim(),
        role: inviteRole,
        department: inviteDepartment.trim() || undefined,
      }),
    onSuccess: (res) => {
      setInviteEmail("");
      setInviteDepartment("");
      setLatestInviteToken(res.invite_token);
      setErrorMsg(null);
      setNotice("Invitation created. Share the one-time token below (SMTP delivery not configured).");
      void queryClient.invalidateQueries({ queryKey: ["invitations"] });
    },
    onError: (err) => setErrorMsg(err instanceof ApiError ? err.message : "Invite failed."),
  });

  const deactivateMutation = useMutation({
    mutationFn: deactivateOrganizationUser,
    onSuccess: () => {
      setErrorMsg(null);
      setNotice("User deactivated and sessions revoked.");
      void queryClient.invalidateQueries({ queryKey: ["users"] });
    },
    onError: (err) => setErrorMsg(err instanceof ApiError ? err.message : "Action failed."),
  });

  const revokeInviteMutation = useMutation({
    mutationFn: revokeInvitation,
    onSuccess: () => {
      setErrorMsg(null);
      setNotice("Invitation revoked.");
      void queryClient.invalidateQueries({ queryKey: ["invitations"] });
    },
    onError: (err) => setErrorMsg(err instanceof ApiError ? err.message : "Action failed."),
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
        <p className="mt-1 text-sm text-muted">
          Manage your profile, workspace details, and organization access controls.
        </p>
      </div>

      {notice && (
        <div className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/60 dark:text-emerald-300">
          {notice}
        </div>
      )}
      {errorMsg && (
        <div
          role="alert"
          className="rounded-md border border-rose-300 bg-rose-50 px-3 py-2 text-xs text-rose-700 dark:border-rose-900 dark:bg-rose-950/60 dark:text-rose-300"
        >
          {errorMsg}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Your Profile</CardTitle>
            <CardDescription>{user?.email}</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex items-center gap-2">
              <span className="text-xs text-muted">Role:</span>
              <Badge variant="neutral">{user?.role}</Badge>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="profile-name">Full name</Label>
              <Input
                id="profile-name"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="profile-dept">Department</Label>
              <Input
                id="profile-dept"
                value={department}
                onChange={(e) => setDepartment(e.target.value)}
                placeholder="Engineering"
              />
            </div>
            <Button
              size="sm"
              disabled={profileMutation.isPending || fullName.trim().length < 2}
              onClick={() => profileMutation.mutate()}
            >
              {profileMutation.isPending ? "Saving…" : "Save Profile"}
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Organization</CardTitle>
            <CardDescription>
              Slug: <code className="font-mono">{orgQuery.data?.slug ?? organization?.slug}</code>
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="org-name">Organization name</Label>
              <Input
                id="org-name"
                value={orgName}
                disabled={!isAdmin}
                onChange={(e) => setOrgName(e.target.value)}
              />
            </div>
            {orgQuery.data?.settings && (
              <div className="grid grid-cols-3 gap-2 rounded-md bg-surface-muted p-3 text-xs">
                <div>
                  <p className="text-muted">Chunk Size</p>
                  <p className="font-medium">{orgQuery.data.settings.chunk_size}</p>
                </div>
                <div>
                  <p className="text-muted">Overlap</p>
                  <p className="font-medium">{orgQuery.data.settings.chunk_overlap}</p>
                </div>
                <div>
                  <p className="text-muted">Top-K</p>
                  <p className="font-medium">{orgQuery.data.settings.max_retrieval_results}</p>
                </div>
              </div>
            )}
            {isAdmin && (
              <Button
                size="sm"
                disabled={orgMutation.isPending || orgName.trim().length < 2}
                onClick={() => orgMutation.mutate()}
              >
                {orgMutation.isPending ? "Updating…" : "Update Organization"}
              </Button>
            )}
          </CardContent>
        </Card>
      </div>

      {canViewTeam && (
        <Card>
          <CardHeader>
            <CardTitle>Team Members</CardTitle>
            <CardDescription>
              Organization-isolated roster ({usersQuery.data?.total ?? 0} total).
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-5">
            {isAdmin && (
              <div className="space-y-3 rounded-md border border-default bg-surface-muted/40 p-4">
                <p className="text-xs font-semibold">Invite Member</p>
                <div className="grid gap-3 sm:grid-cols-4">
                  <Input
                    type="email"
                    placeholder="colleague@company.com"
                    value={inviteEmail}
                    onChange={(e) => setInviteEmail(e.target.value)}
                  />
                  <select
                    aria-label="Invite role"
                    value={inviteRole}
                    onChange={(e) => setInviteRole(e.target.value as UserRole)}
                    className="h-9 rounded-md border border-default bg-surface px-3 text-sm text-primary"
                  >
                    <option value="ADMIN">ADMIN</option>
                    <option value="MANAGER">MANAGER</option>
                    <option value="EMPLOYEE">EMPLOYEE</option>
                    <option value="VIEWER">VIEWER</option>
                  </select>
                  <Input
                    placeholder="Department"
                    value={inviteDepartment}
                    onChange={(e) => setInviteDepartment(e.target.value)}
                  />
                  <Button
                    size="sm"
                    disabled={inviteMutation.isPending || !inviteEmail.includes("@")}
                    onClick={() => inviteMutation.mutate()}
                  >
                    Create Invite
                  </Button>
                </div>
                {latestInviteToken && (
                  <div className="rounded bg-surface p-2 text-xs">
                    <p className="text-muted">
                      One-time token (share via secure channel; shown once only):
                    </p>
                    <code className="mt-1 block break-all font-mono text-primary">
                      {latestInviteToken}
                    </code>
                  </div>
                )}
              </div>
            )}

            <div className="divide-y divide-[rgb(var(--border))]">
              {usersQuery.data?.items.map((member) => (
                <div
                  key={member.id}
                  className="flex flex-col justify-between gap-2 py-3 sm:flex-row sm:items-center"
                >
                  <div>
                    <p className="text-sm font-medium">{member.full_name}</p>
                    <p className="text-xs text-muted">
                      {member.email}
                      {member.department ? ` · ${member.department}` : ""}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge variant="neutral">{member.role}</Badge>
                    <Badge variant={member.is_active ? "success" : "danger"}>
                      {member.is_active ? "active" : "inactive"}
                    </Badge>
                    {isAdmin && member.is_active && member.id !== user?.id && (
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={deactivateMutation.isPending}
                        onClick={() => deactivateMutation.mutate(member.id)}
                      >
                        Deactivate
                      </Button>
                    )}
                  </div>
                </div>
              ))}
            </div>

            {isAdmin && invitationsQuery.data && invitationsQuery.data.length > 0 && (
              <div className="pt-2">
                <p className="mb-2 text-xs font-semibold text-muted">Invitations</p>
                <div className="divide-y divide-[rgb(var(--border))]">
                  {invitationsQuery.data.map((invite) => (
                    <div
                      key={invite.id}
                      className="flex items-center justify-between gap-2 py-2 text-xs"
                    >
                      <span>
                        {invite.email} · {invite.role}
                      </span>
                      <div className="flex items-center gap-2">
                        <Badge variant={invite.status === "PENDING" ? "warning" : "neutral"}>
                          {invite.status}
                        </Badge>
                        {invite.status === "PENDING" && (
                          <Button
                            variant="outline"
                            size="sm"
                            disabled={revokeInviteMutation.isPending}
                            onClick={() => revokeInviteMutation.mutate(invite.id)}
                          >
                            Revoke
                          </Button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
