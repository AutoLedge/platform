import { Skeleton } from "@/components/ui/skeleton";

/** One placeholder shaped and sized like a connection card, so nothing jumps when it arrives. */
export function ConnectionsSkeleton() {
  return (
    <div
      aria-busy="true"
      aria-label="Loading connections"
      className="overflow-hidden rounded-lg border border-border bg-card"
    >
      <div className="flex items-center gap-3 px-4 pt-4 pb-3">
        <Skeleton className="size-8 rounded-sm" />
        <div className="flex flex-1 flex-col gap-1.5">
          <Skeleton className="h-4 w-40" />
          <Skeleton className="h-3 w-56" />
        </div>
        <Skeleton className="h-7 w-20" />
        <Skeleton className="h-7 w-20" />
      </div>
      <div className="h-9 border-t border-border bg-surface-hover" />
      <div className="flex h-14 items-center border-t border-border px-4">
        <Skeleton className="h-3.5 w-[22%]" />
        <Skeleton className="ml-[23%] h-3.5 w-[18%]" />
        <Skeleton className="ml-auto h-3.5 w-16" />
      </div>
    </div>
  );
}
