import { CircleAlert, CircleCheck, LoaderCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { Schemas } from "@/lib/api";

// SPEC-CONNECTIONS → Status badge: icon + text, never colour alone. The API knows "ok" and
// "needs_attention"; "Syncing" is the Refresh action's pending state.
export function ConnectionStatusBadge({
  status,
  syncing,
}: {
  status: Schemas["PlaidItemResponse"]["status"];
  syncing: boolean;
}) {
  if (syncing) {
    return (
      <Badge variant="secondary" className="bg-surface-hover text-muted-foreground">
        <LoaderCircle aria-hidden className="motion-safe:animate-spin" />
        Syncing
      </Badge>
    );
  }
  if (status === "needs_attention") {
    return (
      <Badge variant="negative-tint">
        <CircleAlert aria-hidden />
        Needs attention
      </Badge>
    );
  }
  return (
    // No positive-tint token: the tint is the positive token at 10%.
    <Badge className="bg-positive/10 text-positive">
      <CircleCheck aria-hidden />
      OK
    </Badge>
  );
}
