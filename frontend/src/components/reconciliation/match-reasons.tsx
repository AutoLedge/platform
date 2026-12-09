import { Badge } from "@/components/ui/badge";
import type { Schemas } from "@/lib/api";
import { cn } from "@/lib/utils";

/** The API's reasons for a pair as chips, optionally led by its score. */
export function MatchReasons({
  score,
  reasons,
  className,
}: {
  score?: number;
  reasons: Schemas["ReasonResponse"][];
  className?: string;
}) {
  return (
    <div className={cn("flex flex-wrap items-center gap-1.5", className)}>
      {score !== undefined && <ScoreBadge score={score} />}
      {reasons.map((reason) => (
        <Badge key={reason.code} variant="secondary" className="rounded-xs font-normal">
          {reason.detail}
        </Badge>
      ))}
    </div>
  );
}

export function ScoreBadge({ score }: { score: number }) {
  return (
    <Badge variant="brand" className="rounded-xs font-sans">
      Score {score}
    </Badge>
  );
}
