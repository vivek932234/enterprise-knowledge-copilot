import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError } from "@/lib/api-client";
import { acceptInvitation } from "@/services/auth-service";
import { useAuthStore } from "@/stores/auth-store";

const acceptSchema = z.object({
  token: z.string().min(16, "Valid invitation token is required."),
  full_name: z.string().min(2, "Full name must be at least 2 characters."),
  password: z
    .string()
    .min(8, "At least 8 characters.")
    .regex(/[A-Z]/, "Include at least one uppercase letter.")
    .regex(/[a-z]/, "Include at least one lowercase letter.")
    .regex(/\d/, "Include at least one digit."),
});

type AcceptValues = z.infer<typeof acceptSchema>;

export function AcceptInvitePage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const setSession = useAuthStore((state) => state.setSession);
  const [serverError, setServerError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<AcceptValues>({
    resolver: zodResolver(acceptSchema),
    defaultValues: { token: params.get("token") ?? "" },
  });

  const onSubmit = async (values: AcceptValues) => {
    setServerError(null);
    try {
      const response = await acceptInvitation(values);
      setSession({
        accessToken: response.access_token,
        user: response.user,
        organization: response.organization,
      });
      navigate("/", { replace: true });
    } catch (error) {
      setServerError(
        error instanceof ApiError
          ? error.message
          : "Unable to accept invitation. Please verify the token.",
      );
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-app p-4">
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle className="text-xl">Accept workspace invitation</CardTitle>
          <CardDescription>Complete your profile to join your organization.</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" noValidate>
            {serverError && (
              <div
                role="alert"
                className="rounded-md border border-rose-300 bg-rose-50 px-3 py-2 text-xs text-rose-700 dark:border-rose-900 dark:bg-rose-950/60 dark:text-rose-300"
              >
                {serverError}
              </div>
            )}

            <div className="space-y-1.5">
              <Label htmlFor="invite-token">Invitation token</Label>
              <Input id="invite-token" placeholder="Paste invite token" {...register("token")} />
              {errors.token && <p className="text-xs text-rose-600">{errors.token.message}</p>}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="invite-name">Full name</Label>
              <Input id="invite-name" placeholder="Jordan Lee" {...register("full_name")} />
              {errors.full_name && (
                <p className="text-xs text-rose-600">{errors.full_name.message}</p>
              )}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="invite-password">Create password</Label>
              <Input
                id="invite-password"
                type="password"
                autoComplete="new-password"
                placeholder="Min 8 chars, upper/lower/digit"
                {...register("password")}
              />
              {errors.password && (
                <p className="text-xs text-rose-600">{errors.password.message}</p>
              )}
            </div>

            <Button type="submit" className="w-full" disabled={isSubmitting}>
              {isSubmitting ? "Joining workspace…" : "Join workspace"}
            </Button>
          </form>

          <p className="mt-4 text-center text-xs text-muted">
            <Link to="/login" className="font-medium text-accent hover:underline">
              Back to sign in
            </Link>
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
