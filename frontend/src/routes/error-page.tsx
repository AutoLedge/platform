import { Link, Navigate, isRouteErrorResponse, useNavigate, useRouteError } from "react-router";
import {
  ArrowLeftIcon,
  FileQuestionIcon,
  LockIcon,
  RotateCwIcon,
  ServerCrashIcon,
  TriangleAlertIcon,
  WifiOffIcon,
  type LucideIcon,
} from "lucide-react";
import LogoMark from "@/components/LogoMark";
import { Button, buttonVariants } from "@/components/ui/button";
import { ApiError } from "@/lib/api";
import { cn, focusRing } from "@/lib/utils";

type ErrorInfo = { code: string | null; title: string; message: string; icon: LucideIcon; retry: boolean };

function describe(error: unknown): ErrorInfo {
  if (error instanceof ApiError) {
    switch (error.status) {
      case 0:
        return {
          code: null,
          title: "Can't reach the server",
          message: "Check your internet connection, then try again.",
          icon: WifiOffIcon,
          retry: true,
        };
      case 403:
        return {
          code: "403",
          title: "No access",
          message: "You don't have permission to view this. Ask an owner of the business for access.",
          icon: LockIcon,
          retry: false,
        };
      case 404:
        return {
          code: "404",
          title: "Not found",
          message: "This item doesn't exist, was removed, or belongs to a business you're not part of.",
          icon: FileQuestionIcon,
          retry: false,
        };
      default:
        if (error.status >= 500) {
          return {
            code: String(error.status),
            title: "Server error",
            message: "Something went wrong on our end. Your data is safe: try again in a moment.",
            icon: ServerCrashIcon,
            retry: true,
          };
        }
        return {
          code: String(error.status),
          title: "Request failed",
          message: "The server couldn't complete this request. Try again.",
          icon: TriangleAlertIcon,
          retry: true,
        };
    }
  }
  if (isRouteErrorResponse(error) && error.status === 404) {
    return {
      code: "404",
      title: "Page not found",
      message: "There's nothing at this address. Check the link, or head back to your dashboard.",
      icon: FileQuestionIcon,
      retry: false,
    };
  }
  return {
    code: null,
    title: "Something went wrong",
    message: "An unexpected error stopped this page from loading. Try again, or go back to your dashboard.",
    icon: TriangleAlertIcon,
    retry: true,
  };
}

function ErrorState({ error }: { error: unknown }) {
  const navigate = useNavigate();
  const { code, title, message, icon: Icon, retry } = describe(error);

  return (
    <section role="alert" className="flex w-full max-w-[440px] flex-col items-center text-center">
      <span className="flex size-12 items-center justify-center rounded-full bg-secondary text-secondary-foreground">
        <Icon className="size-5" aria-hidden="true" />
      </span>
      {code && <p className="mt-5 font-mono text-xs font-medium tracking-[.08em] text-muted-foreground">ERROR {code}</p>}
      <h1 className={cn("text-xl/7 font-semibold text-foreground", code ? "mt-1" : "mt-5")}>{title}</h1>
      <p className="mt-2 text-[13px]/5 text-muted-foreground">{message}</p>
      <div className="mt-6 flex flex-wrap justify-center gap-2">
        {retry ? (
          <Button variant="outline" size="lg" onClick={() => window.location.reload()}>
            <RotateCwIcon data-icon="inline-start" aria-hidden="true" />
            Try again
          </Button>
        ) : (
          <Button variant="outline" size="lg" onClick={() => navigate(-1)}>
            <ArrowLeftIcon data-icon="inline-start" aria-hidden="true" />
            Go back
          </Button>
        )}
        <Link to="/" className={buttonVariants({ size: "lg" })}>
          Back to dashboard
        </Link>
      </div>

      {import.meta.env.DEV && (
        <details className="mt-8 w-full rounded-lg border border-border bg-card text-left">
          <summary className="cursor-pointer px-3 py-2 text-xs font-medium text-muted-foreground">Error details</summary>
          <pre className="max-h-60 overflow-auto border-t border-border px-3 py-2 font-mono text-[11px]/4 whitespace-pre-wrap text-foreground">
            {error instanceof Error ? (error.stack ?? error.message) : JSON.stringify(error, null, 2)}
          </pre>
        </details>
      )}
    </section>
  );
}

function isSignedOut(error: unknown) {
  return error instanceof ApiError && error.status === 401;
}

/** The root boundary: the whole window, outside the app shell. */
export default function ErrorPage() {
  const error = useRouteError();
  if (isSignedOut(error)) return <Navigate to="/login" replace />;

  return (
    <div className="flex min-h-svh flex-col bg-background text-foreground">
      <header className="flex h-[72px] shrink-0 items-center px-8 max-md:px-4">
        <Link
          to="/"
          aria-label="AutoLedge home"
          className={cn("inline-flex items-center gap-2.5 rounded-sm text-base/6 font-semibold tracking-[-0.02em]", focusRing)}
        >
          <LogoMark className="size-6" />
          <span>AutoLedge</span>
        </Link>
      </header>
      <main className="flex flex-1 items-center justify-center px-6 pt-6 pb-24">
        <ErrorState error={error} />
      </main>
    </div>
  );
}

/** A business page's boundary: the error fills the page area and the sidebar stays usable. */
export function PageErrorBoundary() {
  const error = useRouteError();
  if (isSignedOut(error)) return <Navigate to="/login" replace />;

  return (
    <main className="flex flex-1 items-center justify-center px-6 py-16">
      <ErrorState error={error} />
    </main>
  );
}
