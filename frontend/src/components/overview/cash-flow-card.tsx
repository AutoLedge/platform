import { useId } from "react";
import { Area, AreaChart, CartesianGrid, XAxis, YAxis } from "recharts";
import { Badge } from "@/components/ui/badge";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ChartContainer, ChartTooltip, ChartTooltipContent, type ChartConfig } from "@/components/ui/chart";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { formatCompactMoney, formatMoney, formatShortDate } from "@/lib/format";

const SAMPLE_NOTE = "The cash-flow chart is sample data for preview.";

// SAMPLE DATA, not the business's balance: there is no cash-flow API yet. Six fixed points; the
// dates are counted back from today so the axis always ends today. Nothing else is invented.
const SAMPLE_CASH_FLOW = [
  { daysAgo: 30, value: 8000 },
  { daysAgo: 23, value: 22000 },
  { daysAgo: 16, value: 21000 },
  { daysAgo: 9, value: 33000 },
  { daysAgo: 2, value: 31000 },
  { daysAgo: 0, value: 47000 },
];
const Y_TICKS = [0, 15000, 30000, 45000, 60000];

const chartConfig = {
  balance: { label: "Balance", color: "var(--primary)" },
} satisfies ChartConfig;

function sampleSeries(today: Date) {
  return SAMPLE_CASH_FLOW.map(({ daysAgo, value }) => {
    const day = new Date(today.getFullYear(), today.getMonth(), today.getDate() - daysAgo);
    return { time: day.getTime(), balance: value };
  });
}

/** SPEC-OVERVIEW → Cash flow: one area series, sample data, clearly labelled as such. */
export function CashFlowCard({ businessCurrency }: { businessCurrency: string }) {
  const gradientId = `cash-flow-fill-${useId().replace(/:/g, "")}`;
  const noteId = useId();
  const data = sampleSeries(new Date());
  const last = data.length - 1;
  const shortDate = (time: number) => formatShortDate(new Date(time));

  return (
    <Card className="@min-[1000px]:col-span-2" aria-describedby={noteId}>
      <CardHeader>
        <CardTitle>
          <h2>Cash flow</h2>
        </CardTitle>
        <CardDescription>Balance over the last 30 days</CardDescription>
        <CardAction>
          <Tooltip>
            <TooltipTrigger
              render={
                <Badge
                  tabIndex={0}
                  className="h-auto rounded-sm bg-surface-hover px-1.5 py-px text-xs/4 font-normal text-muted-foreground"
                />
              }
            >
              Sample data
            </TooltipTrigger>
            <TooltipContent>{SAMPLE_NOTE}</TooltipContent>
          </Tooltip>
          <p id={noteId} className="sr-only">
            {SAMPLE_NOTE}
          </p>
        </CardAction>
      </CardHeader>
      <CardContent className="flex-1">
        <ChartContainer config={chartConfig} className="aspect-auto h-56 w-full">
          <AreaChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} accessibilityLayer>
            <defs>
              <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="var(--color-balance)" stopOpacity={0.2} />
                <stop offset="100%" stopColor="var(--color-balance)" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid vertical={false} strokeDasharray="3 4" stroke="var(--border)" />
            <XAxis
              dataKey="time"
              type="number"
              scale="time"
              domain={["dataMin", "dataMax"]}
              ticks={data.map((point) => point.time)}
              interval="preserveStartEnd"
              tickFormatter={shortDate}
              tickLine={false}
              axisLine={{ stroke: "var(--border)" }}
              tickMargin={8}
              tick={{ fontFamily: "var(--font-mono)", fontSize: 11 }}
            />
            <YAxis
              domain={[0, 60000]}
              ticks={Y_TICKS}
              tickFormatter={(value: number) => formatCompactMoney(value, businessCurrency)}
              tickLine={false}
              axisLine={false}
              width={52}
              tick={{ fontFamily: "var(--font-mono)", fontSize: 11 }}
            />
            <ChartTooltip
              cursor={{ stroke: "var(--border)" }}
              content={
                <ChartTooltipContent
                  indicator="line"
                  labelFormatter={(_, payload) => {
                    const time = payload?.[0]?.payload?.time;
                    return typeof time === "number" ? shortDate(time) : null;
                  }}
                  valueFormatter={(value) => formatMoney(String(value), businessCurrency, { businessCurrency })}
                />
              }
            />
            <Area
              dataKey="balance"
              type="linear"
              stroke="var(--color-balance)"
              strokeWidth={2}
              strokeLinejoin="round"
              strokeLinecap="round"
              fill={`url(#${gradientId})`}
              isAnimationActive={false}
              activeDot={{ r: 4, fill: "var(--color-balance)", stroke: "var(--card)", strokeWidth: 2 }}
              dot={(props: { cx?: number; cy?: number; index?: number }) =>
                props.index === last ? (
                  <circle
                    key="last"
                    cx={props.cx}
                    cy={props.cy}
                    r={4}
                    fill="var(--color-balance)"
                    stroke="var(--card)"
                    strokeWidth={2}
                  />
                ) : (
                  <g key={props.index} />
                )
              }
            />
          </AreaChart>
        </ChartContainer>
      </CardContent>
    </Card>
  );
}
