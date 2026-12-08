import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useParams } from 'react-router'
import PeriodSelector, { type ForecastPeriod } from '@/components/PeriodSelector'
import DashboardIcon from '@/components/DashboardIcon'
import { ApiError } from '@/lib/api'
import { formatMoney } from '@/lib/format'
import { useBusinessCurrency } from '@/queries/businesses'
import { forecastQuery } from '@/queries/forecast'
import '@/components/forecast.css'

const attentionItems = [
  { tone: 'danger', icon: 'alert' as const, text: '3 transactions couldn’t be reconciled' },
  { tone: 'warning', icon: 'alert' as const, text: 'Invoice #432 is 14 days overdue' },
  { tone: 'success', icon: 'check' as const, text: 'Bank reconciliation completed' },
]

export default function Overview() {
  const businessId = useParams().businessId!
  const businessCurrency = useBusinessCurrency(businessId)
  const [period, setPeriod] = useState<ForecastPeriod>(30)
  const forecast = useQuery(forecastQuery(businessId, period))

  const forecastError =
    forecast.error instanceof ApiError &&
    forecast.error.detail !== null &&
    typeof forecast.error.detail === 'object' &&
    'message' in forecast.error.detail &&
    typeof forecast.error.detail.message === 'string'
      ? forecast.error.detail.message
      : 'The forecast could not be loaded. Try again later.'

  return (
    <main className="page-content overview-page">
      <div className="page-heading overview-heading">
        <div>
          <p className="eyebrow">MONDAY, OCTOBER 12, 2026</p>
          <h1>Good morning, Ahmed</h1>
          <p className="page-subtitle">Here’s what’s going on with your business...</p>
        </div>
        <PeriodSelector value={period} onChange={setPeriod} />
      </div>

      <section className="metric-grid" aria-label="Financial summary">
        <article className="metric-card"><p className="metric-label">Cash balance</p><p className="metric-value">$48,000</p><p className="metric-foot"><span className="positive">↗ 7.2%</span> vs last month</p></article>
        <article className="metric-card"><p className="metric-label">Accounts receivable</p><p className="metric-value">$12,000</p><p className="metric-foot"><span className="negative">8</span> Outstanding invoices</p></article>
        <article className="metric-card"><p className="metric-label">Accounts payable</p><p className="metric-value">$7,320</p><p className="metric-foot"><span className="negative">5</span> Accounts payable</p></article>
        <article className="metric-card" aria-live="polite">
          <p className="metric-label">Projected cash in {period} days</p>
          {forecast.isError ? (
            <>
              <p className="metric-value">Unavailable</p>
              <p className="metric-foot forecast-message">{forecastError}</p>
            </>
          ) : forecast.data === undefined ? (
            <p className="metric-value">Loading…</p>
          ) : (
            <>
              <p className="metric-value">
                {formatMoney(forecast.data.projected_cash_position, forecast.data.currency, { businessCurrency })}
              </p>
              <p className="metric-foot">Baseline projected cash position</p>
            </>
          )}
        </article>
      </section>

      <section className="overview-panels">
        <article className="panel cash-flow-panel">
          <div className="panel-heading">
            <div><h2>Cash flow</h2><p className="panel-caption">Balance over the last 30 days</p></div>
            <button className="subtle-select" type="button">Monthly <span className="chevron" /></button>
          </div>
          <div className="chart-wrap" role="img" aria-label="Cash flow trend rising over the last 30 days">
            <div className="chart-y-labels"><span>$60k</span><span>$45k</span><span>$30k</span><span>$15k</span><span>$0</span></div>
            <svg className="cash-chart" viewBox="0 0 600 230" preserveAspectRatio="none" aria-hidden="true">
              <defs><linearGradient id="cash-area" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor="#8b5cf6" stopOpacity=".22" /><stop offset="100%" stopColor="#8b5cf6" stopOpacity="0" /></linearGradient></defs>
              <path className="chart-gridline" d="M0 18H600M0 66H600M0 114H600M0 162H600M0 210H600" />
              <path d="M0 190 L110 136 L220 141 L330 91 L440 102 L600 32 L600 210 L0 210Z" fill="url(#cash-area)" />
              <path className="chart-line" d="M0 190 L110 136 L220 141 L330 91 L440 102 L600 32" />
              <circle cx="600" cy="32" r="4" className="chart-point" />
            </svg>
          </div>
          <div className="chart-x-labels"><span>Sep 13</span><span>Sep 20</span><span>Sep 27</span><span>Oct 4</span><span>Oct 12</span></div>
        </article>

        <article className="panel attention-panel">
          <div className="panel-heading">
            <div><h2>Needs attention</h2><p className="panel-caption">A few things to review</p></div>
            <button className="text-link" type="button">View all <DashboardIcon name="arrow" size={16} /></button>
          </div>
          <ul className="attention-list">
            {attentionItems.map((item) => (
              <li className={`attention-item ${item.tone}`} key={item.text}>
                <DashboardIcon name={item.icon} size={20} />
                <span>{item.text}</span>
                <DashboardIcon name="arrow" size={16} />
              </li>
            ))}
          </ul>
        </article>
      </section>
      <p className="data-note">Other dashboard figures are sample data for preview.</p>
    </main>
  )
}
