import { fireEvent, render, screen, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'

vi.mock('./CompletenessChart', () => ({
  default: () => <div data-testid="completeness-chart" />,
}))

vi.mock('./EdaExplorer', () => ({
  default: () => <section data-testid="eda-explorer" />,
}))

vi.mock('./BusinessInsights', () => ({
  default: () => <section data-testid="business-insights" />,
}))

const dataset = {
  id: 'dataset-1',
  name: 'quarterly',
  original_filename: 'quarterly.csv',
  file_type: 'csv' as const,
  size_bytes: 38,
  row_count: 2,
  column_count: 2,
  original_fingerprint: 'abc123',
  active_version: 1,
  status: 'ready' as const,
  created_at: '2025-03-01T10:00:00Z',
}

const secondDataset = {
  ...dataset,
  id: 'dataset-2',
  name: 'keep-me',
  original_filename: 'keep-me.csv',
}

const profile = {
  row_count: 2,
  column_count: 2,
  missing_cells: 1,
  missing_percent: 25,
  duplicate_rows: 0,
  columns: [
    {
      name: 'region',
      inferred_type: 'text',
      role: 'category',
      missing_count: 0,
      missing_percent: 0,
      distinct_count: 2,
      sample_values: ['West', 'East'],
      most_common: 'West',
    },
    {
      name: 'revenue',
      inferred_type: 'integer',
      role: 'measure',
      missing_count: 1,
      missing_percent: 50,
      distinct_count: 1,
      sample_values: [120],
      statistics: { min: 120, max: 120, mean: 120, median: 120 },
    },
  ],
}

const preview = {
  columns: ['region', 'revenue'],
  rows: [
    { region: 'West', revenue: 120 },
    { region: 'East', revenue: null },
  ],
  row_count: 2,
  limit: 25,
  offset: 0,
}

const authUser = {
  id: 'user-test',
  email: 'analyst@example.test',
  created_at: '2025-03-01T10:00:00Z',
}

function mockAuthenticatedFetch(
  handler: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>,
) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = String(input)
    if (url.endsWith('/auth/me')) return Response.json(authUser)
    if (url.endsWith('/auth/logout')) return Response.json({ logged_out: true })
    return handler(input, init)
  })
}

