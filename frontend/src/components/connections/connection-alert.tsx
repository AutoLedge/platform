import type { ReactNode } from "react";
import { CircleAlert } from "lucide-react";

/**
 * The error row between a connection's header and its accounts. `live` (role="alert") for a
 * result the person just caused; a standing status (needs attention) is read in place instead.
 */
export function ConnectionAlert({ live = false, children }: { live?: boolean; children: ReactNode }) {
  return (
    <p
      role={live ? "alert" : undefined}
      className="mx-4 mb-3 flex items-start gap-2 rounded-sm bg-negative-tint px-3 py-2.5 text-[13px]/[18px] text-negative-foreground"
    >
      <CircleAlert aria-hidden className="mt-0.5 size-3.5 shrink-0" />
      <span>{children}</span>
    </p>
  );
}
