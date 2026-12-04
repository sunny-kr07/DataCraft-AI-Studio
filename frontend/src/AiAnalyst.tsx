import { useEffect, useState, type FormEvent } from 'react'
import {
  Bot,
  CheckCircle2,
  ChevronDown,
  CircleAlert,
  History,
  LoaderCircle,
  MessageSquareText,
  Plus,
  Search,
  Send,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import { requestJson } from './apiClient'

const API_URL = import.meta.env.VITE_API_URL ?? '/api/v1'

type AnalystResponse = {
  question: string
  status: 'answered' | 'unsupported' | 'blocked'
  answer: string
  execution: {
    mode: string
    provider: string
    model: string
    action: string
    latency_ms: number
  }
  proposal: Record<string, unknown>
  result: Record<string, unknown> | null
  evidence: Array<{
    id: string
    label: string
    value: unknown
    method: string
    source_columns: string[]
  }>
  warnings: string[]
  analysis_id: string | null
  history_saved: boolean
  created_at: string | null
  dataset_version?: number | null
  session_id?: string | null
}

type AnalystSession = {
  id: string
  title: string
  created_at: string
  updated_at: string
  message_count: number
}

type AnalystSessionMessage = {
  id: string
  question: string
  requested_mode: 'auto' | 'tool' | 'sql'
  status: 'answered' | 'unsupported' | 'blocked'
  response: AnalystResponse
  dataset_version: number
  created_at: string
}

type AnalystHistoryItem = {
  id: string
  question: string
  requested_mode: 'auto' | 'tool' | 'sql'
  status: 'answered' | 'unsupported' | 'blocked'
  answer: string
  execution_mode: string
  dataset_version_id: string
  dataset_version: number
  created_at: string
}

type Props = {
  datasetId: string
  datasetName: string
  activeVersion: number
  columns?: Array<{ name: string; inferred_type: string; role: string }>
  historyOnly?: boolean
}

async function askAnalyst(
  datasetId: string,
  question: string,
  mode: 'auto' | 'tool' | 'sql',
  saveHistory: boolean,
  providerConsent: boolean,
  sessionId: string | null,
): Promise<AnalystResponse> {
  return requestJson(
    `${API_URL}/datasets/${datasetId}/analyst`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
      question,
      provider_data_consent: providerConsent,
      mode,
      save_history: saveHistory,
      session_id: sessionId,
      }),
    },
    'The AI Analyst could not answer this question.',
  )
}

async function loadAnalystSessions(datasetId: string): Promise<AnalystSession[]> {
  const payload: unknown = await requestJson(
    `${API_URL}/datasets/${datasetId}/analyst/sessions`,
    undefined,
    'Analyst sessions could not be loaded.',
  )
  if (typeof payload !== 'object' || payload === null ||
      !('sessions' in payload) || !Array.isArray(payload.sessions)) {
    throw new Error('Analyst sessions returned an invalid response.')
  }
  return payload.sessions as AnalystSession[]
}

async function loadAnalystSession(
  datasetId: string,
  sessionId: string,
): Promise<{ session: AnalystSession; messages: AnalystSessionMessage[] }> {
  const payload: unknown = await requestJson(
    `${API_URL}/datasets/${datasetId}/analyst/sessions/${sessionId}`,
    undefined,
    'This Analyst session could not be loaded.',
  )
  if (typeof payload !== 'object' || payload === null ||
      !('messages' in payload) || !Array.isArray(payload.messages)) {
    throw new Error('Analyst session returned an invalid response.')
  }
  return payload as { session: AnalystSession; messages: AnalystSessionMessage[] }
}

function mergeSessions(
  current: AnalystSession[],
  incoming: AnalystSession[],
): AnalystSession[] {
  const sessionsById = new Map(current.map((session) => [session.id, session]))
  incoming.forEach((session) => sessionsById.set(session.id, session))
  return [...sessionsById.values()].sort((first, second) =>
    second.updated_at.localeCompare(first.updated_at),
  )
}

