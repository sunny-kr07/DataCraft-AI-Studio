import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import BusinessInsights from './BusinessInsights'

const response = {
  row_count: 6,
  column_count: 3,
  narrative_generated: false,
  narrative_source: 'deterministic' as const,
  provider_warning: null,
  limitations: ['Descriptive patterns do not establish causes.'],
  insights: [
    {
      id: 'business-trend',
      category: 'trend' as const,
      title: 'revenue trend',
      severity: 'medium' as const,
      summary: 'Revenue decreased between available months.',
      method: 'Monthly sums of valid date and numeric pairs.',
      source_columns: ['order_date', 'revenue'],
      metrics: [
        {
          id: 'business-trend:trend_change_percent',
          label: 'Change',
          value: -12.5,
          unit: '%',
          note: null,
        },
        {
          id: 'business-trend:example_rows',
          label: 'Example row/value pairs',
          value: [
            { row: 17, value: 9.4 },
            { row: 57, value: 3.3 },
          ],
          unit: null,
          note: null,
        },
      ],
      chart: {
        type: 'line' as const,
        x_label: 'Month',
        y_label: 'Sum of revenue',
        points: [
          { label: '2025-01', value: 100 },
          { label: '2025-02', value: 87.5 },
        ],
      },
      explanation: null,
      recommendation: null,
      evidence_ids: ['business-trend:trend_change_percent'],
    },
  ],
}

describe('business insights', () => {
  it('keeps negative and large-magnitude chart values within the chart area', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      Response.json({
        ...response,
        insights: [{
          ...response.insights[0],
          chart: {
            type: 'bar' as const,
            x_label: 'region',
            y_label: 'Net revenue',
            points: [
              { label: 'North America Online', value: 1234567890 },
              { label: 'South America Retail', value: -987654321 },
            ],
          },
        }],
      }),
    )

    render(<BusinessInsights datasetId="dataset-1" activeVersion={1} />)

    const chart = await screen.findByRole('img', {
      name: 'bar chart: Net revenue by region',
    })
    const bars = [...chart.querySelectorAll('.business-chart-bar')]
    expect(bars).toHaveLength(2)
    for (const bar of bars) {
      for (const attribute of ['x', 'y', 'width', 'height']) {
        expect(Number.isFinite(Number(bar.getAttribute(attribute)))).toBe(true)
      }
    }
    expect(chart.querySelectorAll('.business-chart-y-label')).toHaveLength(3)
    expect(chart.querySelectorAll('.business-chart-label')).toHaveLength(2)
  })

  it('loads calculated findings and sends only consented follow-up requests', async () => {
    const onExplore = vi.fn()
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      if (url.endsWith('/business-insights') && !init?.method) {
        return Response.json(response)
      }
      if (url.endsWith('/business-insights/explanations')) {
        return Response.json({
          ...response,
          narrative_generated: true,
          narrative_source: 'gemini',
          insights: [{
            ...response.insights[0],
            explanation: 'A sustained decline can merit a closer review.',
            recommendation: 'Compare the underlying periods and source records.',
          }],
        })
      }
      if (url.endsWith('/business-insights/follow-up')) {
        return Response.json({
          answer: 'The available comparison does not explain the reason for the decline.',
          evidence_ids: ['business-trend:trend_change_percent'],
          source: 'gemini',
          provider_warning: null,
        })
      }
      throw new Error(`Unexpected request: ${url}`)
    })

    render(
      <BusinessInsights
        datasetId="dataset-1"
        activeVersion={2}
        onExplore={onExplore}
      />,
    )

    expect(await screen.findByText('revenue trend')).toBeInTheDocument()
    expect(screen.getByText('-12.5%')).toBeInTheDocument()
    expect(screen.getByText('#17: 9.4 · #57: 3.3')).toBeInTheDocument()
    expect(screen.queryByText(/module 6/i)).not.toBeInTheDocument()
    const chart = screen.getByRole('img', { name: 'line chart: Sum of revenue by Month' })
    expect(chart.querySelector('.business-chart-label')).toHaveTextContent('2025-01')
    expect(chart.querySelectorAll('.business-chart-y-label')).toHaveLength(3)
    expect(chart.querySelector('.business-chart-y-label')).toHaveTextContent('100')
    expect(screen.getByText('Calculated finding')).toBeInTheDocument()
    expect(screen.getByText('Inspect evidence & calculation')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /explain with gemma/i })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: /explore this dataset/i }))
    expect(onExplore).toHaveBeenCalledOnce()

    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(screen.getByRole('button', { name: /explain with gemma/i }))
    expect(await screen.findByText('A sustained decline can merit a closer review.')).toBeInTheDocument()

    fireEvent.change(screen.getByRole('textbox', { name: 'Follow-up question' }), {
      target: { value: 'Why did revenue decrease?' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText(/does not explain the reason/i)).toBeInTheDocument()

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/business-insights/follow-up'),
        expect.objectContaining({
          method: 'POST',
          body: JSON.stringify({
            question: 'Why did revenue decrease?',
            provider_data_consent: true,
          }),
        }),
      )
    })
  })

  it('keeps overview insight cards compact and links to the full findings view', async () => {
    const onViewAll = vi.fn()
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(Response.json(response))

    render(
      <BusinessInsights
        datasetId="dataset-1"
        activeVersion={1}
        compact
        onViewAll={onViewAll}
      />,
    )

    expect(await screen.findByText('revenue trend')).toBeInTheDocument()
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /view all insights/i }))
    expect(onViewAll).toHaveBeenCalledOnce()
  })

  it('surfaces deterministic insight loading errors', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      Response.json(
        { error: { code: 'NOT_FOUND', message: 'Dataset not found.' } },
        { status: 404 },
      ),
    )

    render(<BusinessInsights datasetId="missing" activeVersion={1} />)

    expect(await screen.findByRole('alert')).toHaveTextContent('Dataset not found.')
  })

  it('shows deterministic interpretations after a timeout and offers a retry', async () => {
    let explanationAttempts = 0
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      if (String(input).endsWith('/business-insights') && !init?.method) {
        return Response.json(response)
      }
      if (String(input).endsWith('/business-insights/explanations')) {
        explanationAttempts += 1
        if (explanationAttempts === 1) {
          return Response.json({
            ...response,
            provider_warning: 'The AI provider request timed out.',
            insights: [{
              ...response.insights[0],
              explanation: response.insights[0].summary,
              recommendation: 'Review the source fields before acting.',
            }],
          })
        }
        return Response.json({
          ...response,
          narrative_generated: true,
          narrative_source: 'gemini',
          provider_warning: null,
          insights: [{
            ...response.insights[0],
            explanation: 'A sustained decline can merit a closer review.',
            recommendation: 'Compare the underlying periods and source records.',
          }],
        })
      }
      throw new Error(`Unexpected request: ${String(input)}`)
    })

    render(<BusinessInsights datasetId="dataset-1" activeVersion={1} />)
    expect(await screen.findByText('revenue trend')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(screen.getByRole('button', { name: /explain with gemma/i }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('request timed out')
    expect(alert).toHaveTextContent('Computed findings remain available')
    expect(screen.getByText('Deterministic interpretation · computed summary')).toBeInTheDocument()
    expect(screen.getByText('-12.5%')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /retry explanation/i }))

    expect(await screen.findByText('A sustained decline can merit a closer review.')).toBeInTheDocument()
    expect(explanationAttempts).toBe(2)
  })
})
