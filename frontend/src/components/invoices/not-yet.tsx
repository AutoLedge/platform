import type { ReactNode } from "react";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

/**
 * A disabled control with a tooltip saying why. The span takes focus and hover; a disabled
 * button can't. Used for actions that arrive in a later N23 step.
 */
export function NotYet({ children }: { children: ReactNode }) {
  return (
    <Tooltip>
      <TooltipTrigger render={<span tabIndex={0} className="inline-flex rounded-md" />}>{children}</TooltipTrigger>
      <TooltipContent side="bottom">Coming in the next step</TooltipContent>
    </Tooltip>
  );
}
