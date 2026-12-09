/** A neutral status note (e.g. the missing Supabase config message). */
export function AuthNotice({ children }: { children: string }) {
  return (
    <p role="status" className="rounded-md border border-border bg-background px-3 py-2.5 text-xs/4 text-muted-foreground">
      {children}
    </p>
  )
}
