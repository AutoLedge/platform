// Invoice form controls (SPEC-N23 §5): 36 tall, `input` border, 13px; an error adds a 1px ring.
export const fieldControlClass =
  "h-9 data-warning:border-destructive aria-invalid:border-destructive aria-invalid:ring-1 aria-invalid:ring-destructive";

/** A native <select> styled like Input (the artboards use one). */
export const selectClass =
  "h-9 w-full min-w-0 rounded-md border border-input bg-card px-2.5 text-[13px] text-foreground outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-solid focus-visible:outline-ring disabled:cursor-not-allowed disabled:opacity-50 data-warning:border-destructive aria-invalid:border-destructive aria-invalid:ring-1 aria-invalid:ring-destructive";
