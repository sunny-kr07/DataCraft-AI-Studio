import { useEffect, useMemo, useState, type FormEvent } from 'react'
import {
  AlertTriangle,
  ArrowUpRight,
  CircleCheck,
  LoaderCircle,
  MessageCircle,
  RotateCcw,
  Sparkles,
  TrendingDown,
  TrendingUp,
} from 'lucide-react'
import { requestJson } from './apiClient'

const API_URL = import.meta.env.VITE_API_URL ?? '/api/v1'

type Metric = {
  id: string
  label: string
  value: unknown
  unit: string | null
  note: string | null
}

type Insight = {
  id: string
  category: 'kpi' | 'trend' | 'anomaly' | 'profitability' | 'segment' | 'quality'
  title: string
  severity: 'low' | 'medium' | 'high'
  summary: string
  method: string
  source_columns: string[]
  metrics: Metric[]
  chart: {
    type: 'bar' | 'line'
    x_label: string
    y_label: string
    points: Array<{ label: string; value: number }>
  } | null
  explanation: string | null
  recommendation: string | null
  evidence_ids: string[]
}

type InsightsResponse = {
  row_count: number
  column_count: number
  insights: Insight[]
  narrative_generated: boolean
  narrative_source: 'gemini' | 'deterministic'
  provider_warning: string | null
  limitations: string[]
}

type FollowupResponse = {
  answer: string
  evidence_ids: string[]
  source: 'gemini' | 'deterministic'
  provider_warning: string | null
}

type Props = {
  datasetId: string
  activeVersion: number
  compact?: boolean
  onViewAll?: () => void
  onExplore?: () => void
}

async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  return requestJson(
    `${API_URL}${path}`,
    init,
    'Business insights could not be loaded.',
  )
}

function displayMetric(value: unknown, unit: string | null): string {
  let text: string
  if (typeof value === 'number') {
    text = value.toLocaleString(undefined, { maximumFractionDigits: 2 })
  } else if (typeof value === 'string') {
    text = value
  } else if (value === null || value === undefined) {
    text = '—'
  } else if (
    Array.isArray(value) &&
    value.every(
      (item) =>
        typeof item === 'object' &&
        item !== null &&
        'row' in item &&
        'value' in item,
    )
  ) {
    text = value
      .map((item) => {
        const row = item.row
        const itemValue = item.value
        const formattedValue = typeof itemValue === 'number'
          ? itemValue.toLocaleString(undefined, { maximumFractionDigits: 2 })
          : String(itemValue)
        return `#${String(row)}: ${formattedValue}`
      })
      .join(' · ')
  } else {
    text = JSON.stringify(value)
  }
  if (!unit || typeof value !== 'number') return text
  return unit === '%' ? `${text}${unit}` : `${text} ${unit}`
}

