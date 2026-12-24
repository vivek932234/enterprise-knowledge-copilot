import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router-dom";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError } from "@/lib/api-client";
import { registerAccount } from "@/services/auth-service";
import { useAuthStore } from "@/stores/auth-store";

const registerSchema = z.object({
  organization_name: z.string().min(2, "Organization name must be at least 2 characters."),
  full_name: z.string().min(2, "Full name must be at least 2 characters."),
  email: z.string().email("Enter a valid email address."),
  department: z.string().max(100).optional(),
  password: z
    .string()
    .min(8, "At least 8 characters.")
    .regex(/[A-Z]/, "Include at least one uppercase letter.")
    .regex(/[a-z]/, "Include at least one lowercase letter.")
    .regex(/\d/, "Include at least one digit."),
});

type RegisterFormValues = z.infer<typeof registerSchema>;

export function RegisterPage() {
  const navigate = useNavigate();
  const setSession = useAuthStore((state) => state.setSession);
  const [serverError, setServerError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<RegisterFormValues>({
    resolver: zodResolver(registerSchema),
  });

  const onSubmit = async (values: RegisterFormValues) => {
    setServerError(null);
    try {
      const response = await registerAccount({
        ...values,
        department: values.department?.trim() || undefined,
      });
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
          : "Unable to create workspace. Please try again.",
      );
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-app p-4">
      <Card className="w-full max-w-md">
        <CardHeader className="space-y-2">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-md bg-accent text-accent-foreground text-xs font-bold">
              EK
            </div>
            <span className="text-sm font-semibold">Enterprise Knowledge Copilot</span>
          </div>
          <CardTitle className="text-xl">Create organization workspace</CardTitle>
          <CardDescription>
            The initial account is provisioned as workspace administrator (`ADMIN`).
          </CardDescription>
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
              <Label htmlFor="reg-org">Organization name</Label>
              <Input
                id="reg-org"
                placeholder="Acme Corporation"
                {...register("organization_name")}
              />
              {errors.organization_name && (
                <p className="text-xs text-rose-600">{errors.organization_name.message}</p>
              )}
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="reg-name">Full name</Label>
                <Input id="reg-name" placeholder="Alex Rivera" {...register("full_name")} />
                {errors.full_name && (
                  <p className="text-xs text-rose-600">{errors.full_name.message}</p>
                )}
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="reg-dept">Department (optional)</Label>
                <Input id="reg-dept" placeholder="Engineering" {...register("department")} />
              </div>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="reg-email">Work email</Label>
              <Input
                id="reg-email"
                type="email"
                autoComplete="email"
                placeholder="admin@acme.com"
                {...register("email")}
              />
              {errors.email && <p className="text-xs text-rose-600">{errors.email.message}</p>}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="reg-password">Password</Label>
              <Input
                id="reg-password"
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
              {isSubmitting ? "Creating workspace…" : "Create workspace"}
            </Button>
          </form>

          <p className="mt-4 text-center text-xs text-muted">
            Already have an account?{" "}
            <Link to="/login" className="font-medium text-accent hover:underline">
              Sign in
            </Link>
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
