/** The centred title and subtitle at the top of an auth card. */
export function AuthCardHeader({ title, subtitle }: { title: string; subtitle: string }) {
  return (
    <div className="text-center">
      <h1 className="text-2xl/8 font-semibold tracking-normal text-foreground">{title}</h1>
      <p className="mt-1 text-[13px]/[18px] text-muted-foreground">{subtitle}</p>
    </div>
  )
}
