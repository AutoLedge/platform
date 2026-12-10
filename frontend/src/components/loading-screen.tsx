import LogoMark from "@/components/LogoMark";

/** The first paint while the router loads the page's code and data. */
export default function LoadingScreen() {
  return (
    <div role="status" className="flex min-h-svh flex-col items-center justify-center gap-4 bg-background">
      <LogoMark className="size-10 animate-pulse motion-reduce:animate-none" />
      <span className="h-1 w-24 overflow-hidden rounded-full bg-muted" aria-hidden="true">
        <span className="block h-full w-1/3 animate-[loading-bar_1.2s_ease-in-out_infinite] rounded-full bg-primary motion-reduce:animate-none" />
      </span>
      <span className="sr-only">Loading AutoLedge…</span>
    </div>
  );
}
