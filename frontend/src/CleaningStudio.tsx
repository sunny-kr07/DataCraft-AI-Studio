import { useState } from 'react'
import { requestJson } from './apiClient'
import {
  Check,
  ChevronDown,
  ChevronUp,
  CircleCheck,
  Clock3,
  Eye,
  LoaderCircle,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  X,
} from 'lucide-react'

const API_URL = import.meta.env.VITE_API_URL ?? '/api/v1'

type OperationStatus = 'proposed' | 'approved' | 'rejected' | 'applied' | 'failed'
type Operation = {
  id: string
  dataset_version_id: string
  operation_type: string
  column_name: string | null
  parameters: Record<string, string>
  status: OperationStatus
  rows_affected: number | null
  cells_affected: number | null
  before_metrics: { missing_cells: number; duplicate_rows: number } | null
  after_metrics: { missing_cells: number; duplicate_rows: number } | null
  created_at: string
  applied_at: string | null
}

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

type Preview = {
  before: { row_count: number; missing_cells: number; duplicate_rows: number }
  after: { row_count: number; missing_cells: number; duplicate_rows: number }
  before_rows: Array<Record<string, string | number | boolean | null>>
  after_rows: Array<Record<string, string | number | boolean | null>>
  operations: Operation[]
  rows_affected: number
  cells_affected: number
}

type Version = {
  id: string
  version_number: number
  parent_version_id: string | null
  change_summary: {
    operation?: string
    operations?: string[]
    rows_before?: number
    rows_after?: number
  }
  created_at: string
  is_active: boolean
}

async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  return requestJson(
    `${API_URL}${path}`,
    init,
    'The cleaning action could not be completed.',
  )
}

function operationLabel(operation: Operation): string {
  if (operation.operation_type === 'fill_missing') {
    return `Fill missing values${operation.column_name ? ` in ${operation.column_name}` : ''}`
  }
  if (operation.operation_type === 'trim_whitespace') {
    return `Trim extra whitespace${operation.column_name ? ` in ${operation.column_name}` : ''}`
  }
  if (operation.operation_type === 'drop_duplicates') return 'Remove exact duplicate rows'
  if (operation.operation_type === 'restore_original') return 'Restore original dataset'
  return operation.operation_type.replaceAll('_', ' ')
}

function versionLabel(version: Version): string {
  const operation = version.change_summary.operation
  if (operation === 'upload') return 'Original upload'
  if (operation === 'restore_original') return 'Restored original dataset'
  return `Applied ${version.change_summary.operations?.length ?? 0} cleaning change(s)`
}

function formatTime(value: string): string {
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  }).format(new Date(value))
}

