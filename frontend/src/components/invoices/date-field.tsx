import { useState } from "react";
import { CalendarIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Calendar } from "@/components/ui/calendar";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { isISODate, toISODate } from "@/lib/date-ranges";
import { parseLocalDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { FieldControlProps } from "./form-field";
import { fieldControlClass } from "./form-styles";

/** A typed `YYYY-MM-DD` date with a calendar to pick it from (the N22 Calendar). */
export function DateField({
  control,
  name,
  label,
  value,
  onChange,
}: {
  control: FieldControlProps;
  name: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const selected = isISODate(value) ? parseLocalDate(value) : undefined;
  return (
    <div className="relative">
      <Input
        {...control}
        name={name}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder="YYYY-MM-DD"
        inputMode="numeric"
        maxLength={10}
        autoComplete="off"
        className={cn(fieldControlClass, "pr-10 font-mono")}
      />
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger
          render={
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              className="absolute top-1/2 right-1 -translate-y-1/2 text-muted-foreground"
              aria-label={`Choose the ${label.toLowerCase()} from a calendar`}
            />
          }
        >
          <CalendarIcon />
        </PopoverTrigger>
        <PopoverContent align="end" className="w-auto p-3">
          <Calendar
            mode="single"
            className="p-0 [--cell-size:--spacing(9)]"
            defaultMonth={selected}
            selected={selected}
            onSelect={(date) => {
              if (!date) return;
              onChange(toISODate(date));
              setOpen(false);
            }}
          />
        </PopoverContent>
      </Popover>
    </div>
  );
}
