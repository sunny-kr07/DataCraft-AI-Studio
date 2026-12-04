import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { requestJson } from './apiClient'
import { AlertTriangle, BarChart3, Download, LoaderCircle, Sparkles } from 'lucide-react'
import PlotlyCore from 'plotly.js/lib/core'
import BarChart from 'plotly.js/lib/bar'
import ScatterChart from 'plotly.js/lib/scatter'
import createPlotlyComponent from 'react-plotly.js/factory'

PlotlyCore.register([BarChart, ScatterChart])
const Plot = createPlotlyComponent(PlotlyCore)

const API_URL = import.meta.env.VITE_API_URL ?? '/api/v1'

type Column = {
  name: string
  inferred_type: string
  role: string
}

type Summary = {
  quality_score: number
  quality_components: {
    completeness_percent: number
    duplicate_free_percent: number
    formula: string
  }
  numeric_summary: Array<{
    column: string
    count: number
    min: number
    max: number
    mean: number
    median: number
    std: number
    q1: number
    q3: number
  }>
  categorical_summary: Array<{
    column: string
    distinct_count: number
    top_values: Array<{ value: string | number | boolean; count: number }>
    top_values_truncated: boolean
  }>
  correlations: Array<{
    column_a: string
    column_b: string
    correlation: number
  }>
  chart_recommendations: Array<{
    chart_type: ChartType
    x_column: string
    y_column: string
    reason: string
  }>
}

type ChartType = 'bar' | 'line' | 'scatter' | 'histogram'
type Chart = {
  chart_type: ChartType
  x_label: string
  y_label: string
  points: Array<{ x: string | number | null; y: number }>
  note: string | null
}

type AnomalyResponse = {
  method: string
  note: string
  columns: Array<{
    column: string
    anomaly_count: number
    truncated: boolean
    anomalies: Array<{ row_number: number; value: number }>
  }>
}

type Props = {
  datasetId: string
  columns: Column[]
}

async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  return requestJson(`${API_URL}${path}`, init, 'Analytics could not be loaded.')
}

