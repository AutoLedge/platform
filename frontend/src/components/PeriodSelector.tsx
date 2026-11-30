export const forecastPeriods = [30, 60, 90] as const;
export type ForecastPeriod = (typeof forecastPeriods)[number];

type PeriodSelectorProps = {
  value: ForecastPeriod;
  onChange: (period: ForecastPeriod) => void;
};

export default function PeriodSelector({ value, onChange }: PeriodSelectorProps) {
  return (
    <select
      className="date-selector forecast-period-selector"
      aria-label="Forecast period"
      value={value}
      onChange={(event) => onChange(Number(event.target.value) as ForecastPeriod)}
    >
      {forecastPeriods.map((period) => (
        <option key={period} value={period}>
          {period} days
        </option>
      ))}
    </select>
  );
}
