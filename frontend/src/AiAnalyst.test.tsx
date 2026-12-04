import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import AiAnalyst from './AiAnalyst'

describe('AI Analyst', () => {
  it('sends explicit provider consent and renders server-computed evidence', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      if (String(input).endsWith('/analyst/sessions')) {
        return Response.json({ sessions: [] })
      }
      if (String(input).endsWith('/analyst/history')) {
        return Response.json({ analyses: [] })
      }
      return Response.json({
        question: 'What is the total revenue?',
        status: 'answered',
        answer: 'The sum of revenue is 60 (computed from 3 non-missing values).',
        execution: {
          mode: 'tool-based',
          provider: 'google_genai',
          model: 'gemma-4-26b-a4b-it',
          action: 'aggregate',
          latency_ms: 100,
        },
        proposal: {
          action: 'aggregate',
          column: 'revenue',
          other_column: '',
          group_by: '',
          aggregation: 'sum',
          limit: 10,
        },
        result: {
          action: 'aggregate',
          column: 'revenue',
          aggregation: 'sum',
          value: 60,
          non_missing_count: 3,
        },
        evidence: [{
          id: 'e1',
          label: 'Sum of revenue',
          value: 60,
          method: 'aggregate',
          source_columns: ['revenue'],
        }],
        warnings: [],
        analysis_id: 'analysis-1',
        history_saved: true,
        created_at: '2025-01-01T00:00:00Z',
        dataset_version: 2,
      })
    })

    render(<AiAnalyst datasetId="dataset-1" datasetName="quarterly" activeVersion={2} />)

    const question = screen.getByRole('textbox', { name: 'Your question' })
    fireEvent.change(question, { target: { value: 'What is the total revenue?' } })
    fireEvent.change(screen.getByRole('combobox', { name: 'Analysis mode' }), {
      target: { value: 'tool' },
    })
    const submit = screen.getByRole('button', { name: 'Ask Analyst' })
    expect(submit).toBeEnabled()

    fireEvent.click(screen.getByLabelText(/Allow Gemini to help plan/))
    fireEvent.click(screen.getByLabelText(/Save this question and its bounded results/))
    expect(submit).toBeEnabled()
    fireEvent.click(submit)

    expect(await screen.findByText(/sum of revenue is 60/)).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: /What is the total revenue/ })).toBeInTheDocument()
    expect(screen.getByText('Sum of revenue')).toBeInTheDocument()
    expect(screen.getByText('google_genai · gemma-4-26b-a4b-it')).toBeInTheDocument()
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/datasets/dataset-1/analyst'),
        expect.objectContaining({
          method: 'POST',
          body: expect.stringContaining('"provider_data_consent":true'),
        }),
      )
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/analyst'),
        expect.objectContaining({
          body: expect.stringContaining('"mode":"tool"'),
        }),
      )
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/analyst'),
        expect.objectContaining({
          body: expect.stringContaining('"save_history":true'),
        }),
      )
    })
  })

  it('submits a clear local analysis without Gemini consent', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      if (String(input).endsWith('/analyst/sessions')) {
        return Response.json({ sessions: [] })
      }
      if (String(input).endsWith('/analyst/history')) {
        return Response.json({ analyses: [] })
      }
      return Response.json({
        question: 'How many rows are there?',
        status: 'answered',
        answer: 'The active dataset contains 2 rows.',
        execution: {
          mode: 'auto → deterministic',
          provider: 'local Python',
          model: 'deterministic intent rules',
          action: 'row_count',
          latency_ms: 2,
        },
        proposal: { action: 'row_count' },
        result: { action: 'row_count', row_count: 2 },
        evidence: [],
        warnings: [],
        history_saved: false,
      })
    })

    render(<AiAnalyst datasetId="dataset-1" datasetName="quarterly" activeVersion={1} />)
    fireEvent.change(screen.getByRole('textbox', { name: 'Your question' }), {
      target: { value: 'How many rows are there?' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Ask Analyst' }))

    expect(await screen.findByText('The active dataset contains 2 rows.')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/datasets/dataset-1/analyst'),
      expect.objectContaining({
        method: 'POST',
        body: expect.stringContaining('"provider_data_consent":false'),
      }),
    )
  })

  it('renders a local result when the provider is unavailable', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      if (String(input).endsWith('/analyst/sessions')) {
        return Response.json({ sessions: [] })
      }
      if (String(input).endsWith('/analyst/history')) {
        return Response.json({ analyses: [] })
      }
      return Response.json({
        question: 'How many rows are there?',
        status: 'answered',
        answer: 'The active dataset contains 2 rows.',
        execution: {
          mode: 'deterministic fallback',
          provider: 'local Python',
          model: 'deterministic intent rules',
          action: 'row_count',
          latency_ms: 2,
        },
        proposal: { action: 'row_count' },
        result: { action: 'row_count', row_count: 2 },
        evidence: [{
          id: 'e1',
          label: 'Row count',
          value: 2,
          method: 'row_count',
          source_columns: [],
        }],
        warnings: ['AI planning is unavailable; this question was routed locally.'],
        history_saved: false,
      })
    })
    render(<AiAnalyst datasetId="dataset-1" datasetName="quarterly" activeVersion={1} />)
    fireEvent.change(screen.getByRole('textbox', { name: 'Your question' }), {
      target: { value: 'How many rows are there?' },
    })
    fireEvent.click(screen.getByLabelText(/Allow Gemini to help plan/))
    fireEvent.click(screen.getByRole('button', { name: 'Ask Analyst' }))

    expect(await screen.findByText('The active dataset contains 2 rows.')).toBeInTheDocument()
    expect(await screen.findByText(/AI planning is unavailable/)).toBeInTheDocument()
    expect(screen.getByText('local Python · deterministic intent rules')).toBeInTheDocument()
  })

  it('reopens a saved analysis from local history', async () => {
    const savedResponse = {
      question: 'How many rows are there?',
      status: 'answered',
      answer: 'The dataset contains 2 rows.',
      execution: {
        mode: 'tool-based',
        provider: 'google_genai',
        model: 'gemma-4-26b-a4b-it',
        action: 'row_count',
        latency_ms: 20,
      },
      proposal: { action: 'row_count' },
      result: { action: 'row_count', row_count: 2 },
      evidence: [],
      warnings: [],
      analysis_id: 'analysis-1',
      history_saved: true,
      created_at: '2025-01-01T00:00:00Z',
      dataset_version: 1,
    }
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      if (String(input).endsWith('/analyst/sessions')) {
        return Response.json({ sessions: [] })
      }
      if (String(input).endsWith('/analyst/history')) {
        return Response.json({
          analyses: [{
            id: 'analysis-1',
            question: 'How many rows are there?',
            requested_mode: 'tool',
            status: 'answered',
            answer: savedResponse.answer,
            execution_mode: 'tool-based',
            dataset_version_id: 'version-1',
            dataset_version: 1,
            created_at: savedResponse.created_at,
          }],
        })
      }
      return Response.json(savedResponse)
    })

    render(<AiAnalyst datasetId="dataset-1" datasetName="quarterly" activeVersion={1} />)
    fireEvent.click(await screen.findByRole('button', { name: /How many rows are there/ }))

    expect(await screen.findByText('The dataset contains 2 rows.')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/analyst/history/analysis-1'),
      expect.objectContaining({ credentials: 'include' }),
    )
  })

  it('searches and filters saved analyses on the dedicated history view', async () => {
    const savedResponse = {
      question: 'Show regions with revenue',
      status: 'answered',
      answer: 'The query returned two regions.',
      execution: {
        mode: 'sql',
        provider: 'google_genai',
        model: 'gemma-4-26b-a4b-it',
        action: 'read_only_query',
        latency_ms: 20,
      },
      proposal: { sql: 'SELECT region, revenue FROM active_dataset' },
      result: { columns: ['region', 'revenue'], rows: [], row_count: 2 },
      evidence: [],
      warnings: [],
      analysis_id: 'analysis-sql',
      history_saved: true,
      created_at: '2025-01-02T00:00:00Z',
      dataset_version: 2,
    }
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input)
      if (url.endsWith('/analyst/sessions')) {
        return Response.json({ sessions: [] })
      }
      if (url.endsWith('/analyst/history')) {
        return Response.json({
          analyses: [
            {
              id: 'analysis-sql',
              question: 'Show regions with revenue',
              requested_mode: 'sql',
              status: 'answered',
              answer: savedResponse.answer,
              execution_mode: 'sql',
              dataset_version_id: 'version-2',
              dataset_version: 2,
              created_at: savedResponse.created_at,
            },
            {
              id: 'analysis-tool',
              question: 'What is average revenue?',
              requested_mode: 'tool',
              status: 'answered',
              answer: 'Average revenue is 50.',
              execution_mode: 'tool-based',
              dataset_version_id: 'version-1',
              dataset_version: 1,
              created_at: '2025-01-01T00:00:00Z',
            },
          ],
        })
      }
      return Response.json(savedResponse)
    })

    render(
      <AiAnalyst
        datasetId="dataset-1"
        datasetName="quarterly"
        activeVersion={2}
        historyOnly
      />,
    )

    expect(await screen.findByRole('heading', { name: 'Analysis history' })).toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: 'Your question' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /What is average revenue/ })).toBeInTheDocument()
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search saved analyses' }), {
      target: { value: 'average' },
    })
    expect(screen.getByRole('button', { name: /What is average revenue/ })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Show regions with revenue/ })).not.toBeInTheDocument()
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search saved analyses' }), {
      target: { value: '' },
    })
    fireEvent.change(screen.getByRole('combobox', { name: 'Filter saved analyses by mode' }), {
      target: { value: 'sql' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Show regions with revenue/ }))

    expect(await screen.findByText('The query returned two regions.')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/analyst/history/analysis-sql'),
      expect.objectContaining({ credentials: 'include' }),
    )
  })

  it('renders validated SQL results and shows query details', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      if (String(input).endsWith('/analyst/sessions')) {
        return Response.json({ sessions: [] })
      }
      if (String(input).endsWith('/analyst/history')) {
        return Response.json({ analyses: [] })
      }
      return Response.json({
        question: 'What are the rows?',
        status: 'answered',
        answer: 'The validated SQL query returned 2 result rows.',
        execution: {
          mode: 'sql',
          provider: 'google_genai',
          model: 'gemma-4-26b-a4b-it',
          action: 'read_only_query',
          latency_ms: 120,
        },
        proposal: { sql: 'SELECT region FROM active_dataset LIMIT 501' },
        result: {
          columns: ['region'],
          rows: [{ region: 'West' }, { region: 'East' }],
          row_count: 2,
          truncated: false,
          executed_sql: 'SELECT region FROM active_dataset LIMIT 501',
        },
        evidence: [{
          id: 'e1',
          label: 'Read-only DuckDB result',
          value: { row_count: 2, truncated: false, columns: ['region'] },
          method: 'DuckDB',
          source_columns: ['region'],
        }],
        warnings: ['SQL ran against the active dataset only.'],
      })
    })
    render(<AiAnalyst datasetId="dataset-1" datasetName="quarterly" activeVersion={1} />)
    fireEvent.change(screen.getByRole('combobox', { name: 'Analysis mode' }), {
      target: { value: 'sql' },
    })
    fireEvent.change(screen.getByRole('textbox', { name: 'Your question' }), {
      target: { value: 'What are the regions?' },
    })
    fireEvent.click(screen.getByLabelText(/Allow Gemini to help plan/))
    fireEvent.click(screen.getByRole('button', { name: 'Ask Analyst' }))

    expect(await screen.findByTestId('sql-results-table')).toHaveTextContent('West')
    expect(screen.getByText('Read-only DuckDB result')).toBeInTheDocument()
  })

  it('creates a named session, persists turns, and discloses bounded provider context', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      if (url.endsWith('/analyst/sessions') && init?.method === 'POST') {
        return Response.json({
          id: 'session-1',
          title: 'Quarterly follow-up',
          created_at: '2025-01-01T00:00:00Z',
          updated_at: '2025-01-01T00:00:00Z',
          message_count: 0,
        }, { status: 201 })
      }
      if (url.endsWith('/analyst/sessions')) {
        return Response.json({ sessions: [] })
      }
      if (url.endsWith('/analyst/history')) {
        return Response.json({ analyses: [] })
      }
      return Response.json({
        question: 'How many rows are there?',
        status: 'answered',
        answer: 'The active dataset contains 2 rows.',
        execution: {
          mode: 'tool-based',
          provider: 'google_genai',
          model: 'test-gemma',
          action: 'row_count',
          latency_ms: 10,
        },
        proposal: { action: 'row_count' },
        result: { action: 'row_count', row_count: 2 },
        evidence: [],
        warnings: [],
        analysis_id: 'analysis-session-1',
        history_saved: true,
        created_at: '2025-01-01T00:01:00Z',
        dataset_version: 1,
        session_id: 'session-1',
      })
    })

    render(<AiAnalyst datasetId="dataset-1" datasetName="quarterly" activeVersion={1} />)
    fireEvent.change(screen.getByRole('textbox', { name: 'New session title' }), {
      target: { value: 'Quarterly follow-up' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'New session' }))

    await waitFor(() => {
      expect(screen.getByRole('combobox', { name: 'Analyst session' }))
        .toHaveValue('session-1')
    })
    expect(screen.getByText(/up to five recent session questions and bounded answers/))
      .toBeInTheDocument()
    fireEvent.change(screen.getByRole('textbox', { name: 'Your question' }), {
      target: { value: 'How many rows are there?' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Ask Analyst' }))

    await waitFor(() => {
      expect(screen.getByLabelText('Conversation transcript')).toHaveTextContent(
        'The active dataset contains 2 rows.',
      )
    })
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/datasets/dataset-1/analyst'),
        expect.objectContaining({
          method: 'POST',
          body: expect.stringContaining('"session_id":"session-1"'),
        }),
      )
    })
  })
})