function SampleRows({
  title,
  rows,
}: {
  title: string
  rows: Array<Record<string, string | number | boolean | null>>
}) {
  const columns = rows[0] ? Object.keys(rows[0]) : []
  return (
    <div className="clean-sample">
      <strong>{title}</strong>
      {rows.length === 0 ? (
        <p>No rows in this preview.</p>
      ) : (
        <div className="table-scroll clean-table-scroll">
          <table>
            <thead>
              <tr>{columns.map((column) => <th key={column}>{column}</th>)}</tr>
            </thead>
            <tbody>
              {rows.map((row, index) => (
                <tr key={index}>
                  {columns.map((column) => (
                    <td key={column}>{row[column] === null ? 'empty' : String(row[column])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function CleaningStudio({
  dataset,
  onDatasetUpdated,
  onError,
  onNotice,
}: {
  dataset: Dataset
  onDatasetUpdated: (dataset: Dataset) => void
  onError: (message: string) => void
  onNotice: (message: string) => void
}) {
  const [proposals, setProposals] = useState<Operation[]>([])
  const [versions, setVersions] = useState<Version[]>([])
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [previewedIds, setPreviewedIds] = useState<string[]>([])
  const [preview, setPreview] = useState<Preview | null>(null)
  const [isLoading, setIsLoading] = useState(false)
  const [isActionPending, setIsActionPending] = useState(false)
  const [isExpanded, setIsExpanded] = useState(false)
  const [showRestoreDialog, setShowRestoreDialog] = useState(false)

  const loadOperations = async () => {
    setIsLoading(true)
    onError('')
    try {
      const [log, versionList] = await Promise.all([
        apiRequest<{ proposals: Operation[] }>(`/datasets/${dataset.id}/cleaning/log`),
        apiRequest<{ versions: Version[] }>(`/datasets/${dataset.id}/versions`),
      ])
      setProposals(log.proposals)
      setVersions(versionList.versions)
      setSelectedIds([])
      setPreviewedIds([])
      setPreview(null)
      setIsExpanded(true)
    } catch (error) {
      onError(error instanceof Error ? error.message : 'Unable to load the cleaning history.')
    } finally {
      setIsLoading(false)
    }
  }

  const refreshHistory = async () => {
    const [log, versionList] = await Promise.all([
      apiRequest<{ proposals: Operation[] }>(`/datasets/${dataset.id}/cleaning/log`),
      apiRequest<{ versions: Version[] }>(`/datasets/${dataset.id}/versions`),
    ])
    setProposals(log.proposals)
    setVersions(versionList.versions)
  }

  const generateProposals = async () => {
    setIsActionPending(true)
    onError('')
    try {
      const result = await apiRequest<{ proposals: Operation[] }>(
        `/datasets/${dataset.id}/cleaning/proposals`,
        { method: 'POST' },
      )
      setProposals(result.proposals)
      setSelectedIds(result.proposals.map((proposal) => proposal.id))
      setPreviewedIds([])
      setPreview(null)
      setIsExpanded(true)
      if (result.proposals.length === 0) {
        onNotice('No supported cleaning suggestions were detected in this version.')
      } else {
        onNotice(`${result.proposals.length} deterministic cleaning suggestion(s) ready to review.`)
      }
    } catch (error) {
      onError(error instanceof Error ? error.message : 'Unable to generate cleaning suggestions.')
    } finally {
      setIsActionPending(false)
    }
  }

  const previewChanges = async () => {
    setIsActionPending(true)
    onError('')
    try {
      const result = await apiRequest<Preview>(
        `/datasets/${dataset.id}/cleaning/preview`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ operation_ids: selectedIds }),
        },
      )
      setPreview(result)
      setPreviewedIds(selectedIds)
    } catch (error) {
      onError(error instanceof Error ? error.message : 'Unable to preview these changes.')
    } finally {
      setIsActionPending(false)
    }
  }

  const updateOperation = async (
    operation: Operation,
    action: 'approve' | 'reject',
  ) => {
    setIsActionPending(true)
    onError('')
    try {
      const result = await apiRequest<Operation>(
        `/datasets/${dataset.id}/cleaning/operations/${operation.id}/${action}`,
        { method: 'POST' },
      )
      setProposals((current) => current.map((item) => item.id === result.id ? result : item))
      if (action === 'approve') {
        setSelectedIds((current) => current.includes(result.id) ? current : [...current, result.id])
        onNotice('Change approved. It will only be applied when you choose Apply approved changes.')
      } else {
        setSelectedIds((current) => current.filter((id) => id !== result.id))
        setPreviewedIds((current) => current.filter((id) => id !== result.id))
        setPreview(null)
      }
    } catch (error) {
      onError(error instanceof Error ? error.message : `Unable to ${action} this proposal.`)
    } finally {
      setIsActionPending(false)
    }
  }

  const applyApproved = async () => {
    setIsActionPending(true)
    onError('')
    try {
      const updatedDataset = await apiRequest<Dataset>(
        `/datasets/${dataset.id}/cleaning/apply`,
        { method: 'POST' },
      )
      onDatasetUpdated(updatedDataset)
      await refreshHistory()
      setSelectedIds([])
      setPreviewedIds([])
      setPreview(null)
      onNotice(`Approved changes were applied as version ${updatedDataset.active_version}. The original remains preserved.`)
    } catch (error) {
      onError(error instanceof Error ? error.message : 'Unable to apply approved changes.')
    } finally {
      setIsActionPending(false)
    }
  }

  const restoreOriginal = async () => {
    setIsActionPending(true)
    onError('')
    try {
      const restored = await apiRequest<Dataset>(
        `/datasets/${dataset.id}/restore-original`,
        { method: 'POST' },
      )
      setShowRestoreDialog(false)
      onDatasetUpdated(restored)
      await refreshHistory()
      setSelectedIds([])
      setPreviewedIds([])
      setPreview(null)
      onNotice(`Original data restored into version ${restored.active_version}. Previous versions are retained.`)
    } catch (error) {
      onError(error instanceof Error ? error.message : 'Unable to restore the original dataset.')
    } finally {
      setIsActionPending(false)
    }
  }

  const activeProposalCount = proposals.filter((proposal) =>
    ['proposed', 'approved'].includes(proposal.status),
  ).length
  const approvedCount = proposals.filter((proposal) => proposal.status === 'approved').length
  const canRestore = dataset.active_version > 1

  return (
    <>
      <section id="cleaning-studio" className="panel cleaning-panel">
        <div className="cleaning-header">
          <div className="cleaning-heading-copy">
            <div className="cleaning-icon"><Sparkles size={17} /></div>
            <div>
              <div className="cleaning-title-row">
                <h2>Cleaning studio</h2>
                <span className="version-badge">Version {dataset.active_version}</span>
              </div>
              <p>Review deterministic suggestions. Nothing changes until you approve and apply.</p>
            </div>
          </div>
          <div className="cleaning-header-actions">
            {canRestore && (
              <button
                className="button button-secondary button-small"
                onClick={() => setShowRestoreDialog(true)}
                disabled={isActionPending}
              >
                <RotateCcw size={14} /> Restore original
              </button>
            )}
            <button
              className="icon-button cleaning-collapse"
              onClick={() => setIsExpanded((current) => !current)}
              aria-label={isExpanded ? 'Collapse cleaning studio' : 'Expand cleaning studio'}
              aria-expanded={isExpanded}
            >
              {isExpanded ? <ChevronUp size={17} /> : <ChevronDown size={17} />}
            </button>
          </div>
        </div>

        {isExpanded && (
          <div className="cleaning-body">
            <div className="cleaning-toolbar">
              <div className="cleaning-explainer">
                <ShieldCheck size={15} />
                <span>Select changes, choose Preview impact below, then approve. Nothing is applied until you choose Apply approved changes.</span>
              </div>
              <div className="cleaning-toolbar-actions">
                <button className="button button-secondary button-small" onClick={() => void loadOperations()} disabled={isLoading || isActionPending}>
                  {isLoading ? <LoaderCircle className="spin" size={14} /> : <Clock3 size={14} />}
                  Audit log
                </button>
                <button className="button button-secondary button-small" onClick={() => void generateProposals()} disabled={isActionPending}>
                  {isActionPending ? <LoaderCircle className="spin" size={14} /> : <Sparkles size={14} />}
                  Generate suggestions
                </button>
              </div>
            </div>

            {proposals.length === 0 ? (
              <div className="cleaning-empty">
                <div className="cleaning-empty-mark"><Sparkles size={17} /></div>
                <div>
                  <strong>Ready to review your data</strong>
                  <p>Generate suggestions for missing values, exact duplicates, and extra whitespace.</p>
                </div>
                <button className="button button-primary button-small" onClick={() => void generateProposals()} disabled={isActionPending}>
                  {isActionPending ? <LoaderCircle className="spin" size={14} /> : <Sparkles size={14} />}
                  Find suggestions
                </button>
              </div>
            ) : (
              <>
                <div className="proposal-list">
                  {proposals.map((proposal) => (
                    <article className={`proposal-card proposal-${proposal.status}`} key={proposal.id}>
                      <label className="proposal-select">
                        <input
                          type="checkbox"
                          checked={selectedIds.includes(proposal.id)}
                          onChange={(event) => {
                            setSelectedIds((current) => event.target.checked
                              ? [...current, proposal.id]
                              : current.filter((id) => id !== proposal.id))
                            setPreviewedIds([])
                            setPreview(null)
                          }}
                          disabled={['rejected', 'applied'].includes(proposal.status) || isActionPending}
                          aria-label={`Select ${operationLabel(proposal)}`}
                        />
                      </label>
                      <div className="proposal-copy">
                        <strong>{operationLabel(proposal)}</strong>
                        <span>
                          {proposal.rows_affected ?? 0} row(s) · {proposal.cells_affected ?? 0} value(s) affected
                          {proposal.parameters.strategy ? ` · ${proposal.parameters.strategy} strategy` : ''}
                        </span>
                      </div>
                      <span className={`operation-status status-${proposal.status}`}>
                        {proposal.status === 'approved' && <Check size={12} />}
                        {proposal.status === 'applied' && <CircleCheck size={12} />}
                        {proposal.status}
                      </span>
                      {proposal.status === 'proposed' && (
                        <div className="proposal-actions">
                          <button
                            className="proposal-approve"
                            onClick={() => void updateOperation(proposal, 'approve')}
                            disabled={isActionPending || !previewedIds.includes(proposal.id)}
                            title={previewedIds.includes(proposal.id) ? 'Approve this previewed change' : 'Preview impact before approving'}
                          >
                            <Check size={13} /> Approve
                          </button>
                          {!previewedIds.includes(proposal.id) && (
                            <span className="proposal-preview-hint">
                              Preview impact first
                            </span>
                          )}
                          <button
                            className="proposal-reject"
                            onClick={() => void updateOperation(proposal, 'reject')}
                            disabled={isActionPending}
                            aria-label={`Reject ${operationLabel(proposal)}`}
                          >
                            <X size={14} />
                          </button>
                        </div>
                      )}
                    </article>
                  ))}
                </div>

                <div className="cleaning-actionbar">
                  <span>{selectedIds.length} selected <span>·</span> {approvedCount} approved <span>·</span> {activeProposalCount} awaiting review</span>
                  <div>
                    <button className="button button-secondary button-small" onClick={() => void previewChanges()} disabled={selectedIds.length === 0 || isActionPending}>
                      {isActionPending ? <LoaderCircle className="spin" size={14} /> : <Eye size={14} />}
                      Preview impact
                    </button>
                    <button className="button button-primary button-small" onClick={() => void applyApproved()} disabled={approvedCount === 0 || isActionPending}>
                      {isActionPending ? <LoaderCircle className="spin" size={14} /> : <Check size={14} />}
                      Apply approved changes
                    </button>
                  </div>
                </div>
              </>
            )}

            {preview && (
              <div className="clean-preview">
                <div className="clean-preview-heading">
                  <div><h3>Before / after preview</h3><p>Preview only — your active dataset has not changed.</p></div>
                  <span>{preview.rows_affected} rows · {preview.cells_affected} values affected</span>
                </div>
                <div className="clean-impact-grid">
                  <div><span>Rows</span><strong>{preview.before.row_count} <span>→</span> {preview.after.row_count}</strong></div>
                  <div><span>Missing values</span><strong>{preview.before.missing_cells} <span>→</span> {preview.after.missing_cells}</strong></div>
                  <div><span>Exact duplicates</span><strong>{preview.before.duplicate_rows} <span>→</span> {preview.after.duplicate_rows}</strong></div>
                </div>
                <div className="clean-sample-grid">
                  <SampleRows title="Before · first 5 rows" rows={preview.before_rows} />
                  <SampleRows title="After · first 5 rows" rows={preview.after_rows} />
                </div>
              </div>
            )}

            {versions.length > 0 && (
              <details className="version-history">
                <summary>Version history <span>{versions.length} versions</span></summary>
                <div className="version-list">
                  {versions.map((version) => (
                    <div className="version-entry" key={version.id}>
                      <div className={`version-marker ${version.is_active ? 'version-marker-active' : ''}`} />
                      <div className="version-entry-copy">
                        <strong>Version {version.version_number} <span>{versionLabel(version)}</span></strong>
                        <small>{formatTime(version.created_at)}</small>
                      </div>
                      {version.is_active && <span className="operation-status status-approved">Active</span>}
                    </div>
                  ))}
                </div>
              </details>
            )}
          </div>
        )}
      </section>

      {showRestoreDialog && (
        <div className="dialog-backdrop" onMouseDown={(event) => {
          if (event.target === event.currentTarget) setShowRestoreDialog(false)
        }}>
          <section className="confirm-dialog" role="dialog" aria-modal="true" aria-labelledby="restore-title">
            <div className="dialog-icon"><RotateCcw size={19} /></div>
            <h2 id="restore-title">Restore the original dataset?</h2>
            <p>This creates a new version from the untouched upload. Existing versions and the audit log stay available.</p>
            <div className="dialog-actions">
              <button className="button button-secondary" onClick={() => setShowRestoreDialog(false)} disabled={isActionPending}>Keep current version</button>
              <button className="button button-primary" onClick={() => void restoreOriginal()} disabled={isActionPending}>
                {isActionPending ? <LoaderCircle className="spin" size={14} /> : <RotateCcw size={14} />}
                Restore original
              </button>
            </div>
          </section>
        </div>
      )}
    </>
  )
}

export default CleaningStudio
