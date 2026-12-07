import { Component, type ReactNode } from "react";
import { QueryErrorResetBoundary } from "@tanstack/react-query";
import { ApiError } from "@/lib/api";

type Props = {
  /** What to show instead of the children; `retry` resets the failed queries and renders again. */
  fallback: (retry: () => void) => ReactNode;
  children: ReactNode;
};

/** A load that can succeed on a second try: the server was unreachable or failed (5xx). */
function isRetryable(error: unknown) {
  return error instanceof ApiError && (error.status === 0 || error.status >= 500);
}

class Boundary extends Component<Props & { onReset: () => void }, { error: unknown }> {
  state = { error: null as unknown };

  static getDerivedStateFromError(error: unknown) {
    return { error };
  }

  retry = () => {
    this.props.onReset();
    this.setState({ error: null });
  };

  render() {
    const { error } = this.state;
    if (error === null) return this.props.children;
    // 401/403/404 and real bugs belong to the route's error boundary, not to "Try again".
    if (!isRetryable(error)) throw error;
    return this.props.fallback(this.retry);
  }
}

/**
 * Catches a suspense query's failed load inside the page, so the rest of the page stays usable
 * (SPEC-N23 §4 → Load error). Anything that isn't a network or server error is re-thrown.
 */
export function QueryErrorBoundary({ fallback, children }: Props) {
  return (
    <QueryErrorResetBoundary>
      {({ reset }) => (
        <Boundary fallback={fallback} onReset={reset}>
          {children}
        </Boundary>
      )}
    </QueryErrorResetBoundary>
  );
}