function EdaExplorer({ datasetId, columns }: Props) {
  const numericColumns = useMemo(
    () => columns.filter((column) => ['integer', 'number'].includes(column.inferred_type)),
    [columns],
  )
  const categoricalColumns = useMemo(
    () => columns.filter((column) => ['category', 'text', 'date'].includes(column.role)),
    [columns],
  )
  const [chartType, setChartType] = useState<ChartType>('bar')
  const xOptions = useMemo(() => {
    if (chartType === 'line') return columns.filter((column) => column.role === 'date')
    if (chartType === 'scatter' || chartType === 'histogram') return numericColumns
    return categoricalColumns
  }, [chartType, categoricalColumns, columns, numericColumns])
  const yRequired = chartType === 'line' || chartType === 'scatter'
  const [summary, setSummary] = useState<Summary | null>(null)
  const [anomalies, setAnomalies] = useState<AnomalyResponse | null>(null)
  const [chart, setChart] = useState<Chart | null>(null)
  const [xColumn, setXColumn] = useState(
    categoricalColumns[0]?.name ?? numericColumns[0]?.name ?? '',
  )
  const [yColumn, setYColumn] = useState(numericColumns[0]?.name ?? '')
  const [filterColumn, setFilterColumn] = useState('')
  const [filterValue, setFilterValue] = useState('')
  const [aggregation, setAggregation] = useState<'sum' | 'mean' | 'count'>('sum')
  const [loading, setLoading] = useState(true)
  const [chartLoading, setChartLoading] = useState(false)
  const [chartDownloadLoading, setChartDownloadLoading] = useState(false)
  const [error, setError] = useState('')
  const [chartError, setChartError] = useState('')
  const chartElement = useRef<HTMLElement | null>(null)

  useEffect(() => {
    let cancelled = false
    Promise.all([
      apiRequest<Summary>(`/datasets/${datasetId}/analytics`),
      apiRequest<AnomalyResponse>(`/datasets/${datasetId}/anomalies`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      }),
    ])
      .then(([nextSummary, nextAnomalies]) => {
        if (cancelled) return
        setSummary(nextSummary)
        setAnomalies(nextAnomalies)
      })
      .catch((loadError: unknown) => {
        if (!cancelled) {
          setError(loadError instanceof Error ? loadError.message : 'Analytics could not be loaded.')
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [datasetId])

  const generateChart = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setChartLoading(true)
    setChartError('')
    try {
      const nextChart = await apiRequest<Chart>(
        `/datasets/${datasetId}/charts`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            chart_type: chartType,
            x_column: xColumn,
            y_column: chartType === 'histogram' ? null : yColumn || null,
            aggregation,
            max_points: 100,
            filter_column: filterValue ? filterColumn : null,
            filter_value: filterValue ? filterValue.slice(6) : null,
          }),
        },
      )
      setChart(nextChart)
    } catch (chartLoadError) {
      setChartError(
        chartLoadError instanceof Error ? chartLoadError.message : 'Chart could not be generated.',
      )
    } finally {
      setChartLoading(false)
    }
  }

  const changeChartType = (value: string) => {
    const nextType = value as ChartType
    setChartType(nextType)
    if (nextType === 'scatter' || nextType === 'histogram') {
      const nextX = numericColumns[0]?.name ?? ''
      setXColumn(nextX)
      if (nextType === 'scatter') {
        setYColumn(numericColumns.find((column) => column.name !== nextX)?.name ?? '')
      }
    } else if (nextType === 'line') {
      setXColumn(columns.find((column) => column.role === 'date')?.name ?? '')
      setYColumn(numericColumns[0]?.name ?? '')
    } else {
      setXColumn(categoricalColumns[0]?.name ?? '')
      setYColumn(numericColumns[0]?.name ?? '')
    }
  }

  const applyRecommendation = (recommendation: Summary['chart_recommendations'][number]) => {
    setChartType(recommendation.chart_type)
    setXColumn(recommendation.x_column)
    setYColumn(recommendation.y_column)
  }

  const downloadChartData = () => {
    if (!chart) return
    const csvCell = (value: string | number | null) => {
      const text = String(value ?? '')
      const safeText =
        typeof value === 'string' && /^[\s]*[=+\-@]/.test(text)
          ? `'${text}`
          : text
      return `"${safeText.replaceAll('"', '""')}"`
    }
    const csv = [
      [chart.x_label, chart.y_label].map(csvCell).join(','),
      ...chart.points.map((point) => [point.x, point.y].map(csvCell).join(',')),
    ].join('\r\n')
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = 'datacraft-ai-studio-chart-data.csv'
    anchor.click()
    URL.revokeObjectURL(url)
  }

  const downloadChartImage = async () => {
    if (!chartElement.current) {
      setChartError('The chart is not ready to download yet.')
      return
    }
    setChartDownloadLoading(true)
    setChartError('')
    try {
      await PlotlyCore.downloadImage(chartElement.current, {
        format: 'png',
        filename: 'datacraft-ai-studio-chart',
        width: 1200,
        height: 800,
        scale: 2,
      })
    } catch (downloadError) {
      setChartError(
        downloadError instanceof Error
          ? `Chart image could not be downloaded: ${downloadError.message}`
          : 'Chart image could not be downloaded.',
      )
    } finally {
      setChartDownloadLoading(false)
    }
  }

  const filterOptions = summary?.categorical_summary.find(
    (item) => item.column === filterColumn,
  )

  return (
    <section className="eda-section" id="analytics-explorer">
      <div className="eda-section-heading">
        <div>
          <span className="eda-eyebrow"><BarChart3 size={14} /> EXPLORE YOUR DATA</span>
          <h2>Analytics overview</h2>
          <p>Computed from the active dataset version. No AI-generated metrics.</p>
        </div>
        <span className="computed-badge"><span />DETERMINISTIC</span>
      </div>

      {loading && (
        <div className="loading-panel eda-loading">
          <LoaderCircle size={20} className="spin" /> Calculating analytics…
        </div>
      )}
      {error && <div className="eda-error" role="alert">{error}</div>}

      {summary && (
        <>
          <div className="eda-summary-grid">
            <article className="panel eda-quality-card">
              <span className="eda-card-label">DATA QUALITY SCORE</span>
              <strong className="eda-score">{summary.quality_score}<small>/100</small></strong>
              <p>{summary.quality_components.formula}</p>
              <div className="eda-quality-details">
                <span>Completeness <strong>{summary.quality_components.completeness_percent}%</strong></span>
                <span>Duplicate-free <strong>{summary.quality_components.duplicate_free_percent}%</strong></span>
              </div>
            </article>
            <article className="panel eda-summary-card">
              <span className="eda-card-label">NUMERIC FIELDS</span>
              <strong>{summary.numeric_summary.length}</strong>
              <p>with deterministic descriptive statistics</p>
            </article>
            <article className="panel eda-summary-card">
              <span className="eda-card-label">CORRELATIONS</span>
              <strong>{summary.correlations.length}</strong>
              <p>pairwise Pearson coefficients</p>
            </article>
            <article className="panel eda-summary-card">
              <span className="eda-card-label">ANOMALY CANDIDATES</span>
              <strong>{anomalies?.columns.reduce((total, item) => total + item.anomaly_count, 0) ?? 0}</strong>
              <p>flagged with the 1.5×IQR rule</p>
            </article>
          </div>

          <div className="eda-workbench">
            <section className="panel eda-chart-panel">
              <div className="panel-header eda-panel-header">
                <div><h3>Build a chart</h3><p>Choose validated columns and a chart type</p></div>
              </div>
              <form className="eda-chart-controls" onSubmit={(event) => void generateChart(event)}>
                <label>
                  Chart type
                  <select value={chartType} onChange={(event) => changeChartType(event.target.value)}>
                    <option value="bar">Bar</option>
                    <option value="line">Line</option>
                    <option value="scatter">Scatter</option>
                    <option value="histogram">Histogram</option>
                  </select>
                </label>
                <label>
                  X field
                  <select value={xColumn} onChange={(event) => setXColumn(event.target.value)} required disabled={!xOptions.length}>
                    {xOptions.map((column) => <option key={column.name} value={column.name}>{column.name}</option>)}
                  </select>
                </label>
                {chartType !== 'histogram' && (
                  <label>
                    Y field
                    <select value={yColumn} onChange={(event) => setYColumn(event.target.value)} required={yRequired}>
                      {chartType === 'bar' && <option value="">Count rows</option>}
                      {numericColumns.map((column) => <option key={column.name} value={column.name}>{column.name}</option>)}
                    </select>
                  </label>
                )}
                {chartType === 'bar' && yColumn && (
                  <label>
                    Aggregate
                    <select value={aggregation} onChange={(event) => setAggregation(event.target.value as 'sum' | 'mean' | 'count')}>
                      <option value="sum">Sum</option>
                      <option value="mean">Mean</option>
                      <option value="count">Count</option>
                    </select>
                  </label>
                )}
                <label>
                  Filter field
                  <select
                    value={filterColumn}
                    onChange={(event) => {
                      setFilterColumn(event.target.value)
                      setFilterValue('')
                    }}
                  >
                    <option value="">No filter</option>
                    {summary.categorical_summary.map((item) => (
                      <option key={item.column} value={item.column}>{item.column}</option>
                    ))}
                  </select>
                </label>
                {filterColumn && filterOptions && (
                  <label>
                    Filter value
                    <select value={filterValue} onChange={(event) => setFilterValue(event.target.value)}>
                      <option value="">All values</option>
                      {filterOptions.top_values.map((item) => (
                        <option key={String(item.value)} value={`value:${String(item.value)}`}>
                          {String(item.value)} ({item.count})
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                <button className="eda-generate-button" type="submit" disabled={chartLoading || !xColumn || (yRequired && !yColumn)}>
                  {chartLoading ? <LoaderCircle size={15} className="spin" /> : <Sparkles size={15} />}
                  Generate chart
                </button>
              </form>
              {chartError && <p className="eda-error" role="alert">{chartError}</p>}
              {chart && (
                <div className="eda-chart-result">
                  {filterOptions?.top_values_truncated && filterValue && (
                    <p className="eda-chart-note">Filter options show the 100 most common values.</p>
                  )}
                  <Plot
                    data={[{
                      type: chart.chart_type === 'bar' || chart.chart_type === 'histogram' ? 'bar' : 'scatter',
                      mode: chart.chart_type === 'line' ? 'lines+markers' : 'markers',
                      x: chart.points.map((point) => point.x),
                      y: chart.points.map((point) => point.y),
                      marker: { color: '#2c6651', size: chart.chart_type === 'scatter' ? 8 : undefined },
                      line: { color: '#2c6651', width: 2 },
                      hovertemplate: '%{x}<br>%{y}<extra></extra>',
                    }]}
                    layout={{
                      autosize: true,
                      height: 340,
                      margin: { l: 64, r: 24, t: 16, b: 64 },
                      paper_bgcolor: 'rgba(0,0,0,0)',
                      plot_bgcolor: 'rgba(0,0,0,0)',
                      font: { family: 'Inter, sans-serif', size: 14, color: '#526459' },
                      xaxis: { title: { text: chart.x_label }, gridcolor: '#edf1ee', automargin: true },
                      yaxis: { title: { text: chart.y_label }, gridcolor: '#edf1ee', automargin: true },
                      showlegend: false,
                    }}
                    config={{ displayModeBar: false, responsive: true }}
                    useResizeHandler
                    className="eda-plot"
                    onInitialized={(_figure, graphDiv) => {
                      chartElement.current = graphDiv
                    }}
                  />
                  {chart.note && <p className="eda-chart-note">{chart.note}</p>}
                  <div className="eda-table-heading">
                    <div><strong>Chart data</strong><span>{chart.points.length} plotted points</span></div>
                    <div className="eda-chart-export-actions">
                      <button
                        className="eda-export-button"
                        type="button"
                        onClick={() => void downloadChartImage()}
                        disabled={chartDownloadLoading}
                      >
                        <Download size={13} />
                        {chartDownloadLoading ? 'Preparing…' : 'Download chart'}
                      </button>
                      <button className="eda-export-button" type="button" onClick={downloadChartData}>
                        <Download size={13} /> Export CSV
                      </button>
                    </div>
                  </div>
                  <div className="table-scroll eda-chart-table-scroll">
                    <table className="eda-chart-data-table" data-testid="chart-data-table">
                      <thead><tr><th>{chart.x_label}</th><th>{chart.y_label}</th></tr></thead>
                      <tbody>
                        {chart.points.map((point, index) => (
                          <tr key={`${String(point.x)}-${index}`}>
                            <td>{point.x === null ? '—' : String(point.x)}</td>
                            <td>{point.y.toLocaleString()}</td>
                          </tr>
                        ))}
                        {!chart.points.length && <tr><td className="no-results" colSpan={2}>No chart data matches this selection.</td></tr>}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
              {!chart && !chartError && (
                <div className="eda-chart-empty">Select fields, then generate a chart to explore a relationship.</div>
              )}
            </section>

            <section className="panel eda-findings-panel">
              <div className="panel-header eda-panel-header">
                <div><h3>Review findings</h3><p>Patterns to investigate, not conclusions</p></div>
              </div>
              {summary.chart_recommendations.map((recommendation) => (
                <button
                  className="eda-recommendation"
                  key={`${recommendation.chart_type}-${recommendation.x_column}-${recommendation.y_column}`}
                  onClick={() => applyRecommendation(recommendation)}
                >
                  <Sparkles size={15} />
                  <span><strong>{recommendation.x_column} × {recommendation.y_column}</strong><small>{recommendation.reason}</small></span>
                </button>
              ))}
              {summary.correlations.slice(0, 5).map((correlation) => (
                <div className="eda-correlation" key={`${correlation.column_a}-${correlation.column_b}`}>
                  <span>{correlation.column_a} <small>↔</small> {correlation.column_b}</span>
                  <strong className={correlation.correlation < 0 ? 'negative-correlation' : ''}>
                    {correlation.correlation > 0 ? '+' : ''}{correlation.correlation.toFixed(2)}
                  </strong>
                </div>
              ))}
              {!summary.correlations.length && !summary.chart_recommendations.length && (
                <p className="eda-empty-copy">Add numeric and categorical fields to unlock more comparisons.</p>
              )}
            </section>
          </div>

          <section className="panel eda-statistics-panel">
            <div className="panel-header eda-panel-header">
              <div><h3>Numeric distributions</h3><p>Mean, median, spread, and range for each numeric field</p></div>
            </div>
            <div className="table-scroll">
              <table className="eda-stats-table">
                <thead><tr><th>Field</th><th>Count</th><th>Mean</th><th>Median</th><th>Std. dev.</th><th>Min</th><th>Q1</th><th>Q3</th><th>Max</th></tr></thead>
                <tbody>
                  {summary.numeric_summary.map((item) => (
                    <tr key={item.column}>
                      <th>{item.column}</th><td>{item.count.toLocaleString()}</td>
                      <td>{item.mean.toLocaleString()}</td><td>{item.median.toLocaleString()}</td>
                      <td>{item.std.toLocaleString()}</td><td>{item.min.toLocaleString()}</td>
                      <td>{item.q1.toLocaleString()}</td><td>{item.q3.toLocaleString()}</td>
                      <td>{item.max.toLocaleString()}</td>
                    </tr>
                  ))}
                  {!summary.numeric_summary.length && <tr><td className="no-results" colSpan={9}>No numeric fields in this dataset.</td></tr>}
                </tbody>
              </table>
            </div>
          </section>

          <section className="panel eda-anomalies-panel">
            <div className="panel-header eda-panel-header">
              <div><h3><AlertTriangle size={15} /> Anomaly candidates</h3><p>{anomalies?.note ?? 'Applying the 1.5×IQR rule to numeric fields.'}</p></div>
            </div>
            <div className="eda-anomaly-list">
              {anomalies?.columns.filter((item) => item.anomaly_count > 0).map((item) => (
                <div className="eda-anomaly-row" key={item.column}>
                  <span><strong>{item.column}</strong><small>{item.anomalies.slice(0, 4).map((anomaly) => `row ${anomaly.row_number}: ${anomaly.value}`).join(' · ')}{item.truncated ? ' · Additional matches omitted' : ''}</small></span>
                  <strong>{item.anomaly_count} flagged</strong>
                </div>
              ))}
              {anomalies && anomalies.columns.every((item) => item.anomaly_count === 0) && (
                <p className="eda-empty-copy">No anomaly candidates were detected in the selected numeric columns.</p>
              )}
            </div>
          </section>
        </>
      )}
    </section>
  )
}

export default EdaExplorer
