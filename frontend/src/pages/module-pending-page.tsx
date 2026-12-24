import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

interface ModulePendingPageProps {
  title: string;
  phase: string;
  description: string;
}

export function ModulePendingPage({ title, phase, description }: ModulePendingPageProps) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        <Badge variant="neutral">Scheduled: {phase}</Badge>
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Module Pending Implementation</CardTitle>
          <CardDescription>
            This workspace route is registered as part of the Phase 1 shell.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-muted">{description}</p>
        </CardContent>
      </Card>
    </div>
  );
}
