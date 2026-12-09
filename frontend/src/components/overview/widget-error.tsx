import { TriangleAlertIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/** A widget that failed to load: plain wording and one action. The other widgets stay. */
export function WidgetError({
  message = "Couldn't load.",
  onRetry,
  className,
}: {
  message?: string;
  onRetry: () => void;
  className?: string;
}) {
  return (
    <div role="alert" className={cn("flex flex-col items-start gap-2", className)}>
      <p className="flex items-start gap-1.5 text-[13px] text-foreground">
        <TriangleAlertIcon className="mt-0.5 size-3.5 flex-none text-destructive" aria-hidden="true" />
        {message}
      </p>
      <Button variant="outline" size="sm" onClick={onRetry}>
        Try again
      </Button>
    </div>
  );
}
