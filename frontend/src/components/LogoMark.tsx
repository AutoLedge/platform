import { cn } from "@/lib/utils";
import logoMark from "@/assets/brand/logo-mark.svg";
import logoMarkDark from "@/assets/brand/logo-mark-dark.svg";

/**
 * The AutoLedge mark (AL · Pointed tile): the light tile normally, the dark tile under `.dark`.
 * Decorative: every caller sits inside a link that already carries an aria-label.
 */
export default function LogoMark({ className }: { className?: string }) {
  return (
    <span className={cn("inline-flex size-[18px] shrink-0", className)}>
      <img src={logoMark} alt="" className="size-full dark:hidden" />
      <img src={logoMarkDark} alt="" className="hidden size-full dark:block" />
    </span>
  );
}
