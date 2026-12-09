/** "Good morning" before 12, "Good afternoon" before 18, else "Good evening" (the user's local hour). */
export function greeting(now: Date): string {
  const hour = now.getHours();
  return hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
}

/** "Tuesday, December 8, 2026", in the browser's locale. */
export function todayText(now: Date): string {
  return new Intl.DateTimeFormat(undefined, { weekday: "long", month: "long", day: "numeric", year: "numeric" }).format(
    now,
  );
}