async function loadAnalystHistory(datasetId: string): Promise<AnalystHistoryItem[]> {
  const payload: unknown = await requestJson(
    `${API_URL}/datasets/${datasetId}/analyst/history`,
    undefined,
    'Analysis history could not be loaded.',
  )
  if (typeof payload !== 'object' || payload === null || !('analyses' in payload) ||
      !Array.isArray(payload.analyses)) {
    throw new Error('Analysis history returned an invalid response.')
  }
  return payload.analyses as AnalystHistoryItem[]
}

function displayValue(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'number') return value.toLocaleString()
  if (typeof value === 'string' || typeof value === 'boolean') return String(value)
  return JSON.stringify(value)
}

function AiAnalyst({
  datasetId,
  datasetName,
  activeVersion,
  columns = [],
  historyOnly = false,
}: Props) {
  const [question, setQuestion] = useState('')
  const [mode, setMode] = useState<'auto' | 'tool' | 'sql'>('auto')
  const [providerConsent, setProviderConsent] = useState(false)
  const [saveHistory, setSaveHistory] = useState(false)
  const [sessions, setSessions] = useState<AnalystSession[]>([])
  const [sessionId, setSessionId] = useState('')
  const [sessionTitle, setSessionTitle] = useState('Analysis session')
  const [sessionMessages, setSessionMessages] = useState<AnalystSessionMessage[]>([])
  const [isLoadingSession, setIsLoadingSession] = useState(false)
  const [isCreatingSession, setIsCreatingSession] = useState(false)
  const [response, setResponse] = useState<AnalystResponse | null>(null)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [historyState, setHistoryState] = useState<{
    datasetId: string
    items: AnalystHistoryItem[]
  }>({ datasetId, items: [] })
  const [historyErrorState, setHistoryErrorState] = useState({
    datasetId,
    message: '',
  })
  const [loadingHistoryId, setLoadingHistoryId] = useState<string | null>(null)
  const [historySearch, setHistorySearch] = useState('')
  const [historyMode, setHistoryMode] = useState<'all' | 'auto' | 'tool' | 'sql'>('all')
  const [error, setError] = useState('')
  const history =
    historyState.datasetId === datasetId ? historyState.items : []
  const historyError =
    historyErrorState.datasetId === datasetId ? historyErrorState.message : ''
  const visibleHistory = history.filter((item) => {
    const matchesSearch = `${item.question} ${item.answer}`.toLowerCase()
      .includes(historySearch.trim().toLowerCase())
    return matchesSearch && (historyMode === 'all' || item.requested_mode === historyMode)
  })

  useEffect(() => {
    let active = true
    loadAnalystHistory(datasetId)
      .then((items) => {
        if (active) setHistoryState({ datasetId, items })
      })
      .catch((historyLoadError: unknown) => {
        if (active) {
          setHistoryErrorState({
            datasetId,
            message: historyLoadError instanceof Error
              ? historyLoadError.message
              : 'Analysis history could not be loaded.',
          })
        }
      })
    return () => {
      active = false
    }
  }, [datasetId])

  useEffect(() => {
    let active = true
    loadAnalystSessions(datasetId)
      .then((items) => {
        if (active) setSessions((current) => mergeSessions(current, items))
      })
      .catch((sessionLoadError: unknown) => {
        if (active) {
          setError(sessionLoadError instanceof Error
            ? sessionLoadError.message
            : 'Analyst sessions could not be loaded.')
        }
      })
    return () => {
      active = false
    }
  }, [datasetId])

  const selectSession = async (nextSessionId: string) => {
    setSessionId(nextSessionId)
    setError('')
    setSessionMessages([])
    setResponse(null)
    if (!nextSessionId) {
      return
    }
    setIsLoadingSession(true)
    try {
      const detail = await loadAnalystSession(datasetId, nextSessionId)
      setSessionMessages(detail.messages)
      setResponse(detail.messages.at(-1)?.response ?? null)
    } catch (sessionLoadError) {
      setSessionId('')
      setError(sessionLoadError instanceof Error
        ? sessionLoadError.message
        : 'This Analyst session could not be loaded.')
    } finally {
      setIsLoadingSession(false)
    }
  }

  const createSession = async () => {
    const title = sessionTitle.trim()
    if (!title) return
    setIsCreatingSession(true)
    setError('')
    try {
      const created: unknown = await requestJson(
        `${API_URL}/datasets/${datasetId}/analyst/sessions`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title }),
        },
        'A new Analyst session could not be created.',
      )
      const newSession = created as AnalystSession
      setSessions((current) => [newSession, ...current.filter((item) => item.id !== newSession.id)])
      setSessionTitle('')
      setSessionId(newSession.id)
      setSessionMessages([])
      setResponse(null)
    } catch (sessionCreateError) {
      setError(sessionCreateError instanceof Error
        ? sessionCreateError.message
        : 'A new Analyst session could not be created.')
    } finally {
      setIsCreatingSession(false)
    }
  }

  const submitQuestion = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (question.trim().length < 5) return
    setIsSubmitting(true)
    setError('')
    setResponse(null)
    try {
      const analysis = await askAnalyst(
        datasetId,
        question.trim(),
        mode,
        saveHistory,
        providerConsent,
        sessionId || null,
      )
      setResponse(analysis)
      if (sessionId && analysis.history_saved) {
        setSessionMessages((current) => [
          ...current,
          {
            id: analysis.analysis_id ?? `${Date.now()}`,
            question: analysis.question,
            requested_mode: mode,
            status: analysis.status,
            response: analysis,
            dataset_version: analysis.dataset_version ?? activeVersion,
            created_at: analysis.created_at ?? new Date().toISOString(),
          },
        ])
        void loadAnalystSessions(datasetId)
          .then((items) => setSessions((current) => mergeSessions(current, items)))
          .catch(() => {
            setError('The answer was saved, but the session list could not be refreshed.')
          })
      }
      if (analysis.history_saved && analysis.analysis_id && analysis.created_at) {
        const newEntry: AnalystHistoryItem = {
          id: analysis.analysis_id,
          question: analysis.question,
          requested_mode: mode,
          status: analysis.status,
          answer: analysis.answer,
          execution_mode: analysis.execution.mode,
          dataset_version_id: '',
          dataset_version: analysis.dataset_version ?? activeVersion,
          created_at: analysis.created_at,
        }
        setHistoryState((current) => ({
          datasetId,
          items: [
            newEntry,
            ...(current.datasetId === datasetId ? current.items : [])
              .filter((item) => item.id !== newEntry.id),
          ].slice(0, 20),
        }))
      }
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : 'The AI Analyst could not answer this question.',
      )
    } finally {
      setIsSubmitting(false)
    }
  }

  const reopenAnalysis = async (analysisId: string) => {
    setLoadingHistoryId(analysisId)
    setHistoryErrorState({ datasetId, message: '' })
    try {
      const payload: unknown = await requestJson(
        `${API_URL}/datasets/${datasetId}/analyst/history/${analysisId}`,
        undefined,
        'This analysis could not be reopened.',
      )
      setResponse(payload as AnalystResponse)
    } catch (historyLoadError) {
      setHistoryErrorState({
        datasetId,
        message: historyLoadError instanceof Error
          ? historyLoadError.message
          : 'This analysis could not be reopened.',
      })
    } finally {
      setLoadingHistoryId(null)
    }
  }

  const applySuggestion = (suggestion: string) => {
    setQuestion(suggestion)
  }

  const groupResults = response?.result?.groups
  const groups = Array.isArray(groupResults)
    ? groupResults.filter(
        (item): item is Record<string, unknown> =>
          typeof item === 'object' && item !== null,
      )
    : []
  const sqlColumns = Array.isArray(response?.result?.columns)
    ? response.result.columns.filter((column): column is string => typeof column === 'string')
    : []
  const sqlRows = Array.isArray(response?.result?.rows)
    ? response.result.rows.filter(
        (row): row is Record<string, unknown> =>
          typeof row === 'object' && row !== null,
      )
    : []
  const numericColumn = columns.find((column) =>
    ['integer', 'number'].includes(column.inferred_type),
  )
  const groupColumn = columns.find((column) =>
    ['category', 'text', 'date'].includes(column.role),
  )
  const suggestedQuestions = [
    'How many rows are in this dataset?',
    numericColumn
      ? `What is the average ${numericColumn.name}?`
      : columns[0]
        ? `Summarize ${columns[0].name}`
        : 'Which columns are available?',
    numericColumn && groupColumn
      ? `Show ${numericColumn.name} grouped by ${groupColumn.name}`
      : 'Which values appear most often?',
  ]

  return (
    <section className="analyst-section" id="ai-analyst">
      {historyOnly ? (
        <div className="analyst-heading">
          <div>
            <span className="eda-eyebrow"><History size={14} /> SAVED RESULTS</span>
            <h2>Analysis history</h2>
            <p>Search saved questions and reopen their evidence and computed results.</p>
          </div>
          <span className="analyst-context"><ShieldCheck size={14} /> {datasetName}</span>
        </div>
      ) : <div className="analyst-heading">
        <div>
          <span className="eda-eyebrow"><Sparkles size={14} /> ASK YOUR DATA</span>
          <h2>AI Analyst</h2>
          <p>Clear questions run through local Python; Gemma helps interpret less direct requests, and validated tools or DuckDB compute every result.</p>
        </div>
        <span className="analyst-context"><ShieldCheck size={14} /> {datasetName} · v{activeVersion}</span>
      </div>}

      {(!historyOnly || response !== null) && <div className="analyst-layout">
        {!historyOnly && <section className="panel analyst-chat-panel">
          <div className="analyst-mode-bar">
            <span className="analyst-mode-dot" />
            <label className="analyst-mode-select">
              <span>Analysis mode</span>
              <select
                aria-label="Analysis mode"
                value={mode}
                onChange={(event) => setMode(event.target.value as 'auto' | 'tool' | 'sql')}
              >
                <option value="auto">Auto</option>
                <option value="tool">Tool-based</option>
                <option value="sql">SQL</option>
              </select>
            </label>
            <span className="analyst-mode-description">
              {mode === 'auto' && <small>Tools first, validated SQL fallback</small>}
              {mode === 'tool' && <small>Allowlisted deterministic tools</small>}
              {mode === 'sql' && <small>Read-only DuckDB query</small>}
            </span>
            <Bot size={17} />
          </div>
          <div className="analyst-session-controls">
            <label>
              <span><MessageSquareText size={14} /> Conversation</span>
              <select
                aria-label="Analyst session"
                value={sessionId}
                onChange={(event) => void selectSession(event.target.value)}
                disabled={isLoadingSession || isSubmitting}
              >
                <option value="">One-off analysis</option>
                {sessions.map((session) => (
                  <option value={session.id} key={session.id}>
                    {session.title} · {session.message_count}
                  </option>
                ))}
              </select>
            </label>
            <div className="analyst-new-session">
              <input
                aria-label="New session title"
                value={sessionTitle}
                onChange={(event) => setSessionTitle(event.target.value)}
                placeholder="Name this conversation"
                maxLength={100}
              />
              <button
                type="button"
                onClick={() => void createSession()}
                disabled={!sessionTitle.trim() || isCreatingSession || isSubmitting}
              >
                {isCreatingSession
                  ? <LoaderCircle size={14} className="spin" />
                  : <Plus size={14} />}
                New session
              </button>
            </div>
          </div>
          {sessionId && (
            <div className="analyst-session-note">
              Turns in this conversation are saved automatically on this server.
              Up to 100 recent turns are shown; up to five recent Q&amp;A are used
              as context when provider consent is enabled.
            </div>
          )}
          {sessionId && sessionMessages.length > 0 && (
            <div className="analyst-transcript" aria-label="Conversation transcript">
              {sessionMessages.map((message) => (
                <article className="analyst-transcript-turn" key={message.id}>
                  <div>
                    <strong>You</strong>
                    <p>{message.question}</p>
                  </div>
                  <div>
                    <strong>Analyst · v{message.dataset_version}</strong>
                    <p>{message.response.answer}</p>
                  </div>
                </article>
              ))}
            </div>
          )}
          {isLoadingSession && (
            <div className="analyst-session-loading">
              <LoaderCircle size={15} className="spin" /> Loading conversation…
            </div>
          )}
          <div className="analyst-suggestions">
            <span>Try asking</span>
            {suggestedQuestions.map((suggestion) => (
              <button
                type="button"
                key={suggestion}
                onClick={() => applySuggestion(suggestion)}
              >
                {suggestion}
              </button>
            ))}
          </div>
          <form className="analyst-composer" onSubmit={(event) => void submitQuestion(event)}>
            <label htmlFor="analyst-question">Your question</label>
            <textarea
              id="analyst-question"
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              placeholder="Ask a question about this dataset…"
              minLength={5}
              maxLength={2000}
              rows={3}
              required
            />
            <div className="analyst-consent">
              <input
                id="analyst-provider-consent"
                type="checkbox"
                checked={providerConsent}
                onChange={(event) => setProviderConsent(event.target.checked)}
              />
              <label htmlFor="analyst-provider-consent">
                {sessionId
                  ? 'Allow Gemini to help plan questions that cannot be handled locally. If enabled, my current question, column names/types, and up to five recent session questions and bounded answers (which may contain computed results) may be sent; dataset rows are not attached. Clear supported questions can run locally without consent.'
                  : 'Allow Gemini to help plan questions that cannot be handled locally. If enabled, my question and column names/types may be sent; dataset rows are not attached. Clear supported questions can run locally without consent.'}
              </label>
            </div>
            {!sessionId && <div className="analyst-consent">
              <input
                id="analyst-history-consent"
                type="checkbox"
                checked={saveHistory}
                onChange={(event) => setSaveHistory(event.target.checked)}
              />
              <label htmlFor="analyst-history-consent">
                Save this question and its bounded results in local analysis history so it can be reopened later.
              </label>
            </div>}
            <div className="analyst-submit-row">
              <span><ShieldCheck size={13} /> Your data stays on this server</span>
              <button
                className="eda-generate-button"
                type="submit"
                disabled={question.trim().length < 5 || isSubmitting}
              >
                {isSubmitting
                  ? <LoaderCircle size={15} className="spin" />
                  : <Send size={14} />}
                Ask Analyst
              </button>
            </div>
          </form>
          {error && (
            <div className="analyst-error" role="alert">
              <CircleAlert size={16} /><span>{error}</span>
            </div>
          )}
        </section>}

        <section className="panel analyst-response-panel" aria-live="polite">
          {!response && !isSubmitting && (
            <div className="analyst-empty">
              <div><Sparkles size={19} /></div>
              <strong>Evidence-backed answers</strong>
              <p>Ask a supported question to see the chosen tool, computed result, and calculation evidence.</p>
            </div>
          )}
          {isSubmitting && (
            <div className="analyst-empty">
              <LoaderCircle size={21} className="spin" />
              <strong>Analyzing your question</strong>
              <p>Gemma is choosing a tool; the calculation runs locally on the active dataset.</p>
            </div>
          )}
          {response && (
            <div className="analyst-result">
              <div className={`analyst-result-status ${response.status === 'answered' ? 'is-answered' : 'is-unsupported'}`}>
                {response.status === 'answered' ? <CheckCircle2 size={15} /> : <CircleAlert size={15} />}
                {response.status === 'answered'
                  ? 'Computed answer'
                  : response.status === 'blocked'
                    ? 'SQL blocked'
                    : 'Unsupported question'}
              </div>
              <p className="analyst-question-echo">{response.question}</p>
              <p className="analyst-answer">{response.answer}</p>
              {response.evidence.map((item) => (
                <article className="analyst-evidence" key={item.id}>
                  <div className="analyst-evidence-heading">
                    <strong>{item.label}</strong>
                    <span>{item.method}</span>
                  </div>
                  <div className="analyst-evidence-value">
                    {displayValue(item.value)}
                  </div>
                  <small>Source fields: {item.source_columns.join(', ') || 'dataset row count'}</small>
                </article>
              ))}
              {groups.length > 0 && (
                <div className="table-scroll analyst-groups-scroll">
                  <table className="analyst-groups-table">
                    <thead><tr><th>Group</th><th>Computed value</th></tr></thead>
                    <tbody>
                      {groups.map((item, index) => (
                        <tr key={`${String(item.group)}-${index}`}>
                          <td>{displayValue(item.group)}</td>
                          <td>{displayValue(item.value)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {sqlColumns.length > 0 && (
                <div className="table-scroll analyst-groups-scroll">
                  <table className="analyst-groups-table" data-testid="sql-results-table">
                    <thead><tr>{sqlColumns.map((column) => <th key={column}>{column}</th>)}</tr></thead>
                    <tbody>
                      {sqlRows.map((row, index) => (
                        <tr key={index}>
                          {sqlColumns.map((column) => <td key={column}>{displayValue(row[column])}</td>)}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {response.warnings.map((warning) => (
                <p className="analyst-warning" key={warning}><CircleAlert size={13} />{warning}</p>
              ))}
              <details className="analyst-inspector">
                <summary>Execution details <ChevronDown size={14} /></summary>
                <dl>
                  <div><dt>Mode</dt><dd>{response.execution.mode}</dd></div>
                  <div><dt>Provider</dt><dd>{response.execution.provider} · {response.execution.model}</dd></div>
                  <div><dt>Selected tool</dt><dd>{response.execution.action}</dd></div>
                  <div><dt>Latency</dt><dd>{response.execution.latency_ms.toLocaleString()} ms</dd></div>
                  {typeof response.proposal.sql === 'string' && (
                    <div className="analyst-sql-proposal">
                      <dt>SQL proposal</dt>
                      <dd><pre>{response.proposal.sql}</pre></dd>
                    </div>
                  )}
                  {typeof response.proposal.sql !== 'string' && (
                    <div><dt>Tool proposal</dt><dd>{displayValue(response.proposal)}</dd></div>
                  )}
                </dl>
              </details>
            </div>
          )}
        </section>
      </div>}
      <section className={`panel analyst-history-panel ${historyOnly ? 'analyst-history-page' : ''}`} aria-label="Analysis history">
        <div className="analyst-history-heading">
          <div>
            <strong><History size={15} /> {historyOnly ? 'Saved analyses' : 'Recent analyses'}</strong>
            <span>{historyOnly ? 'Only questions explicitly saved are shown.' : 'Saved locally for this dataset'}</span>
          </div>
          <span>{visibleHistory.length}{visibleHistory.length !== history.length ? ` of ${history.length}` : ''} saved</span>
        </div>
        {history.length > 0 && (
          <div className="analyst-history-filters">
            <label>
              <Search size={15} />
              <input
                type="search"
                value={historySearch}
                onChange={(event) => setHistorySearch(event.target.value)}
                placeholder="Search saved questions"
                aria-label="Search saved analyses"
              />
            </label>
            <select
              aria-label="Filter saved analyses by mode"
              value={historyMode}
              onChange={(event) => setHistoryMode(event.target.value as typeof historyMode)}
            >
              <option value="all">All modes</option>
              <option value="auto">Auto</option>
              <option value="tool">Tool-based</option>
              <option value="sql">SQL</option>
            </select>
          </div>
        )}
        {historyError && <p className="analyst-history-error" role="alert">{historyError}</p>}
        {visibleHistory.length > 0 ? (
          <ul className="analyst-history-list">
            {visibleHistory.map((item) => (
              <li key={item.id}>
                <button
                  type="button"
                  className="analyst-history-item"
                  onClick={() => void reopenAnalysis(item.id)}
                  disabled={loadingHistoryId !== null}
                >
                  <span className="analyst-history-item-copy">
                    <strong>{item.question}</strong>
                    <small>
                      {new Date(item.created_at).toLocaleString()} · {item.requested_mode.toUpperCase()} · v{item.dataset_version}
                    </small>
                  </span>
                  {loadingHistoryId === item.id
                    ? <LoaderCircle size={15} className="spin" />
                    : <span className={`analyst-history-status ${item.status}`}>{item.status}</span>}
                </button>
              </li>
            ))}
          </ul>
        ) : history.length > 0 ? (
          <p className="analyst-history-empty">No saved analyses match these filters.</p>
        ) : (
          !historyError && <p className="analyst-history-empty">Opt in when asking a question to save it here.</p>
        )}
      </section>
    </section>
  )
}

export default AiAnalyst
