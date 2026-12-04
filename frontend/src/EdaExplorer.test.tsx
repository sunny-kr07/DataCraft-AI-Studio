import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import PlotlyCore from 'plotly.js/lib/core'
import EdaExplorer from './EdaExplorer'

vi.mock('plotly.js/lib/core', () => ({
  default: { register: vi.fn(), downloadImage: vi.fn().mockResolvedValue('data:image/png;base64,') },
}))
vi.mock('plotly.js/lib/bar', () => ({ default: {} }))
vi.mock('plotly.js/lib/scatter', () => ({ default: {} }))
vi.mock('react-plotly.js/factory', () => ({
  default: () => (props: { onInitialized?: (_figure: unknown, graphDiv: HTMLElement) => void }) => {
    props.onInitialized?.({}, document.createElement('div'))
    return <div data-testid="eda-plot" />
  },
}))

const summary = {
  quality_score: 89,
  quality_components: {
    completeness_percent: 98.5,
    duplicate_free_percent: 67.8,
    formula: '70% completeness + 30% duplicate-free rows',
  },
  numeric_summary: [{
    column: 'revenue',
    count: 4,
    min: 10,
    max: 100,
    mean: 37.5,
    median: 20,
    std: 41,
    q1: 17.5,
    q3: 40,
  }],
  categorical_summary: [{
    column: 'region',
    distinct_count: 2,
    top_values: [{ value: 'West', count: 2 }, { value: 'East', count: 2 }],
    top_values_truncated: false,
  }],
  correlations: [{
    column_a: 'revenue',
    column_b: 'orders',
    correlation: 0.98,
  }],
  chart_recommendations: [{
    chart_type: 'bar' as const,
    x_column: 'region',
    y_column: 'revenue',
    reason: 'Compare revenue by region.',
  }],
}

const anomalyResponse = {
  method: '1.5xIQR',
  note: 'Candidates for review, not confirmed data errors.',
  columns: [{
    column: 'revenue',
    anomaly_count: 1,
    anomalies: [{ row_number: 4, value: 100 }],
  }],
}

describe('EDA explorer', () => {
  it('loads deterministic findings and renders a validated chart result', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      if (url.endsWith('/analytics')) return Response.json(summary)
      if (url.endsWith('/anomalies')) return Response.json(anomalyResponse)
      if (url.endsWith('/charts')) {
        return Response.json({
          chart_type: 'bar',
          x_label: 'region',
          y_label: 'sum of revenue',
          points: [{ x: 'West', y: 110 }],
          note: null,
        })
      }
      throw new Error(`Unexpected request: ${url} ${init?.method ?? 'GET'}`)
    })

    render(
      <EdaExplorer
        datasetId="dataset-1"
        columns={[
          { name: 'region', inferred_type: 'text', role: 'category' },
          { name: 'revenue', inferred_type: 'integer', role: 'measure' },
          { name: 'orders', inferred_type: 'integer', role: 'numeric' },
        ]}
      />,
    )

    expect(await screen.findByText('89', { exact: false })).toBeInTheDocument()
    expect(screen.getByText('region × revenue')).toBeInTheDocument()
    expect(screen.getByText(/row 4: 100/)).toBeInTheDocument()

    fireEvent.change(screen.getByRole('combobox', { name: 'Filter field' }), {
      target: { value: 'region' },
    })
    fireEvent.change(screen.getByRole('combobox', { name: 'Filter value' }), {
      target: { value: 'value:West' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Generate chart' }))
    expect(await screen.findByTestId('eda-plot')).toBeInTheDocument()
    expect(screen.getByTestId('chart-data-table')).toHaveTextContent('West')
    fireEvent.click(screen.getByRole('button', { name: 'Download chart' }))
    await waitFor(() => {
      expect(PlotlyCore.downloadImage).toHaveBeenCalledWith(
        expect.any(HTMLElement),
        expect.objectContaining({
          format: 'png',
          filename: 'datacraft-ai-studio-chart',
          width: 1200,
          height: 800,
        }),
      )
    })
    expect(screen.getByRole('button', { name: /export csv/i })).toBeInTheDocument()
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/charts'),
        expect.objectContaining({
          method: 'POST',
          body: expect.stringContaining('"filter_value":"West"'),
        }),
      )
    })
  })
})
