import { useId } from "react";
import { useQuery } from "@tanstack/react-query";
import { Area, AreaChart, CartesianGrid, XAxis, YAxis } from "recharts";
import type { ForecastPeriod } from "@/components/PeriodSelector";
import { WidgetError } from "@/components/overview/widget-error";
import { Badge } from "@/components/ui/badge";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ChartContainer, ChartTooltip, ChartTooltipContent, type ChartConfig } from "@/components/ui/chart";
import { Skeleton } from "@/components/ui/skeleton";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { ApiError } from "@/lib/api";
import { formatCompactMoney, formatMoney, formatShortDate, parseLocalDate } from "@/lib/format";
import { forecastQuery, type ForecastResponse } from "@/queries/forecast";

const METHOD_NOTES: Record<string, { label: string; note: string }> = {
  lightgbm: {
    label: "ML forecast",
    note: "Projected by a LightGBM model from the last year of bank activity: recent money in and out, balance trends and monthly patterns.",
  },
  straight_line: {
    label: "Straight-line forecast",
    note: "Projected by continuing the average daily cash flow of the last 90 days.",
  },
};

const chartConfig = {
  balance: { label: "Projected balance", color: "var(--primary)" },
} satisfies ChartConfig;

function chartSeries(data: ForecastResponse) {
  return data.daily_projections.map((point) => ({
    time: parseLocalDate(point.date).getTime(),
    balance: Number(point.projected_cash_position),
    amount: point.projected_cash_position,
  }));
}

/** Five evenly spaced dates across the horizon, first and last included. */
function xTicks(series: { time: number }[]) {
  const last = series.length - 1;
  return Array.from(new Set([0, 1, 2, 3, 4].map((i) => Math.round((last * i) / 4)))).map((i) => series[i].time);
}

function errorMessage(error: unknown) {
  const detail = error instanceof ApiError ? error.detail : null;
  return detail !== null && typeof detail === "object" && "message" in detail && typeof detail.message === "string"
    ? detail.message
    : "The forecast could not be loaded. Try again later.";
}

/** SPEC-OVERVIEW → Cash flow: the projected daily cash balance for the selected period. */
export function CashFlowCard({
  businessId,
  period,
  businessCurrency,
}: {
  businessId: string;
  period: ForecastPeriod;
  businessCurrency: string;
}) {
  // Same query (and cache entry) as the "Projected cash" KPI card: one request per period.
  const forecast = useQuery(forecastQuery(businessId, period));
  const noteId = useId();
  const method = forecast.data ? METHOD_NOTES[forecast.data.method] : undefined;

  return (
    <Card
      className="@min-[1000px]:col-span-2"
      aria-busy={forecast.isPending || undefined}
      aria-describedby={method ? noteId : undefined}
    >
      <CardHeader>
        <CardTitle>
          <h2>Cash flow</h2>
        </CardTitle>
        <CardDescription>Projected balance over the next {period} days</CardDescription>
        {method && (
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
                {method.label}
              </TooltipTrigger>
              <TooltipContent>{method.note}</TooltipContent>
            </Tooltip>
            <p id={noteId} className="sr-only">
              {method.note}
            </p>
          </CardAction>
        )}
      </CardHeader>
      <CardContent className="flex-1">
        {forecast.isError ? (
          <WidgetError message={errorMessage(forecast.error)} onRetry={() => void forecast.refetch()} />
        ) : forecast.data === undefined ? (
          <Skeleton className="h-56 w-full bg-surface-hover" />
        ) : forecast.data.daily_projections.length === 0 ? (
          <p className="text-[13px] text-muted-foreground">No daily projections are available.</p>
        ) : (
          <ProjectionChart data={forecast.data} businessCurrency={businessCurrency} />
        )}
      </CardContent>
    </Card>
  );
}

function ProjectionChart({ data, businessCurrency }: { data: ForecastResponse; businessCurrency: string }) {
  const gradientId = `cash-flow-fill-${useId().replace(/:/g, "")}`;
  const series = chartSeries(data);
  const last = series.length - 1;
  const shortDate = (time: number) => formatShortDate(new Date(time));
  const first = series[0];
  const end = series[last];

  return (
    <ChartContainer
      config={chartConfig}
      className="aspect-auto h-56 w-full"
      role="img"
      aria-label={`Projected cash balance from ${shortDate(first.time)} (${formatMoney(first.amount, data.currency, { businessCurrency })}) to ${shortDate(end.time)} (${formatMoney(end.amount, data.currency, { businessCurrency })}).`}
    >
      <AreaChart data={series} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} accessibilityLayer>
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
          ticks={xTicks(series)}
          interval="preserveStartEnd"
          tickFormatter={shortDate}
          tickLine={false}
          axisLine={{ stroke: "var(--border)" }}
          tickMargin={8}
          tick={{ fontFamily: "var(--font-mono)", fontSize: 11 }}
        />
        <YAxis
          domain={["auto", "auto"]}
          tickCount={5}
          tickFormatter={(value: number) => formatCompactMoney(value, data.currency)}
          tickLine={false}
          axisLine={false}
          width={56}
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
              valueFormatter={(value) => formatMoney(String(value), data.currency, { businessCurrency })}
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
  );
}