function InsightChart({ chart }: { chart: NonNullable<Insight['chart']> }) {
  const width = 560
  const height = 240
  const right = 18
  const top = 18
  const bottom = 48
  const values = chart.points.map((point) => point.value)
  const min = Math.min(0, ...values)
  const max = Math.max(0, ...values)
  const range = max - min || 1
  const plotHeight = height - top - bottom
  const y = (value: number) => top + ((max - value) / range) * plotHeight
  const zeroY = y(0)
  const formatAxisValue = (value: number) =>
    new Intl.NumberFormat(undefined, {
      notation: 'compact',
      maximumFractionDigits: 2,
    }).format(value)
  const yTicks = [...new Set([max, (min + max) / 2, min])]
  const left = Math.max(
    64,
    Math.min(132, Math.max(...yTicks.map((tick) => formatAxisValue(tick).length)) * 8 + 16),
  )
  const usableWidth = width - left - right
  const xTickIndexes = chart.points.reduce<number[]>((indexes, _point, index) => {
    const interval = Math.max(1, Math.ceil((chart.points.length - 1) / 5))
    if (index % interval === 0 || index === chart.points.length - 1) indexes.push(index)
    return indexes
  }, [])
  const x = (index: number) =>
    chart.points.length <= 1
      ? left + usableWidth / 2
      : left + (index / (chart.points.length - 1)) * usableWidth
  const linePoints = chart.points
    .map((point, index) => `${x(index)},${y(point.value)}`)
    .join(' ')
  const barWidth = Math.min(34, usableWidth / Math.max(chart.points.length, 1) * 0.56)

  return (
    <figure className="business-chart">
      <figcaption>{chart.y_label} by {chart.x_label}</figcaption>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${chart.type} chart: ${chart.y_label} by ${chart.x_label}`}>
        {yTicks.map((tick) => (
          <g key={`y-tick-${tick}`}>
            <line
              x1={left}
              x2={width - right}
              y1={y(tick)}
              y2={y(tick)}
              className="business-chart-grid"
            />
            <text
              x={left - 8}
              y={y(tick)}
              textAnchor="end"
              dominantBaseline="middle"
              className="business-chart-y-label"
            >
              <title>{tick.toLocaleString(undefined, { maximumFractionDigits: 4 })}</title>
              {formatAxisValue(tick)}
            </text>
          </g>
        ))}
        <line x1={left} x2={width - right} y1={zeroY} y2={zeroY} className="business-chart-axis" />
        {chart.type === 'line' ? (
          <>
            <polyline points={linePoints} className="business-chart-line" />
            {chart.points.map((point, index) => (
              <circle
                key={`${point.label}-${index}`}
                cx={x(index)}
                cy={y(point.value)}
                r="3.5"
                className="business-chart-point"
              >
                <title>{point.label}: {point.value.toLocaleString()}</title>
              </circle>
            ))}
          </>
        ) : chart.points.map((point, index) => {
          const pointX = x(index) - barWidth / 2
          const pointY = Math.min(zeroY, y(point.value))
          return (
            <rect
              key={`${point.label}-${index}`}
              x={pointX}
              y={pointY}
              width={barWidth}
              height={Math.max(1, Math.abs(zeroY - y(point.value)))}
              rx="3"
              className="business-chart-bar"
            >
              <title>{point.label}: {point.value.toLocaleString()}</title>
            </rect>
          )
        })}
        {xTickIndexes.map((index) => {
          const point = chart.points[index]
          const anchor = index === 0 ? 'start' : index === chart.points.length - 1 ? 'end' : 'middle'
          const label = point.label.length > 16 ? `${point.label.slice(0, 15)}…` : point.label
          return (
            <text
              key={`label-${point.label}-${index}`}
              x={x(index)}
              y={height - 12}
              textAnchor={anchor}
              className="business-chart-label"
            >
              <title>{point.label}</title>
              {label}
            </text>
          )
        })}
      </svg>
    </figure>
  )
}

function BusinessInsights({
  datasetId,
  activeVersion,
  compact = false,
  onViewAll,
  onExplore,
}: Props) {
  const [data, setData] = useState<InsightsResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [explaining, setExplaining] = useState(false)
  const [consent, setConsent] = useState(false)
  const [error, setError] = useState('')
  const [followupQuestion, setFollowupQuestion] = useState('')
  const [followup, setFollowup] = useState<FollowupResponse | null>(null)
  const [followupLoading, setFollowupLoading] = useState(false)
  const [followupError, setFollowupError] = useState('')

  useEffect(() => {
    let active = true
    apiRequest<InsightsResponse>(`/datasets/${datasetId}/business-insights`)
      .then((response) => {
        if (active) setData(response)
      })
      .catch((loadError: unknown) => {
        if (active) {
          setError(
            loadError instanceof Error
              ? loadError.message
              : 'Business insights could not be loaded.',
          )
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [datasetId, activeVersion])

  const evidence = useMemo(
    () => new Map(
      (data?.insights ?? []).flatMap((insight) =>
        insight.metrics.map((metric) => [metric.id, metric] as const),
      ),
    ),
    [data],
  )

  const generateExplanations = async () => {
    if (!consent || !data) return
    setExplaining(true)
    setError('')
    try {
      const response = await apiRequest<InsightsResponse>(
        `/datasets/${datasetId}/business-insights/explanations`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ provider_data_consent: true }),
        },
      )
      setData(response)
      setError(response.provider_warning ?? '')
    } catch (explanationError) {
      setError(
        explanationError instanceof Error
          ? explanationError.message
          : 'Gemma could not explain these findings.',
      )
    } finally {
      setExplaining(false)
    }
  }

  const askFollowup = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!consent || followupQuestion.trim().length < 5) return
    setFollowupLoading(true)
    setFollowupError('')
    setFollowup(null)
    try {
      const answer = await apiRequest<FollowupResponse>(
        `/datasets/${datasetId}/business-insights/follow-up`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            question: followupQuestion.trim(),
            provider_data_consent: true,
          }),
        },
      )
      setFollowup(answer)
    } catch (requestError) {
      setFollowupError(
        requestError instanceof Error
          ? requestError.message
          : 'The follow-up could not be answered.',
      )
    } finally {
      setFollowupLoading(false)
    }
  }

  return (
    <section className="business-insights-section" id="business-insights">
      <div className="business-insights-heading">
        <div>
          <span className="eda-eyebrow"><Sparkles size={14} /> BUSINESS SIGNALS</span>
          <h2>Business insights</h2>
          <p>Computed from active version v{activeVersion}. Metrics and charts come from Python; Gemma may explain cited evidence when available.</p>
        </div>
        {data && (
          <span className="business-insights-count">
            {data.insights.length} calculated findings
          </span>
        )}
        {compact && onViewAll && (
          <button className="text-button business-view-all" onClick={onViewAll}>
            View all insights <ArrowUpRight size={15} />
          </button>
        )}
      </div>

      {!compact && <div className="business-consent-row">
        <label>
          <input
            type="checkbox"
            checked={consent}
            onChange={(event) => setConsent(event.target.checked)}
          />
          <span>
            I agree to send computed aggregate findings, including grouped category labels, and my follow-up questions to Gemini. Raw dataset rows are not sent.
          </span>
        </label>
        <button
          className="eda-generate-button"
          type="button"
          onClick={() => void generateExplanations()}
          disabled={!consent || !data || explaining || loading}
        >
          {explaining
            ? <LoaderCircle size={15} className="spin" />
            : <Sparkles size={15} />}
          {data?.narrative_generated ? 'Refresh explanations' : 'Explain with Gemma'}
        </button>
      </div>}

      {loading && (
        <div className="loading-panel eda-loading" role="status">
          <LoaderCircle size={20} className="spin" /> Finding measurable business patterns…
        </div>
      )}
      {error && (
        <div className="business-insights-error" role="alert">
          <span>
            {error}
            {' '}Computed findings remain available; any deterministic interpretations are labeled and are not Gemma output.
          </span>
          {!compact && (
            <button
              type="button"
              onClick={() => void generateExplanations()}
              disabled={!consent || explaining || loading}
            >
              <RotateCcw size={14} /> Retry explanation
            </button>
          )}
        </div>
      )}
      {!loading && !error && data?.insights.length === 0 && (
        <div className="business-insights-empty">
          <CircleCheck size={18} />
          <p>There are not enough usable fields to derive business findings from this dataset.</p>
        </div>
      )}

      {data && data.insights.length > 0 && (
        <div className="business-insights-grid">
          {(compact ? data.insights.slice(0, 2) : data.insights).map((insight) => (
            <article
              className={`panel business-insight-card severity-${insight.severity}`}
              key={insight.id}
              data-testid="business-insight-card"
            >
              <div className="business-insight-card-heading">
                <div>
                  <span className={`business-severity severity-${insight.severity}`}>
                    {insight.severity === 'high'
                      ? <AlertTriangle size={13} />
                      : insight.severity === 'medium'
                        ? <TrendingDown size={13} />
                        : <CircleCheck size={13} />}
                    {insight.severity} priority
                  </span>
                  <span className="business-insight-category">{insight.category}</span>
                </div>
                {insight.category === 'trend' && <TrendingUp size={17} />}
              </div>
              <h3>{insight.title}</h3>
              <p className="business-insight-summary">
                <span className="verified-finding-label"><CircleCheck size={13} /> Calculated finding</span>
                {insight.summary}
              </p>
              <div className="business-metrics">
                {insight.metrics.map((metric) => (
                  <div className="business-metric" key={metric.id}>
                    <span>{metric.label}</span>
                    <strong title={displayMetric(metric.value, metric.unit)}>
                      {displayMetric(metric.value, metric.unit)}
                    </strong>
                    {metric.note && <small>{metric.note}</small>}
                  </div>
                ))}
              </div>
              {insight.chart && <InsightChart chart={insight.chart} />}
              {insight.explanation && (
                <div className="business-insight-explanation">
                  <strong>
                    {data.narrative_generated
                      ? 'AI-assisted interpretation · hypothesis'
                      : 'Deterministic interpretation · computed summary'}
                  </strong>
                  <p>{insight.explanation}</p>
                  {insight.recommendation && (
                    <div className="business-recommendation">
                      <ArrowUpRight size={14} />
                      <span>{insight.recommendation}</span>
                    </div>
                  )}
                  <small>
                    Grounded in: {insight.evidence_ids.map((id) =>
                      evidence.get(id)?.label ?? id,
                    ).join(' · ')}
                  </small>
                </div>
              )}
              <details className="business-insight-method">
                <summary>Inspect evidence &amp; calculation</summary>
                <p>{insight.method}</p>
                <span>{insight.source_columns.join(', ') || 'Dataset-wide quality counts'}</span>
              </details>
              {!compact && onExplore && (
                <button className="business-explore-action" onClick={onExplore}>
                  Explore this dataset <ArrowUpRight size={14} />
                </button>
              )}
            </article>
          ))}
        </div>
      )}

      {!compact && data && (
        <div className="business-limitations">
          {data.limitations.map((limitation) => <p key={limitation}>{limitation}</p>)}
        </div>
      )}

      {!compact && data && data.insights.length > 0 && (
        <section className="panel business-followup-panel" aria-label="Ask about business insights">
          <div>
            <h3><MessageCircle size={16} /> Ask a follow-up</h3>
            <p>Ask about calculated findings. Gemma may add evidence-limited context when available.</p>
          </div>
          <form onSubmit={(event) => void askFollowup(event)}>
            <label htmlFor="business-followup-question">Follow-up question</label>
            <div className="business-followup-input-row">
              <input
                id="business-followup-question"
                type="text"
                minLength={5}
                maxLength={1000}
                value={followupQuestion}
                onChange={(event) => setFollowupQuestion(event.target.value)}
                placeholder="What should I review about the revenue trend?"
                required
              />
              <button
                className="eda-generate-button"
                type="submit"
                disabled={!consent || followupQuestion.trim().length < 5 || followupLoading}
              >
                {followupLoading
                  ? <LoaderCircle size={15} className="spin" />
                  : <MessageCircle size={15} />}
                Ask
              </button>
            </div>
          </form>
          {followupError && <p className="business-insights-error" role="alert">{followupError}</p>}
          {followup && (
            <div className="business-followup-answer" role="status">
              <strong>
                {followup.source === 'gemini'
                  ? 'Gemma response'
                  : 'Deterministic evidence summary'}
              </strong>
              <p>{followup.answer}</p>
              <small>
                Evidence: {followup.evidence_ids.map((id) =>
                  evidence.get(id)?.label ?? id,
                ).join(' · ')}
              </small>
              {followup.provider_warning && (
                <small className="business-followup-warning">
                  {followup.provider_warning}
                </small>
              )}
            </div>
          )}
        </section>
      )}
    </section>
  )
}

export default BusinessInsights
