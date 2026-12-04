import { lazy, Suspense, useCallback, useEffect, useRef, useState, type DragEvent, type ReactNode } from 'react'
import {
  ArrowDownToLine,
  ArrowUpRight,
  BarChart3,
  Check,
  Database,
  Eraser,
  FileSpreadsheet,
  FileUp,
  Fingerprint,
  History,
  LayoutDashboard,
  Lightbulb,
  LoaderCircle,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  RotateCcw,
  Search,
  ShieldCheck,
  Sparkles,
  Table2,
  Trash2,
  Upload,
  X,
} from 'lucide-react'
import './App.css'
import CleaningStudio from './CleaningStudio'
import AuthPanel from './AuthPanel'
import { apiErrorMessage, requestJson } from './apiClient'

const CompletenessChart = lazy(() => import('./CompletenessChart'))
const EdaExplorer = lazy(() => import('./EdaExplorer'))
const BusinessInsights = lazy(() => import('./BusinessInsights'))
const AiAnalyst = lazy(() => import('./AiAnalyst'))

const API_URL = import.meta.env.VITE_API_URL ?? '/api/v1'
const MAX_FILE_BYTES = 20 * 1024 * 1024

type Dataset = {
  id: string
  name: string
  original_filename: string
  file_type: 'csv' | 'xlsx'
  size_bytes: number
  row_count: number
  column_count: number
  original_fingerprint: string
  active_version: number
  status: 'ready'
  created_at: string
}

type ColumnProfile = {
  name: string
  inferred_type: string
  role: string
  missing_count: number
  missing_percent: number
  distinct_count: number
  sample_values: Array<string | number | boolean | null>
  statistics?: {
    min: number
    max: number
    mean: number
    median: number
  }
  most_common?: string | number | boolean | null
}

type Profile = {
  row_count: number
  column_count: number
  missing_cells: number
  missing_percent: number
  duplicate_rows: number
  columns: ColumnProfile[]
}

type Preview = {
  columns: string[]
  rows: Array<Record<string, string | number | boolean | null>>
  row_count: number
  limit: number
  offset: number
}

type ReportHistoryItem = {
  dataset_id: string
  dataset_name: string
  version: number
  downloaded_at: string
}

const REPORT_HISTORY_STORAGE_KEY = 'insightai-report-download-history'
const MAX_REPORT_HISTORY_ITEMS = 30

type AuthUser = {
  id: string
  email: string
  created_at: string
}

function reportHistoryStorageKey(userId: string): string {
  return `${REPORT_HISTORY_STORAGE_KEY}:${userId}`
}

function readReportHistory(userId: string): { items: ReportHistoryItem[]; error: string } {
  try {
    const saved = window.localStorage.getItem(reportHistoryStorageKey(userId))
    if (saved === null) return { items: [], error: '' }
    const parsed: unknown = JSON.parse(saved)
    if (
      !Array.isArray(parsed) ||
      !parsed.every((item) =>
        typeof item === 'object' &&
        item !== null &&
        'dataset_id' in item &&
        typeof item.dataset_id === 'string' &&
        'dataset_name' in item &&
        typeof item.dataset_name === 'string' &&
        'version' in item &&
        typeof item.version === 'number' &&
        Number.isInteger(item.version) &&
        item.version > 0 &&
        'downloaded_at' in item &&
        typeof item.downloaded_at === 'string' &&
        Number.isFinite(Date.parse(item.downloaded_at)),
      )
    ) {
      throw new Error('Saved report history has an invalid format.')
    }
    return {
      items: parsed.slice(0, MAX_REPORT_HISTORY_ITEMS),
      error: '',
    }
  } catch (historyError) {
    return {
      items: [],
      error: historyError instanceof Error
        ? `Report history could not be loaded: ${historyError.message}`
        : 'Report history could not be loaded.',
    }
  }
}

type WorkspaceView =
  | 'overview'
  | 'preview'
  | 'quality'
  | 'explore'
  | 'insights'
  | 'analyst'
  | 'history'
  | 'reports'
  | 'cleaning'

const WORKSPACE_VIEWS: WorkspaceView[] = [
  'overview',
  'preview',
  'quality',
  'explore',
  'insights',
  'analyst',
  'history',
  'reports',
  'cleaning',
]

function readWorkspaceRoute(): { datasetId: string | null; view: WorkspaceView } {
  const search = new URLSearchParams(window.location.search)
  const candidateView = search.get('view')
  return {
    datasetId: search.get('dataset'),
    view: WORKSPACE_VIEWS.find((view) => view === candidateView) ?? 'overview',
  }
}

function writeWorkspaceRoute(
  datasetId: string | null,
  view: WorkspaceView,
  replace = false,
) {
  const url = new URL(window.location.href)
  if (datasetId) {
    url.searchParams.set('dataset', datasetId)
    url.searchParams.set('view', view)
  } else {
    url.searchParams.delete('dataset')
    url.searchParams.delete('view')
  }
  const nextUrl = `${url.pathname}${url.search}${url.hash}`
  if (nextUrl === `${window.location.pathname}${window.location.search}${window.location.hash}`) {
    return
  }
  if (replace) {
    window.history.replaceState({}, '', nextUrl)
  } else {
    window.history.pushState({}, '', nextUrl)
  }
}

const VIEW_LABELS: Record<WorkspaceView, string> = {
  overview: 'Overview',
  preview: 'Data preview',
  quality: 'Data quality',
  explore: 'Explore',
  insights: 'AI insights',
  analyst: 'AI Analyst',
  history: 'Analysis history',
  reports: 'Report history',
  cleaning: 'Cleaning history',
}

const VIEW_DESCRIPTIONS: Record<WorkspaceView, string> = {
  overview: 'A focused summary of your active dataset and the best next steps.',
  preview: 'Inspect records and inferred fields from the active dataset version.',
  quality: 'Review completeness, missing values, duplicates, and field-level quality.',
  explore: 'Build charts and inspect descriptive statistics, correlations, and anomalies.',
  insights: 'Review calculated business findings and optional evidence-grounded explanations.',
  analyst: 'Ask a question and inspect the validated calculation behind the answer.',
  history: 'Search and reopen saved Analyst results for this dataset.',
  reports: 'Review and download reports previously generated for this dataset.',
  cleaning: 'Review cleaning proposals, approvals, audit history, and dataset versions.',
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  return requestJson(
    `${API_URL}${path}`,
    init,
    'Something went wrong. Please try again.',
  )
}

function formatNumber(value: number): string {
  return new Intl.NumberFormat('en-US').format(value)
}

function formatBytes(bytes: number): string {
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function formatDate(value: string): string {
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  }).format(new Date(value))
}