describe('DataCraft AI Studio workspace', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    sessionStorage.clear()
    localStorage.clear()
    window.history.replaceState({}, '', '/')
  })

  it('shows upload actions and loads the sample dataset through the API', async () => {
    const fetchMock = mockAuthenticatedFetch(async (_input, init) => {
      if (init?.method === 'POST') return Response.json(dataset, { status: 201 })
      if (String(_input).endsWith('/profile')) return Response.json(profile)
      if (String(_input).includes('/preview')) return Response.json(preview)
      return Response.json({ datasets: [] })
    })
    render(<App />)

    expect(await screen.findByText('Bring your data into focus')).toBeInTheDocument()
    expect(document.querySelector('.brand-logo')).toHaveAttribute(
      'src',
      '/datacraft-ai-studio-logo.png',
    )
    fireEvent.click(screen.getByRole('button', { name: /explore sample/i }))

    expect(await screen.findByRole('heading', { name: 'Overview' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Data preview' }))
    expect(await screen.findByText('West', { selector: 'td' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Data quality' }))
    expect(screen.getByText('Exact duplicates')).toBeInTheDocument()
    expect(await screen.findByTestId('completeness-chart')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/datasets'),
      expect.objectContaining({ method: 'POST' }),
    )
  })

  it('surfaces API errors and keeps a retry action available', async () => {
    mockAuthenticatedFetch(async () => Response.json({
      error: {
        code: 'REQUEST_FAILED',
        message: 'API is offline.',
        request_id: 'req-ui-test',
      },
    }, { status: 503 }))
    render(<App />)

    expect(await screen.findByRole('alert')).toHaveTextContent('API is offline.')
    expect(screen.getByRole('alert')).toHaveTextContent('Request ID: req-ui-test')
    expect(await screen.findByRole('button', { name: /choose a file/i })).toBeEnabled()
  })

  it('keeps the fixed navigation sidebar scrollable independently', async () => {
    mockAuthenticatedFetch(async () => Response.json({ datasets: [] }))
    render(<App />)

    const sidebar = await screen.findByRole('complementary')
    expect(getComputedStyle(sidebar).overflowY).toBe('auto')
    expect(getComputedStyle(sidebar).height).toBe('100dvh')
    expect(sidebar).toContainElement(screen.getByRole('navigation', { name: 'Main navigation' }))
  })

  it('offers active CSV export, PDF report, and immutable original downloads', async () => {
    mockAuthenticatedFetch(async (input) => {
      const url = String(input)
      if (url.endsWith('/datasets')) return Response.json({ datasets: [dataset] })
      if (url.endsWith('/profile')) return Response.json(profile)
      if (url.includes('/preview')) return Response.json(preview)
      if (url.includes('/analyst/history')) return Response.json({ analyses: [] })
      return Response.json({})
    })
    render(<App />)

    expect(await screen.findByRole('button', { name: /export active csv/i })).toBeInTheDocument()
    expect(await screen.findByTestId('business-insights')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /download pdf report/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /download original/i })).toBeInTheDocument()
  })

  it('records successful PDF downloads and can redownload a historical version', async () => {
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
    const fetchMock = mockAuthenticatedFetch(async (input) => {
      const url = String(input)
      if (url.endsWith('/datasets')) return Response.json({ datasets: [dataset] })
      if (url.endsWith('/profile')) return Response.json(profile)
      if (url.includes('/preview')) return Response.json(preview)
      if (url.includes('/report.pdf')) return new Response('%PDF-test')
      return Response.json({})
    })
    render(<App />)

    await screen.findByRole('heading', { name: 'Overview' })
    fireEvent.click(screen.getByRole('button', { name: /download pdf report/i }))
    expect(await screen.findByText('PDF report for version 1 downloaded.')).toBeInTheDocument()
    expect(JSON.parse(localStorage.getItem('insightai-report-download-history:user-test') ?? '[]')).toEqual([
      expect.objectContaining({
        dataset_id: dataset.id,
        dataset_name: dataset.name,
        version: 1,
      }),
    ])

    fireEvent.click(screen.getByRole('button', { name: 'Report history' }))
    expect(await screen.findByRole('heading', { name: 'Downloaded reports' })).toBeInTheDocument()
    expect(screen.getByText('quarterly-v1-report.pdf')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /download again/i }))

    expect(await screen.findByText('PDF report for version 1 downloaded again.')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/datasets/dataset-1/report.pdf?version=1'),
      expect.objectContaining({ credentials: 'include' }),
    )
  })

  it('switches among focused views, paginates, and sorts preview rows', async () => {
    const laterPage = {
      columns: preview.columns,
      rows: [{ region: 'South', revenue: 80 }],
      row_count: 26,
      limit: 25,
      offset: 25,
    }
    const fetchMock = mockAuthenticatedFetch(async (input) => {
      const url = String(input)
      if (url.endsWith('/datasets')) return Response.json({ datasets: [dataset] })
      if (url.endsWith('/profile')) return Response.json(profile)
      if (url.includes('offset=25')) return Response.json(laterPage)
      if (url.includes('/preview')) return Response.json({ ...preview, row_count: 26 })
      if (url.includes('/analyst/history')) return Response.json({ analyses: [] })
      return Response.json({})
    })
    render(<App />)

    expect(await screen.findByRole('heading', { name: 'Overview' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Data preview' }))
    const regionSort = await screen.findByRole('button', { name: 'region' })
    fireEvent.click(regionSort)
    expect(regionSort.closest('th')).toHaveAttribute('aria-sort', 'ascending')

    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(await screen.findByText('South', { selector: 'td' })).toBeInTheDocument()
    expect(screen.getByText('Page 2 of 2')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/preview?limit=25&offset=25'),
      expect.objectContaining({ credentials: 'include' }),
    )

    fireEvent.click(screen.getByRole('button', { name: 'AI Analyst' }))
    expect(await screen.findByRole('heading', { name: 'AI Analyst' })).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: /average revenue/i })).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: /revenue grouped by region/i })).toBeInTheDocument()
  })

  it('opens accessible field details with computed profile metrics and sample values', async () => {
    mockAuthenticatedFetch(async (input) => {
      const url = String(input)
      if (url.endsWith('/datasets')) return Response.json({ datasets: [dataset] })
      if (url.endsWith('/profile')) return Response.json(profile)
      if (url.includes('/preview')) return Response.json(preview)
      return Response.json({})
    })
    render(<App />)

    await screen.findByRole('heading', { name: 'Overview' })
    fireEvent.click(screen.getByRole('button', { name: 'Data preview' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Inspect revenue' }))

    const details = screen.getByRole('region', { name: 'revenue column details' })
    expect(details).toHaveTextContent('integer')
    expect(details).toHaveTextContent('measure')
    expect(details).toHaveTextContent('50%')
    expect(details).toHaveTextContent('Distinct values')
    expect(details).toHaveTextContent('Minimum')
    expect(details).toHaveTextContent('Mean')
    expect(details).toHaveTextContent('120')
    expect(details).toHaveTextContent('Sample values')

    fireEvent.click(within(details).getByRole('button', { name: 'Close column details' }))
    expect(screen.queryByRole('region', { name: 'revenue column details' })).not.toBeInTheDocument()
  })

  it('opens deep-linked views and restores navigation from browser history', async () => {
    window.history.replaceState({}, '', `/?dataset=${dataset.id}&view=preview`)
    mockAuthenticatedFetch(async (input) => {
      const url = String(input)
      if (url.endsWith('/datasets')) return Response.json({ datasets: [dataset] })
      if (url.endsWith('/profile')) return Response.json(profile)
      if (url.includes('/preview')) return Response.json(preview)
      if (url.includes('/analyst/history')) return Response.json({ analyses: [] })
      return Response.json({})
    })

    render(<App />)

    expect(await screen.findByRole('heading', { name: 'Data preview' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Data preview' })).toHaveAttribute('aria-current', 'page')

    fireEvent.click(screen.getByRole('button', { name: 'AI Analyst' }))
    expect(await screen.findByRole('heading', { name: 'AI Analyst', level: 1 })).toBeInTheDocument()
    expect(window.location.search).toContain(`dataset=${dataset.id}`)
    expect(window.location.search).toContain('view=analyst')

    fireEvent.click(screen.getByRole('button', { name: 'Analysis history' }))
    expect(await screen.findByRole('heading', { name: 'Analysis history', level: 1 })).toBeInTheDocument()
    expect(window.location.search).toContain('view=history')

    window.history.pushState({}, '', `/?dataset=${dataset.id}&view=quality`)
    fireEvent.popState(window)
    expect(await screen.findByRole('heading', { name: 'Data quality', level: 1 })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Data quality' })).toHaveAttribute('aria-current', 'page')
  })

  it('clears only the active view and keeps saved datasets available', async () => {
    const fetchMock = mockAuthenticatedFetch(async (input) => {
      if (String(input).endsWith('/datasets')) return Response.json({ datasets: [dataset] })
      if (String(input).endsWith('/profile')) return Response.json(profile)
      if (String(input).includes('/preview')) return Response.json(preview)
      return Response.json({})
    })
    const { unmount } = render(<App />)

    expect(await screen.findByText('Total records')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /clear session/i }))
    expect(screen.getByRole('dialog')).toHaveTextContent('Saved datasets and their versions will remain')
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: /^clear session$/i }))

    expect(await screen.findByText('Bring your data into focus')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'quarterly' })).toBeInTheDocument()
    const callsAfterClear = fetchMock.mock.calls.length
    expect(sessionStorage.getItem('insightai-session-cleared')).toBe('true')

    unmount()
    render(<App />)
    expect(await screen.findByText('Bring your data into focus')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'quarterly' })).toBeInTheDocument()
    // A fresh mount re-checks the session (/auth/me) and re-lists datasets.
    expect(fetchMock.mock.calls.length).toBeGreaterThan(callsAfterClear)
    const urls = fetchMock.mock.calls.map(([input]) => String(input))
    expect(urls.filter((url) => url.endsWith('/auth/me'))).toHaveLength(2)
  })

  it('requires typing the dataset name before permanently deleting it', async () => {
    const fetchMock = mockAuthenticatedFetch(async (input, init) => {
      const url = String(input)
      if (url.includes(`/datasets/${dataset.id}`) && init?.method === 'DELETE') {
        return Response.json({ id: dataset.id, deleted: true })
      }
      if (url.endsWith('/datasets')) return Response.json({ datasets: [dataset, secondDataset] })
      if (url.endsWith('/profile')) return Response.json(profile)
      if (url.includes('/preview')) return Response.json(preview)
      if (url.includes('/analyst/history')) return Response.json({ analyses: [] })
      throw new Error(`Unexpected request: ${url} ${init?.method ?? 'GET'}`)
    })
    render(<App />)

    expect(await screen.findByRole('button', { name: 'Delete quarterly' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Delete quarterly' }))

    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveTextContent('all cleaned versions')
    const confirmButton = within(dialog).getByRole('button', { name: /delete permanently/i })
    expect(confirmButton).toBeDisabled()

    fireEvent.change(within(dialog).getByRole('textbox', { name: 'Dataset name' }), {
      target: { value: 'quarterly' },
    })
    expect(confirmButton).toBeEnabled()
    fireEvent.click(confirmButton)

    expect(await screen.findByText(/and its versions, cleaning log, and analysis history were permanently deleted/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Delete quarterly' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'keep-me' })).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining(`/datasets/${dataset.id}`),
      expect.objectContaining({ method: 'DELETE' }),
    )
  })

  it('lets a user preview a cleaning proposal before applying it', async () => {
    const proposal = {
      id: 'operation-1',
      dataset_version_id: 'version-1',
      operation_type: 'fill_missing',
      column_name: 'revenue',
      parameters: { strategy: 'median' },
      status: 'proposed',
      rows_affected: 1,
      cells_affected: 1,
      before_metrics: null,
      after_metrics: null,
      created_at: '2025-03-01T10:00:00Z',
      applied_at: null,
    }
    const approvedProposal = { ...proposal, status: 'approved' }
    const cleaningPreview = {
      before: { row_count: 2, missing_cells: 1, duplicate_rows: 0 },
      after: { row_count: 2, missing_cells: 0, duplicate_rows: 0 },
      before_rows: preview.rows,
      after_rows: [{ region: 'West', revenue: 120 }, { region: 'East', revenue: 120 }],
      operations: [approvedProposal],
      rows_affected: 1,
      cells_affected: 1,
    }
    const fetchMock = mockAuthenticatedFetch(async (input, init) => {
      const url = String(input)
      if (url.endsWith('/datasets')) return Response.json({ datasets: [dataset] })
      if (url.endsWith('/profile')) return Response.json(profile)
      if (url.includes('/preview') && init?.method === 'POST') return Response.json(cleaningPreview)
      if (url.includes('/preview')) return Response.json(preview)
      if (url.endsWith('/cleaning/proposals')) return Response.json({ proposals: [proposal] })
      if (url.endsWith('/approve')) return Response.json(approvedProposal)
      throw new Error(`Unexpected request: ${url}`)
    })
    render(<App />)

    expect(await screen.findByRole('heading', { name: 'Overview' })).toBeInTheDocument()
    const cleaningNavItem = screen.getByRole('button', { name: 'Data cleaning' })
    expect(screen.getByText('WORKSPACE').parentElement).toContainElement(cleaningNavItem)
    fireEvent.click(cleaningNavItem)
    fireEvent.click(screen.getByRole('button', { name: 'Expand cleaning studio' }))
    fireEvent.click(screen.getByRole('button', { name: /find suggestions/i }))

    expect(await screen.findByText('Fill missing values in revenue')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^approve$/i })).toBeDisabled()
    expect(screen.getByText('Preview impact first')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /preview impact/i }))
    expect(await screen.findByText('Before / after preview')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^approve$/i })).toBeEnabled()
    expect(screen.queryByText('Preview impact first')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /^approve$/i }))
    expect(await screen.findByText('approved')).toBeInTheDocument()
    expect(screen.getByText('Missing values')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /apply approved changes/i })).toBeEnabled()
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/cleaning/preview'),
      expect.objectContaining({ method: 'POST' }),
    )
  })
})