function App() {
  const [authUser, setAuthUser] = useState<AuthUser | null>(null)
  const [authReady, setAuthReady] = useState(false)
  const [authCheckError, setAuthCheckError] = useState('')
  const [datasets, setDatasets] = useState<Dataset[]>([])
  const [activeDataset, setActiveDataset] = useState<Dataset | null>(null)
  const [profile, setProfile] = useState<Profile | null>(null)
  const [preview, setPreview] = useState<Preview | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [apiStatus, setApiStatus] = useState<'checking' | 'connected' | 'offline'>('checking')
  const [isUploading, setIsUploading] = useState(false)
  const [isDragging, setIsDragging] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [search, setSearch] = useState('')
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [activeView, setActiveView] = useState<WorkspaceView>('overview')
  const [visitedViews, setVisitedViews] = useState<Set<WorkspaceView>>(
    () => new Set(['overview']),
  )
  const [sortColumn, setSortColumn] = useState<string | null>(null)
  const [sortDirection, setSortDirection] = useState<'ascending' | 'descending'>('ascending')
  const [selectedProfileColumn, setSelectedProfileColumn] = useState<string | null>(null)
  const [reportHistory, setReportHistory] = useState<ReportHistoryItem[]>([])
  const reportHistoryRef = useRef<ReportHistoryItem[]>([])
  const [isChangingPreviewPage, setIsChangingPreviewPage] = useState(false)
  const [showClearSessionDialog, setShowClearSessionDialog] = useState(false)
  const [datasetToDelete, setDatasetToDelete] = useState<Dataset | null>(null)
  const [deleteConfirmation, setDeleteConfirmation] = useState('')
  const [isDeletingDataset, setIsDeletingDataset] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)

  useEffect(() => {
    let cancelled = false
    request<AuthUser>('/auth/me')
      .then((user) => {
        if (!cancelled) setAuthUser(user)
      })
      .catch((authError: unknown) => {
        if (cancelled) return
        if (
          authError instanceof Error &&
          !authError.message.includes('Sign in to access this workspace.')
        ) {
          setAuthCheckError(authError.message)
        }
      })
      .finally(() => {
        if (!cancelled) setAuthReady(true)
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    if (!authUser) {
      reportHistoryRef.current = []
      // Keep browser-local report history isolated when the account signs out.
      // oxlint-disable-next-line react/set-state-in-effect
      setReportHistory([])
      return
    }
    const savedHistory = readReportHistory(authUser.id)
    reportHistoryRef.current = savedHistory.items
    // Hydrate the account-scoped history after /auth/me identifies the user.
    // oxlint-disable-next-line react/set-state-in-effect
    setReportHistory(savedHistory.items)
    if (savedHistory.error) setError(savedHistory.error)
  }, [authUser])

  const loadDatasetDetails = useCallback(async (dataset: Dataset) => {
    try {
      const [nextProfile, nextPreview] = await Promise.all([
        request<Profile>(`/datasets/${dataset.id}/profile`),
        request<Preview>(`/datasets/${dataset.id}/preview?limit=25&offset=0`),
      ])
      setProfile(nextProfile)
      setPreview(nextPreview)
    } catch (loadError) {
      setError(
        loadError instanceof Error
          ? loadError.message
          : 'Unable to open this dataset.',
      )
    }
  }, [])

  useEffect(() => {
    if (!authReady || !authUser) return
    let cancelled = false
    request<{ datasets: Dataset[] }>('/datasets')
      .then(({ datasets: savedDatasets }) => {
        if (cancelled) return
        setApiStatus('connected')
        setDatasets(savedDatasets)
        const route = readWorkspaceRoute()
        const routedDataset = route.datasetId
          ? savedDatasets.find((dataset) => dataset.id === route.datasetId)
          : undefined
        if (route.datasetId && !routedDataset) {
          setError('This dataset is not available in this workspace.')
        }
        const selectedDataset = routedDataset ?? (
          !route.datasetId &&
          sessionStorage.getItem('insightai-session-cleared') !== 'true'
            ? savedDatasets[0]
            : undefined
        )
        if (selectedDataset) {
          const selectedView = routedDataset ? route.view : 'overview'
          setActiveDataset(selectedDataset)
          setActiveView(selectedView)
          setVisitedViews((current) => new Set(current).add(selectedView))
          writeWorkspaceRoute(selectedDataset.id, selectedView, true)
        } else {
          writeWorkspaceRoute(null, 'overview', true)
        }
      })
      .catch((loadError: unknown) => {
        if (!cancelled) {
          setApiStatus('offline')
          setError(
            loadError instanceof Error
              ? loadError.message
              : 'Unable to reach the DataCraft AI Studio API.',
          )
        }
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [authReady, authUser])

  useEffect(() => {
    if (activeDataset && !profile && !preview) {
      // Initial selection loads the matching profile and preview from the API.
      // oxlint-disable-next-line react/set-state-in-effect
      void loadDatasetDetails(activeDataset)
    }
  }, [activeDataset, loadDatasetDetails, preview, profile])

  useEffect(() => {
    const handlePopState = () => {
      const route = readWorkspaceRoute()
      const nextDataset = route.datasetId
        ? datasets.find((dataset) => dataset.id === route.datasetId)
        : undefined
      if (route.datasetId && !nextDataset) {
        setError('This dataset is not available in this workspace.')
        setActiveDataset(null)
        setActiveView('overview')
        setProfile(null)
        setPreview(null)
        writeWorkspaceRoute(null, 'overview', true)
        return
      }

      if (nextDataset?.id !== activeDataset?.id) {
        setActiveDataset(nextDataset ?? null)
        setSelectedProfileColumn(null)
        setProfile(null)
        setPreview(null)
        setSearch('')
        setSortColumn(null)
      }
      const nextView = nextDataset ? route.view : 'overview'
      writeWorkspaceRoute(nextDataset?.id ?? null, nextView, true)
      setActiveView(nextView)
      setVisitedViews((current) => new Set(current).add(nextView))
      setMobileMenuOpen(false)
      setError('')
      setNotice('')
    }

    window.addEventListener('popstate', handlePopState)
    return () => window.removeEventListener('popstate', handlePopState)
  }, [activeDataset?.id, datasets])

  const uploadFile = async (file: File) => {
    const extension = file.name.split('.').pop()?.toLowerCase()
    if (!['csv', 'xlsx'].includes(extension ?? '')) {
      setError('Choose a CSV or Excel .xlsx file to get started.')
      return
    }
    if (file.size > MAX_FILE_BYTES) {
      setError('This file is larger than the 20 MB upload limit.')
      return
    }
    if (file.size === 0) {
      setError('This file is empty. Choose a dataset with at least one row.')
      return
    }

    setIsUploading(true)
    setError('')
    setNotice('')
    const body = new FormData()
    body.append('file', file)
    try {
      const dataset = await request<Dataset>('/datasets', {
        method: 'POST',
        body,
      })
      setApiStatus('connected')
      setDatasets((current) => [
        dataset,
        ...current.filter((item) => item.id !== dataset.id),
      ])
      sessionStorage.removeItem('insightai-session-cleared')
      setActiveDataset(dataset)
      setActiveView('overview')
      setVisitedViews((current) => new Set(current).add('overview'))
      writeWorkspaceRoute(dataset.id, 'overview')
      setSelectedProfileColumn(null)
      setProfile(null)
      setPreview(null)
      setNotice(`${dataset.name} is ready to explore.`)
    } catch (uploadError) {
      setError(
        uploadError instanceof Error
          ? uploadError.message
          : 'The upload could not be completed. Please retry.',
      )
    } finally {
      setIsUploading(false)
      if (fileInput.current) fileInput.current.value = ''
    }
  }

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault()
    setIsDragging(false)
    const [file] = Array.from(event.dataTransfer.files)
    if (file) void uploadFile(file)
  }

  const filteredRows =
    preview?.rows.filter((row) =>
      Object.values(row).some((value) =>
        String(value ?? '').toLowerCase().includes(search.toLowerCase()),
      ),
    ) ?? []
  const visibleRows = sortColumn
    ? [...filteredRows].sort((left, right) => {
        const leftValue = left[sortColumn]
        const rightValue = right[sortColumn]
        const comparison =
          typeof leftValue === 'number' && typeof rightValue === 'number'
            ? leftValue - rightValue
            : String(leftValue ?? '').localeCompare(String(rightValue ?? ''), undefined, {
                numeric: true,
                sensitivity: 'base',
              })
        return sortDirection === 'ascending' ? comparison : -comparison
      })
    : filteredRows
  const selectedColumnProfile = profile?.columns.find(
    (column) => column.name === selectedProfileColumn,
  ) ?? null

  const navigateTo = (view: WorkspaceView) => {
    writeWorkspaceRoute(activeDataset?.id ?? null, view)
    setActiveView(view)
    setVisitedViews((current) => new Set(current).add(view))
    setMobileMenuOpen(false)
  }

  const changePreviewPage = async (offset: number) => {
    if (
      !activeDataset ||
      isChangingPreviewPage ||
      offset < 0 ||
      offset >= (preview?.row_count ?? 0)
    ) return
    setIsChangingPreviewPage(true)
    try {
      const nextPreview = await request<Preview>(
        `/datasets/${activeDataset.id}/preview?limit=25&offset=${offset}`,
      )
      setPreview(nextPreview)
      setSearch('')
    } catch (previewError) {
      setError(previewError instanceof Error ? previewError.message : 'Unable to load these rows.')
    } finally {
      setIsChangingPreviewPage(false)
    }
  }

  const openDataset = (dataset: Dataset) => {
    if (dataset.id === activeDataset?.id) return
    sessionStorage.removeItem('insightai-session-cleared')
    setActiveDataset(dataset)
    setActiveView('overview')
    setVisitedViews((current) => new Set(current).add('overview'))
    writeWorkspaceRoute(dataset.id, 'overview')
    setSelectedProfileColumn(null)
    setSortColumn(null)
    setProfile(null)
    setPreview(null)
  }

  const clearSession = () => {
    sessionStorage.setItem('insightai-session-cleared', 'true')
    setActiveDataset(null)
    setActiveView('overview')
    writeWorkspaceRoute(null, 'overview')
    setSelectedProfileColumn(null)
    setProfile(null)
    setPreview(null)
    setSearch('')
    setError('')
    setNotice('')
    setShowClearSessionDialog(false)
  }

  const updateDataset = (updatedDataset: Dataset) => {
    setDatasets((current) => current.map((dataset) =>
      dataset.id === updatedDataset.id ? updatedDataset : dataset,
    ))
    setActiveDataset(updatedDataset)
    setActiveView('overview')
    setVisitedViews((current) => new Set(current).add('overview'))
    writeWorkspaceRoute(updatedDataset.id, 'overview')
    setSelectedProfileColumn(null)
    setProfile(null)
    setPreview(null)
  }

  const deleteDataset = async () => {
    if (!authUser || !datasetToDelete || deleteConfirmation !== datasetToDelete.name) return
    const userId = authUser.id
    setIsDeletingDataset(true)
    setError('')
    setNotice('')
    try {
      const result = await request<{ id: string; deleted: true }>(
        `/datasets/${datasetToDelete.id}`,
        { method: 'DELETE' },
      )
      if (result.id !== datasetToDelete.id || result.deleted !== true) {
        throw new Error('The server returned an invalid dataset deletion response.')
      }

      const remainingDatasets = datasets.filter(
        (dataset) => dataset.id !== datasetToDelete.id,
      )
      setDatasets(remainingDatasets)
      if (activeDataset?.id === datasetToDelete.id) {
        const nextDataset = remainingDatasets[0] ?? null
        setActiveDataset(nextDataset)
        setActiveView('overview')
        writeWorkspaceRoute(nextDataset?.id ?? null, 'overview')
        setSelectedProfileColumn(null)
        setProfile(null)
        setPreview(null)
        setSearch('')
      }
      const retainedReports = reportHistoryRef.current.filter(
        (item) => item.dataset_id !== datasetToDelete.id,
      )
      reportHistoryRef.current = retainedReports
      setReportHistory(retainedReports)
      try {
        window.localStorage.setItem(
          reportHistoryStorageKey(userId),
          JSON.stringify(retainedReports),
        )
      } catch {
        setError('The dataset was deleted, but its local report history could not be cleared.')
      }
      sessionStorage.removeItem('insightai-session-cleared')
      setNotice(
        `${datasetToDelete.name} and its versions, cleaning log, and analysis history were permanently deleted.`,
      )
      setDatasetToDelete(null)
      setDeleteConfirmation('')
    } catch (deleteError) {
      setError(
        deleteError instanceof Error
          ? deleteError.message
          : 'The dataset could not be deleted.',
      )
    } finally {
      setIsDeletingDataset(false)
    }
  }

  const loadSample = () => {
    const sample = [
      'order_date,region,channel,orders,revenue,discount',
      '2025-01-03,West,Online,14,4280,0.08',
      '2025-01-05,North,Store,9,2310,0.05',
      '2025-01-08,South,Online,18,5920,0.12',
      '2025-01-11,East,Partner,11,3475,0.04',
      '2025-01-14,West,Store,7,1890,0.03',
      '2025-01-18,North,Online,16,5210,0.10',
      '2025-01-21,South,Partner,12,3860,0.06',
      '2025-01-25,East,Online,21,6840,0.15',
      '2025-02-02,West,Partner,10,3120,0.07',
      '2025-02-06,North,Store,8,2075,0.04',
      '2025-02-09,South,Online,24,7920,0.11',
      '2025-02-13,East,Store,13,4180,0.05',
      '2025-02-17,West,Online,19,6310,0.09',
      '2025-02-20,North,Partner,6,1940,0.03',
      '2025-02-24,South,Store,15,4860,0.08',
      '2025-02-27,East,Partner,9,2950,0.06',
      '2025-03-03,West,Store,12,3980,0.04',
      '2025-03-06,North,Online,22,7260,0.12',
      '2025-03-10,South,Partner,8,2490,0.05',
      '2025-03-14,East,Online,17,5570,0.10',
      '2025-03-18,West,Online,23,7640,0.13',
      '2025-03-22,North,Store,11,3610,0.06',
      '2025-03-26,South,Online,20,6580,0.09',
      '2025-03-30,East,Store,10,3290,0.04',
    ].join('\n')
    void uploadFile(
      new File([sample], 'sample-retail-performance.csv', { type: 'text/csv' }),
    )
  }

  const downloadDatasetFile = async (
    path: string,
    filename: string,
    failureMessage: string,
    onDownloaded?: () => void,
  ) => {
    if (!activeDataset) return
    try {
      const response = await fetch(`${API_URL}${path}`, { credentials: 'include' })
      if (!response.ok) {
        let message = failureMessage
        try {
          const payload: unknown = await response.json()
          message = apiErrorMessage(
            payload,
            response.headers.get('x-request-id'),
            failureMessage,
          )
        } catch {
          message = apiErrorMessage(
            null,
            response.headers.get('x-request-id'),
            failureMessage,
          )
        }
        throw new Error(message)
      }
      const blob = await response.blob()
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = filename
      anchor.click()
      URL.revokeObjectURL(url)
      onDownloaded?.()
    } catch (downloadError) {
      setError(
        downloadError instanceof Error
          ? downloadError.message
          : failureMessage,
      )
    }
  }

  const downloadOriginal = () => {
    if (!activeDataset) return
    void downloadDatasetFile(
      `/datasets/${activeDataset.id}/download`,
      activeDataset.original_filename,
      'The original file could not be downloaded.',
    )
  }

  const downloadActiveCsv = () => {
    if (!activeDataset) return
    void downloadDatasetFile(
      `/datasets/${activeDataset.id}/export.csv`,
      `${activeDataset.name}-v${activeDataset.active_version}-active.csv`,
      'The active dataset CSV could not be exported.',
    )
  }

  const downloadPdfReport = () => {
    if (!activeDataset || !authUser) return
    const userId = authUser.id
    void downloadDatasetFile(
      `/datasets/${activeDataset.id}/report.pdf`,
      `${activeDataset.name}-v${activeDataset.active_version}-report.pdf`,
      'The analysis report could not be generated.',
      () => {
        const historyItem: ReportHistoryItem = {
          dataset_id: activeDataset.id,
          dataset_name: activeDataset.name,
          version: activeDataset.active_version,
          downloaded_at: new Date().toISOString(),
        }
        const nextHistory = [historyItem, ...reportHistoryRef.current]
          .slice(0, MAX_REPORT_HISTORY_ITEMS)
        reportHistoryRef.current = nextHistory
        setReportHistory(nextHistory)
        try {
          window.localStorage.setItem(
            reportHistoryStorageKey(userId),
            JSON.stringify(nextHistory),
          )
          setNotice(`PDF report for version ${historyItem.version} downloaded.`)
        } catch {
          setError('The PDF report downloaded, but its history could not be saved in this browser.')
        }
      },
    )
  }

  const redownloadReport = (item: ReportHistoryItem) => {
    void downloadDatasetFile(
      `/datasets/${item.dataset_id}/report.pdf?version=${item.version}`,
      `${item.dataset_name}-v${item.version}-report.pdf`,
      'The saved PDF report could not be generated.',
      () => setNotice(`PDF report for version ${item.version} downloaded again.`),
    )
  }

  const signOut = async () => {
    try {
      await request<{ logged_out: boolean }>('/auth/logout', { method: 'POST' })
      setAuthUser(null)
      setDatasets([])
      setActiveDataset(null)
      setProfile(null)
      setPreview(null)
      setIsLoading(true)
      writeWorkspaceRoute(null, 'overview', true)
    } catch (logoutError) {
      setError(
        logoutError instanceof Error
          ? logoutError.message
          : 'Unable to sign out. Please retry.',
      )
    }
  }

  const navItem = (view: WorkspaceView, icon: ReactNode) => (
    <button
      className={`nav-item ${activeView === view ? 'nav-item-active' : ''} ${
        !activeDataset && view !== 'overview' ? 'nav-item-muted' : ''
      }`}
      onClick={() => navigateTo(view)}
      disabled={!activeDataset && view !== 'overview'}
      aria-current={activeView === view ? 'page' : undefined}
      title={sidebarCollapsed ? VIEW_LABELS[view] : undefined}
    >
      {icon}
      <span>{VIEW_LABELS[view]}</span>
    </button>
  )

  if (!authReady) {
    return (
      <main className="auth-page" role="status">
        <div className="auth-loading">
          <LoaderCircle className="spin" size={20} /> Checking your session…
        </div>
      </main>
    )
  }
  if (!authUser) {
    return (
      <>
        {authCheckError && (
          <div className="auth-check-error" role="alert">
            {authCheckError}
          </div>
        )}
        <AuthPanel onAuthenticated={(user) => {
          setAuthCheckError('')
          setAuthUser(user)
        }} />
      </>
    )
  }

  return (
    <div className={`app-shell ${sidebarCollapsed ? 'sidebar-collapsed' : ''}`}>
      <aside className={`sidebar ${mobileMenuOpen ? 'sidebar-open' : ''}`}>
        <div className="brand">
          <img
            className="brand-logo"
            src="/datacraft-ai-studio-logo.png"
            alt=""
            aria-hidden="true"
          />
          <span>DataCraft <span className="brand-light">AI Studio</span></span>
          <button
            className="icon-button mobile-close"
            onClick={() => setMobileMenuOpen(false)}
            aria-label="Close navigation"
          >
            <X size={18} />
          </button>
        </div>

        <nav className="main-nav" aria-label="Main navigation">
          <div className="nav-group">
            <p className="nav-caption">WORKSPACE</p>
            {navItem('overview', <LayoutDashboard size={18} />)}
            {navItem('preview', <Table2 size={18} />)}
            {navItem('quality', <Search size={18} />)}
          </div>
          <div className="nav-group">
            <p className="nav-caption">ANALYZE</p>
            {navItem('explore', <BarChart3 size={18} />)}
            {navItem('insights', <Lightbulb size={18} />)}
            {navItem('analyst', <Sparkles size={18} />)}
          </div>
          <div className="nav-group">
            <p className="nav-caption">MANAGE</p>
            {navItem('history', <History size={18} />)}
            {navItem('reports', <FileSpreadsheet size={18} />)}
            {navItem('cleaning', <Eraser size={18} />)}
          </div>
        </nav>

        <div className="sidebar-datasets">
          <div className="sidebar-section-heading">
            <p className="nav-caption">YOUR DATA</p>
            <span>{datasets.length.toString().padStart(2, '0')}</span>
          </div>
          {datasets.length === 0 ? (
            <p className="sidebar-empty">Your datasets will appear here.</p>
          ) : (
            <div className="dataset-list">
              {datasets.slice(0, 5).map((dataset) => (
                <div className="dataset-entry" key={dataset.id}>
                  <button
                    className={`dataset-link ${dataset.id === activeDataset?.id ? 'dataset-link-active' : ''}`}
                    onClick={() => openDataset(dataset)}
                    title={dataset.original_filename}
                  >
                    <FileSpreadsheet size={16} />
                    <span>{dataset.name}</span>
                    {dataset.id === activeDataset?.id && <span className="active-dot" />}
                  </button>
                  <button
                    className="dataset-delete-button"
                    onClick={() => {
                      setDatasetToDelete(dataset)
                      setDeleteConfirmation('')
                      setError('')
                    }}
                    aria-label={`Delete ${dataset.name}`}
                    title={`Delete ${dataset.name}`}
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="sidebar-bottom">
          <div className="privacy-card">
            <div className="privacy-icon"><ShieldCheck size={17} /></div>
            <div>
              <strong>Your data stays yours</strong>
              <p>Originals are preserved as uploaded.</p>
            </div>
          </div>
          <div className="profile-chip">
            <div className="avatar">{authUser.email.slice(0, 1).toUpperCase()}</div>
            <div><strong>{authUser.email}</strong><span>Private workspace</span></div>
            <button
              type="button"
              className="profile-signout"
              onClick={() => void signOut()}
              aria-label="Sign out"
              title="Sign out"
            >
              <LogOut size={15} />
            </button>
          </div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <button
            className="icon-button sidebar-toggle"
            onClick={() => setSidebarCollapsed((collapsed) => !collapsed)}
            aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            title={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {sidebarCollapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
          </button>
          <button
            className="icon-button mobile-menu"
            onClick={() => setMobileMenuOpen(true)}
            aria-label="Open navigation"
          >
            <Menu size={20} />
          </button>
          <div className="breadcrumbs">
            <span>Workspace</span><span className="crumb-slash">/</span>
            <strong>{activeDataset ? activeDataset.name : 'Overview'}</strong>
          </div>
          <div className="topbar-right">
            <div className={`api-status api-status-${apiStatus}`}>
              <span />
              {apiStatus === 'checking' ? 'Connecting…' : apiStatus === 'connected' ? 'API connected' : 'API unavailable'}
            </div>
            {activeDataset && (
              <button
                className="button button-secondary button-small clear-session-button"
                onClick={() => setShowClearSessionDialog(true)}
              >
                <RotateCcw size={14} /> Clear session
              </button>
            )}
          </div>
        </header>

        <div className="page-content">
          <div className="welcome-row">
            <div>
              <div className="eyebrow"><span className="eyebrow-line" />{activeDataset ? 'INSIGHTAI WORKSPACE' : 'YOUR DATA, IN FOCUS'}</div>
              <h1>{activeDataset ? VIEW_LABELS[activeView] : 'Make your data make sense.'}</h1>
              <p className="welcome-copy">
                {activeDataset
                  ? VIEW_DESCRIPTIONS[activeView]
                  : 'Go from spreadsheet to signal. Start with a dataset and let the insights follow.'}
              </p>
            </div>
            <div className="welcome-actions">
              <button
                className="button button-primary"
                onClick={() => fileInput.current?.click()}
                disabled={isUploading}
              >
                {isUploading ? <LoaderCircle className="spin" size={17} /> : <Upload size={17} />}
                {isUploading ? 'Uploading…' : 'Upload dataset'}
              </button>
              {!activeDataset && (
                <button className="button button-secondary" onClick={loadSample} disabled={isUploading}>
                  <Sparkles size={16} /> Explore sample
                </button>
              )}
              <input
                ref={fileInput}
                className="sr-only"
                type="file"
                accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                onChange={(event) => {
                  const [file] = Array.from(event.target.files ?? [])
                  if (file) void uploadFile(file)
                }}
                aria-label="Upload CSV or Excel dataset"
              />
            </div>
          </div>

          {error && (
            <div className="notice notice-error" role="alert">
              <span>{error}</span>
              <button className="notice-close" onClick={() => setError('')} aria-label="Dismiss error"><X size={16} /></button>
            </div>
          )}
          {notice && !error && (
            <div className="notice notice-success" role="status">
              <Check size={16} /><span>{notice}</span>
              <button className="notice-close" onClick={() => setNotice('')} aria-label="Dismiss message"><X size={16} /></button>
            </div>
          )}

          {!activeDataset && !isLoading && (
            <section
              className={`upload-card ${isDragging ? 'upload-card-dragging' : ''}`}
              onDragOver={(event) => { event.preventDefault(); setIsDragging(true) }}
              onDragLeave={(event) => {
                if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setIsDragging(false)
              }}
              onDrop={handleDrop}
              aria-label="Upload dataset area"
            >
              <div className="upload-illustration">
                <div className="upload-orbit orbit-one" />
                <div className="upload-orbit orbit-two" />
                <div className="upload-icon"><FileUp size={27} strokeWidth={1.7} /></div>
                <div className="float-chip float-chip-left"><Table2 size={14} /></div>
                <div className="float-chip float-chip-right"><BarChart3 size={14} /></div>
              </div>
              <h2>Bring your data into focus</h2>
              <p className="upload-description">
                Drop a spreadsheet here and get an instant, deterministic read on its shape and quality.
              </p>
              <button
                className="button button-primary upload-choose"
                onClick={() => fileInput.current?.click()}
                disabled={isUploading}
              >
                {isUploading ? <LoaderCircle className="spin" size={17} /> : <Upload size={17} />}
                {isUploading ? 'Checking your file…' : 'Choose a file'}
              </button>
              <p className="file-hint">CSV or Excel workbook <span>·</span> up to 20 MB</p>
              <div className="upload-trust">
                <span><ShieldCheck size={14} /> Original file preserved</span>
                <span><Fingerprint size={14} /> Private to this workspace</span>
              </div>
            </section>
          )}

          {activeDataset && (
            <>
              <div className="section-label-row">
                <div className="section-label">
                  <span className="status-live" />
                  {activeView === 'overview'
                    ? 'DATASET SNAPSHOT'
                    : `ACTIVE DATASET · VERSION ${activeDataset.active_version}`}
                </div>
                <div className="snapshot-actions">
                  <button className="text-button" onClick={downloadActiveCsv}>
                    <ArrowDownToLine size={15} /> Export active CSV
                  </button>
                  <button className="text-button" onClick={downloadPdfReport}>
                    <ArrowDownToLine size={15} /> Download PDF report
                  </button>
                  <button className="text-button" onClick={downloadOriginal}>
                    <ArrowDownToLine size={15} /> Download original
                  </button>
                </div>
              </div>

              {!profile || !preview ? (
                <div className="workspace-skeleton" role="status" aria-label="Reading dataset">
                  <div className="skeleton-kpi-grid">
                    {[0, 1, 2, 3].map((item) => <span className="skeleton-block skeleton-kpi" key={item} />)}
                  </div>
                  <span className="skeleton-block skeleton-table" />
                  <span className="skeleton-status"><LoaderCircle size={16} className="spin" /> Reading your dataset…</span>
                </div>
              ) : (
                <>
                  {(activeView === 'overview' || activeView === 'quality') && (
                  <section className="metric-grid" aria-label="Dataset summary">
                    <MetricCard
                      label="Total records"
                      value={formatNumber(profile.row_count)}
                      note="Rows in the active version"
                      icon={<Database size={17} />}
                      accent="mint"
                    />
                    <MetricCard
                      label="Data fields"
                      value={formatNumber(profile.column_count)}
                      note="Columns detected"
                      icon={<Table2 size={17} />}
                      accent="sage"
                    />
                    <MetricCard
                      label="Missing values"
                      value={formatNumber(profile.missing_cells)}
                      note={`${profile.missing_percent}% of all cells`}
                      icon={<Search size={17} />}
                      accent="amber"
                    />
                    <MetricCard
                      label="Exact duplicates"
                      value={formatNumber(profile.duplicate_rows)}
                      note="Rows matching another row"
                      icon={<Fingerprint size={17} />}
                      accent="lavender"
                    />
                  </section>
                  )}

                  {activeView === 'overview' && (
                    <section className="quick-actions" aria-label="Suggested next steps">
                      <div className="quick-actions-heading">
                        <div>
                          <span className="eyebrow"><span className="eyebrow-line" />NEXT STEPS</span>
                          <h2>Go deeper when you’re ready</h2>
                        </div>
                        <span>Choose a workspace</span>
                      </div>
                      <div className="quick-actions-grid">
                        {([
                          ['preview', <Table2 key="preview-icon" size={18} />, 'Inspect the records', 'Search and sort a paginated data preview.'],
                          ['quality', <ShieldCheck key="quality-icon" size={18} />, 'Review data quality', 'See completeness and missing-value patterns.'],
                          ['explore', <BarChart3 key="explore-icon" size={18} />, 'Explore the data', 'Build charts and review statistics.'],
                        ] as const).map(([view, icon, title, description]) => (
                          <button
                            className="quick-action-card"
                            key={view}
                            onClick={() => navigateTo(view)}
                          >
                            <span className="quick-action-icon">{icon}</span>
                            <span className="quick-action-copy"><strong>{title}</strong><small>{description}</small></span>
                            <ArrowUpRight size={16} />
                          </button>
                        ))}
                      </div>
                    </section>
                  )}

                  {activeView === 'preview' && (
                  <section className="data-grid view-panel">
                    <div className="panel preview-panel">
                      <div className="panel-header">
                        <div>
                          <div className="panel-title-row"><h2>Data preview</h2><span className="count-pill">First {Math.min(preview.rows.length, 25)} rows</span></div>
                          <p>Records from active version v{activeDataset.active_version}</p>
                        </div>
                        <label className="table-search">
                          <Search size={15} />
                          <input
                            type="search"
                            value={search}
                            onChange={(event) => setSearch(event.target.value)}
                            placeholder="Search rows"
                            aria-label="Search data preview"
                          />
                        </label>
                      </div>
                      <div className="table-scroll">
                        <table>
                          <thead>
                            <tr>
                              <th className="row-index">#</th>
                              {preview.columns.map((column) => (
                                <th
                                  key={column}
                                  aria-sort={sortColumn === column ? sortDirection : 'none'}
                                >
                                  <button
                                    className="table-sort-button"
                                    onClick={() => {
                                      if (sortColumn === column) {
                                        setSortDirection((direction) =>
                                          direction === 'ascending' ? 'descending' : 'ascending',
                                        )
                                      } else {
                                        setSortColumn(column)
                                        setSortDirection('ascending')
                                      }
                                    }}
                                  >
                                    {column}
                                    {sortColumn === column && (
                                      <span aria-hidden="true">{sortDirection === 'ascending' ? ' ↑' : ' ↓'}</span>
                                    )}
                                  </button>
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {visibleRows.map((row, index) => (
                              <tr key={`${preview.offset + index}-${index}`}>
                                <td className="row-index">{preview.offset + index + 1}</td>
                                {preview.columns.map((column) => (
                                  <td key={column}>
                                    {row[column] === null || row[column] === ''
                                      ? <span className="null-value">empty</span>
                                      : String(row[column])}
                                  </td>
                                ))}
                              </tr>
                            ))}
                            {filteredRows.length === 0 && (
                              <tr><td className="no-results" colSpan={preview.columns.length + 1}>No matching rows found.</td></tr>
                            )}
                          </tbody>
                        </table>
                      </div>
                      <div className="table-footer">
                        <span>Showing {preview.offset + 1}–{Math.min(preview.offset + preview.rows.length, preview.row_count)} of {formatNumber(preview.row_count)} records</span>
                        <span>Source: {activeDataset.original_filename}</span>
                        <div className="table-pagination" aria-label="Preview pagination">
                          <button
                            className="button button-secondary button-small"
                            onClick={() => void changePreviewPage(preview.offset - preview.limit)}
                            disabled={preview.offset === 0 || isChangingPreviewPage}
                          >
                            Previous
                          </button>
                          <span role={isChangingPreviewPage ? 'status' : undefined}>
                            {isChangingPreviewPage
                              ? 'Loading rows…'
                              : `Page ${Math.floor(preview.offset / preview.limit) + 1} of ${Math.max(1, Math.ceil(preview.row_count / preview.limit))}`}
                          </span>
                          <button
                            className="button button-secondary button-small"
                            onClick={() => void changePreviewPage(preview.offset + preview.limit)}
                            disabled={preview.offset + preview.limit >= preview.row_count || isChangingPreviewPage}
                          >
                            Next
                          </button>
                        </div>
                      </div>
                    </div>

                    <div className="panel schema-panel">
                      <div className="panel-header schema-header">
                        <div><h2>Schema overview</h2><p>Fields inferred from your data</p></div>
                      </div>
                      <div className="schema-list">
                        {profile.columns.map((column) => (
                          <button
                            className={`schema-item schema-item-button ${selectedProfileColumn === column.name ? 'schema-item-selected' : ''}`}
                            key={column.name}
                            type="button"
                            aria-label={`Inspect ${column.name}`}
                            aria-pressed={selectedProfileColumn === column.name}
                            onClick={() => setSelectedProfileColumn((current) =>
                              current === column.name ? null : column.name,
                            )}
                          >
                            <div className="schema-field-icon">{column.inferred_type === 'integer' || column.inferred_type === 'number' ? '123' : column.inferred_type === 'datetime' ? '◷' : 'Aa'}</div>
                            <div className="schema-field-main">
                              <strong title={column.name}>{column.name}</strong>
                              <span>{column.inferred_type} <span className="schema-dot">·</span> {column.role}</span>
                            </div>
                            <span className="schema-missing" title="Missing values">
                              {column.missing_count > 0 ? `${column.missing_percent}% null` : <Check size={14} />}
                            </span>
                          </button>
                        ))}
                      </div>
                      {selectedColumnProfile && (
                          <section className="column-detail" aria-label={`${selectedColumnProfile.name} column details`}>
                            <div className="column-detail-heading">
                              <div>
                                <span>FIELD DETAILS</span>
                                <h3 title={selectedColumnProfile.name}>{selectedColumnProfile.name}</h3>
                              </div>
                              <button
                                type="button"
                                className="column-detail-close"
                                aria-label="Close column details"
                                onClick={() => setSelectedProfileColumn(null)}
                              >
                                <X size={16} />
                              </button>
                            </div>
                            <dl className="column-detail-grid">
                              <div><dt>Inferred type</dt><dd>{selectedColumnProfile.inferred_type}</dd></div>
                              <div><dt>Field role</dt><dd>{selectedColumnProfile.role}</dd></div>
                              <div><dt>Missing values</dt><dd>{formatNumber(selectedColumnProfile.missing_count)} ({selectedColumnProfile.missing_percent}%)</dd></div>
                              <div><dt>Distinct values</dt><dd>{formatNumber(selectedColumnProfile.distinct_count)}</dd></div>
                              {selectedColumnProfile.statistics && (
                                <>
                                  <div><dt>Minimum</dt><dd>{formatNumber(selectedColumnProfile.statistics.min)}</dd></div>
                                  <div><dt>Maximum</dt><dd>{formatNumber(selectedColumnProfile.statistics.max)}</dd></div>
                                  <div><dt>Mean</dt><dd>{formatNumber(selectedColumnProfile.statistics.mean)}</dd></div>
                                  <div><dt>Median</dt><dd>{formatNumber(selectedColumnProfile.statistics.median)}</dd></div>
                                </>
                              )}
                              {selectedColumnProfile.most_common !== undefined && (
                                <div><dt>Most common</dt><dd title={String(selectedColumnProfile.most_common)}>{String(selectedColumnProfile.most_common ?? '—')}</dd></div>
                              )}
                            </dl>
                            <div className="column-samples">
                              <strong>Sample values</strong>
                              <div>
                                {selectedColumnProfile.sample_values.length > 0
                                  ? selectedColumnProfile.sample_values.map((value, index) => (
                                    <span key={`${String(value)}-${index}`} className={value === null ? 'column-sample-null' : ''}>
                                      {value === null ? 'empty' : String(value)}
                                    </span>
                                  ))
                                  : <span>No sample values available.</span>                                  }
                              </div>
                            </div>
                          </section>
                      )}
                      <div className="schema-note"><ShieldCheck size={15} /> Inferred automatically. Review before analysis.</div>
                    </div>
                  </section>
                  )}

                  {activeView === 'quality' && (
                  <section className="profile-grid">
                    <div className="panel profile-chart-panel">
                      <div className="panel-header compact-header">
                        <div><h2>Completeness by field</h2><p>Share of records with a value</p></div>
                        <span className="computed-badge"><span />COMPUTED</span>
                      </div>
                      {profile.columns.length > 0 && (
                        <Suspense fallback={<div className="chart-loading">Preparing chart…</div>}>
                          <CompletenessChart columns={profile.columns} />
                        </Suspense>
                      )}
                    </div>
                    <div className="panel source-panel">
                      <div className="source-decoration"><div /><div /><div /></div>
                      <div className="source-eyebrow"><span />SOURCE FILE</div>
                      <div className="source-file-row">
                        <div className="source-file-icon"><FileSpreadsheet size={22} /></div>
                        <div className="source-file-copy">
                          <strong title={activeDataset.original_filename}>{activeDataset.original_filename}</strong>
                          <span>{activeDataset.file_type.toUpperCase()} <span>·</span> {formatBytes(activeDataset.size_bytes)}</span>
                        </div>
                      </div>
                      <div className="source-divider" />
                      <div className="source-meta">
                        <span>Uploaded</span><strong>{formatDate(activeDataset.created_at)}</strong>
                      </div>
                      <div className="source-meta">
                        <span>Version</span><strong className="version-badge">v{activeDataset.active_version}{activeDataset.active_version === 1 ? ' · Original' : ' · Cleaned'}</strong>
                      </div>
                      <button className="source-download" onClick={() => void downloadOriginal()}>
                        View original file <ArrowUpRight size={15} />
                      </button>
                    </div>
                  </section>
                  )}

                  {activeView === 'reports' && (
                    <section className="panel report-history-panel" aria-label="Report download history">
                      <div className="report-history-heading">
                        <div>
                          <span className="eyebrow"><span className="eyebrow-line" />REPORTS</span>
                          <h2>Downloaded reports</h2>
                          <p>Reports are recorded in this browser and remain tied to the dataset version used to generate them.</p>
                        </div>
                        <button className="button button-primary" onClick={downloadPdfReport}>
                          <ArrowDownToLine size={16} /> Generate current report
                        </button>
                      </div>
                      {reportHistory.filter((item) => item.dataset_id === activeDataset.id).length > 0 ? (
                        <ul className="report-history-list">
                          {reportHistory
                            .filter((item) => item.dataset_id === activeDataset.id)
                            .map((item, index) => (
                              <li key={`${item.dataset_id}-${item.version}-${item.downloaded_at}-${index}`}>
                                <div className="report-history-file">
                                  <span className="report-history-icon"><FileSpreadsheet size={18} /></span>
                                  <span>
                                    <strong>{item.dataset_name}-v{item.version}-report.pdf</strong>
                                    <small>Version {item.version} · Downloaded {new Date(item.downloaded_at).toLocaleString()}</small>
                                  </span>
                                </div>
                                <button
                                  className="button button-secondary button-small"
                                  type="button"
                                  onClick={() => redownloadReport(item)}
                                >
                                  <ArrowDownToLine size={14} /> Download again
                                </button>
                              </li>
                            ))}
                        </ul>
                      ) : (
                        <div className="report-history-empty">
                          <FileSpreadsheet size={20} />
                          <strong>No reports downloaded yet</strong>
                          <p>Generate a PDF report to add its version and download time to this browser’s history.</p>
                        </div>
                      )}
                      <p className="report-history-note">History is local to this browser; it is not synced to other devices or workspace users.</p>
                    </section>
                  )}

                  {visitedViews.has('explore') && <div className="view-panel" hidden={activeView !== 'explore'}><Suspense fallback={<div className="loading-panel eda-loading"><LoaderCircle size={20} className="spin" /> Preparing analytics…</div>}>
                    <EdaExplorer
                      key={activeDataset.id}
                      datasetId={activeDataset.id}
                      columns={profile.columns}
                    />
                  </Suspense></div>}
                  {(visitedViews.has('overview') || visitedViews.has('insights')) && <div className="view-panel" hidden={activeView !== 'overview' && activeView !== 'insights'}><Suspense fallback={<div className="loading-panel eda-loading"><LoaderCircle size={20} className="spin" /> Preparing business insights…</div>}>
                    <BusinessInsights
                      key={`${activeDataset.id}-v${activeDataset.active_version}`}
                      datasetId={activeDataset.id}
                      activeVersion={activeDataset.active_version}
                      compact={activeView === 'overview'}
                      onViewAll={() => navigateTo('insights')}
                      onExplore={() => navigateTo('explore')}
                    />
                  </Suspense></div>}
                  {(visitedViews.has('analyst') || visitedViews.has('history')) && <div className="view-panel" hidden={activeView !== 'analyst' && activeView !== 'history'}><Suspense fallback={<div className="loading-panel eda-loading"><LoaderCircle size={20} className="spin" /> Preparing AI Analyst…</div>}>
                    <AiAnalyst
                      key={activeDataset.id}
                      datasetId={activeDataset.id}
                      datasetName={activeDataset.name}
                      activeVersion={activeDataset.active_version}
                      columns={profile.columns}
                      historyOnly={activeView === 'history'}
                    />
                  </Suspense></div>}
                  {visitedViews.has('cleaning') && <div className="view-panel" hidden={activeView !== 'cleaning'}><CleaningStudio
                    key={activeDataset.id}
                    dataset={activeDataset}
                    onDatasetUpdated={updateDataset}
                    onError={setError}
                    onNotice={setNotice}
                  /></div>}
                </>
              )}
            </>
          )}

          {!activeDataset && isLoading && (
            <div className="loading-panel initial-loading"><LoaderCircle size={23} className="spin" /><span>Loading your workspace…</span></div>
          )}

          <footer className="page-footer">
            <span>DataCraft AI Studio <span className="footer-dot">·</span> Deterministic profiling, explainable by design.</span>
            <span><ShieldCheck size={14} /> Your original data is never modified.</span>
          </footer>
        </div>
      </main>
      {mobileMenuOpen && <button className="sidebar-backdrop" onClick={() => setMobileMenuOpen(false)} aria-label="Close navigation overlay" />}
      {showClearSessionDialog && (
        <div className="dialog-backdrop" onMouseDown={(event) => {
          if (event.target === event.currentTarget) setShowClearSessionDialog(false)
        }}>
          <section className="confirm-dialog" role="dialog" aria-modal="true" aria-labelledby="clear-session-title">
            <div className="dialog-icon"><RotateCcw size={19} /></div>
            <h2 id="clear-session-title">Clear this session?</h2>
            <p>This returns the dashboard to the overview and clears the active dataset from this view. Saved datasets and their versions will remain in your workspace.</p>
            <div className="dialog-actions">
              <button className="button button-secondary" onClick={() => setShowClearSessionDialog(false)}>Keep working</button>
              <button className="button button-primary" onClick={clearSession}><RotateCcw size={14} /> Clear session</button>
            </div>
          </section>
        </div>
      )}
      {datasetToDelete && (
        <div className="dialog-backdrop" onMouseDown={(event) => {
          if (event.target === event.currentTarget && !isDeletingDataset) {
            setDatasetToDelete(null)
            setDeleteConfirmation('')
          }
        }}>
          <section className="confirm-dialog" role="dialog" aria-modal="true" aria-labelledby="delete-dataset-title">
            <div className="dialog-icon dialog-icon-danger"><Trash2 size={19} /></div>
            <h2 id="delete-dataset-title">Permanently delete {datasetToDelete.name}?</h2>
            <p>This permanently removes the original upload, all cleaned versions, cleaning audit history, and saved Analyst history. This cannot be undone. Type <strong>{datasetToDelete.name}</strong> to confirm.</p>
            <label className="delete-confirmation-label" htmlFor="delete-dataset-confirmation">Dataset name</label>
            <input
              id="delete-dataset-confirmation"
              className="delete-confirmation-input"
              autoComplete="off"
              value={deleteConfirmation}
              onChange={(event) => setDeleteConfirmation(event.target.value)}
            />
            <div className="dialog-actions">
              <button
                className="button button-secondary"
                onClick={() => {
                  setDatasetToDelete(null)
                  setDeleteConfirmation('')
                }}
                disabled={isDeletingDataset}
              >
                Cancel
              </button>
              <button
                className="button button-danger"
                onClick={() => void deleteDataset()}
                disabled={isDeletingDataset || deleteConfirmation !== datasetToDelete.name}
              >
                {isDeletingDataset
                  ? <LoaderCircle size={14} className="spin" />
                  : <Trash2 size={14} />}
                {isDeletingDataset ? 'Deleting…' : 'Delete permanently'}
              </button>
            </div>
          </section>
        </div>
      )}
    </div>
  )
}

function MetricCard({
  label,
  value,
  note,
  icon,
  accent,
}: {
  label: string
  value: string
  note: string
  icon: ReactNode
  accent: 'mint' | 'sage' | 'amber' | 'lavender'
}) {
  return (
    <article className="metric-card">
      <div className={`metric-icon metric-icon-${accent}`}>{icon}</div>
      <span className="metric-label">{label}</span>
      <strong className="metric-value">{value}</strong>
      <span className="metric-note">{note}</span>
    </article>
  )
}

export default App
