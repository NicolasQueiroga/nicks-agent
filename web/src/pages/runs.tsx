import { useState, useEffect, useRef } from 'react'
import { useQuery, useMutation, useQueryClient, keepPreviousData } from '@tanstack/react-query'
import {
  RefreshCw,
  XCircle,
  RotateCcw,
  Filter,
  ChevronDown,
  Clock,
  CheckCircle,
  AlertCircle,
  Loader2,
  Ban,
  Copy,
  Activity,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { ConfirmDialog } from '@/components/ui/dialog'
import { Dropdown, DropdownItem } from '@/components/ui/dropdown'
import { Pagination } from '@/components/ui/pagination'
import { EventTimeline } from '@/components/event-timeline'
import { usePagination } from '@/hooks/usePagination'
import { api } from '@/api/client'
import type { Run } from '@/types/api'

const STATUS_OPTIONS = [
  { value: '', label: 'All Statuses' },
  { value: 'queued', label: 'Queued' },
  { value: 'running', label: 'Running' },
  { value: 'completed', label: 'Completed' },
  { value: 'failed', label: 'Failed' },
  { value: 'cancelled', label: 'Cancelled' },
]

const statusConfig: Record<
  string,
  {
    icon: typeof Clock
    variant: 'outline' | 'default' | 'success' | 'destructive' | 'secondary'
    color: string
    spin?: boolean
  }
> = {
  queued: { icon: Clock, variant: 'outline', color: 'text-muted-foreground' },
  running: { icon: Loader2, variant: 'default', color: 'text-blue-400', spin: true },
  completed: { icon: CheckCircle, variant: 'success', color: 'text-green-400' },
  failed: { icon: AlertCircle, variant: 'destructive', color: 'text-red-400' },
  cancelled: { icon: Ban, variant: 'secondary', color: 'text-muted-foreground' },
}

export function RunsPage() {
  const [selectedRun, setSelectedRun] = useState<Run | null>(null)
  const [confirmCancel, setConfirmCancel] = useState<Run | null>(null)
  const [confirmRetry, setConfirmRetry] = useState<Run | null>(null)
  const [highlightRunId, setHighlightRunId] = useState<string | null>(null)
  const runRefs = useRef<Map<string, HTMLTableRowElement>>(new Map())
  const queryClient = useQueryClient()

  const { page, limit, offset, setPage, setLimit, getParam, setParam, setParams } = usePagination({
    defaultLimit: 20,
  })

  const statusFilter = getParam('status') || ''
  const threadFilter = getParam('thread_id') || ''

  const { data: runsCount } = useQuery({
    queryKey: ['runs', 'count', statusFilter, threadFilter],
    queryFn: () =>
      api.runs.count({
        status: statusFilter || undefined,
        thread_id: threadFilter || undefined,
      }),
    placeholderData: keepPreviousData,
  })

  const {
    data: runs,
    isLoading,
    refetch,
  } = useQuery({
    queryKey: ['runs', statusFilter, threadFilter, limit, offset],
    queryFn: () =>
      api.runs.list({
        status: statusFilter || undefined,
        thread_id: threadFilter || undefined,
        limit,
        offset,
      }),
    refetchInterval: 10000, // Auto-refresh every 10s
    placeholderData: keepPreviousData,
  })

  const totalPages = Math.ceil((runsCount?.count || 0) / limit)

  // Reset to page 1 if current page exceeds total pages
  useEffect(() => {
    if (totalPages > 0 && page > totalPages) {
      setPage(totalPages)
    }
  }, [totalPages, page, setPage])

  const cancelMutation = useMutation({
    mutationFn: api.runs.cancel,
    onSuccess: () => {
      setConfirmCancel(null)
      queryClient.invalidateQueries({ queryKey: ['runs'] })
    },
  })

  const retryMutation = useMutation({
    mutationFn: api.runs.retry,
    onSuccess: () => {
      setConfirmRetry(null)
      queryClient.invalidateQueries({ queryKey: ['runs'] })
    },
  })

  const getStatusConfig = (status: Run['status']) => statusConfig[status] || statusConfig.queued

  const copyRunLink = (run: Run) => {
    const url = new URL(window.location.href)
    url.searchParams.set('run', run.id)
    navigator.clipboard.writeText(url.toString())
  }

  // Check if a specific run is selected via URL
  const urlRunId = getParam('run')
  const { data: urlRun } = useQuery({
    queryKey: ['run', urlRunId],
    queryFn: () => api.runs.get(urlRunId!),
    enabled: !!urlRunId && !selectedRun,
  })

  // Show URL-specified run if no run is selected
  const displayRun = selectedRun || urlRun || null

  // Scroll to and highlight the selected run
  useEffect(() => {
    const runId = urlRunId || selectedRun?.id
    if (runId && runs) {
      // Small delay to ensure the row is rendered
      const timer = setTimeout(() => {
        const runEl = runRefs.current.get(runId)
        if (runEl) {
          runEl.scrollIntoView({ behavior: 'smooth', block: 'center' })
          setHighlightRunId(runId)
          // Remove highlight after animation
          setTimeout(() => setHighlightRunId(null), 2000)
        }
      }, 100)
      return () => clearTimeout(timer)
    }
  }, [urlRunId, selectedRun?.id, runs])

  // Fetch events for the selected run
  const { data: runEvents, isLoading: eventsLoading } = useQuery({
    queryKey: ['run', displayRun?.id, 'events'],
    queryFn: () => api.runs.events(displayRun!.id),
    enabled: !!displayRun?.id,
    // Auto-refresh for active runs
    refetchInterval: displayRun?.status === 'running' || displayRun?.status === 'queued' ? 2000 : false,
  })

  return (
    <div className="space-y-8">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold">Runs</h1>
          <p className="text-muted-foreground">
            Monitor and manage generation runs ({runsCount?.count || 0} total)
          </p>
        </div>
        <Button variant="outline" onClick={() => refetch()}>
          <RefreshCw className="mr-2 h-4 w-4" />
          Refresh
        </Button>
      </div>

      {/* Filters */}
      <Card>
        <CardContent className="pt-6">
          <div className="flex flex-wrap gap-4">
            <div className="flex items-center gap-2">
              <Filter className="h-4 w-4 text-muted-foreground" />
              <span className="text-sm text-muted-foreground">Filters:</span>
            </div>

            <Dropdown
              trigger={
                <Button variant="outline" size="sm">
                  {STATUS_OPTIONS.find((o) => o.value === statusFilter)?.label || 'Status'}
                  <ChevronDown className="ml-2 h-4 w-4" />
                </Button>
              }
              align="start"
            >
              {STATUS_OPTIONS.map((option) => (
                <DropdownItem
                  key={option.value}
                  onClick={() => setParams({ status: option.value || null, page: null })}
                >
                  {option.label}
                </DropdownItem>
              ))}
            </Dropdown>

            <Input
              placeholder="Filter by thread ID..."
              value={threadFilter}
              onChange={(e) => setParams({ thread_id: e.target.value || null, page: null })}
              className="h-8 w-64"
            />

            {(statusFilter || threadFilter) && (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setParams({ status: null, thread_id: null, page: null })}
              >
                Clear filters
              </Button>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Runs Table */}
      <Card>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-border">
                  <th className="px-6 py-3 text-left text-sm font-medium text-muted-foreground">
                    Status
                  </th>
                  <th className="px-6 py-3 text-left text-sm font-medium text-muted-foreground">
                    Run ID
                  </th>
                  <th className="px-6 py-3 text-left text-sm font-medium text-muted-foreground">
                    Thread
                  </th>
                  <th className="px-6 py-3 text-left text-sm font-medium text-muted-foreground">
                    Created
                  </th>
                  <th className="px-6 py-3 text-left text-sm font-medium text-muted-foreground">
                    Duration
                  </th>
                  <th className="px-6 py-3 text-right text-sm font-medium text-muted-foreground">
                    Actions
                  </th>
                </tr>
              </thead>
              <tbody>
                {isLoading ? (
                  <tr>
                    <td colSpan={6} className="px-6 py-8 text-center text-muted-foreground">
                      Loading runs...
                    </td>
                  </tr>
                ) : !runs || runs.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-6 py-8 text-center text-muted-foreground">
                      No runs found
                    </td>
                  </tr>
                ) : (
                  runs.map((run) => {
                    const config = getStatusConfig(run.status)
                    const StatusIcon = config.icon
                    const duration =
                      run.finished_at && run.started_at
                        ? Math.round(
                            (new Date(run.finished_at).getTime() -
                              new Date(run.started_at).getTime()) /
                              1000
                          )
                        : null

                    const isHighlighted = highlightRunId === run.id
                    const isSelected = displayRun?.id === run.id

                    return (
                      <tr
                        key={run.id}
                        ref={(el) => {
                          if (el) runRefs.current.set(run.id, el)
                        }}
                        className={`border-b border-border hover:bg-muted/50 cursor-pointer transition-all duration-500 ${
                          isSelected ? 'bg-muted/50' : ''
                        } ${
                          isHighlighted ? 'ring-2 ring-primary ring-inset bg-primary/10 animate-pulse' : ''
                        }`}
                        onClick={() => {
                          setSelectedRun(run)
                          setParam('run', run.id)
                        }}
                      >
                        <td className="px-6 py-4">
                          <Badge variant={config.variant} className="gap-1">
                            <StatusIcon
                              className={`h-3 w-3 ${config.color} ${config.spin ? 'animate-spin' : ''}`}
                            />
                            {run.status}
                          </Badge>
                        </td>
                        <td className="px-6 py-4">
                          <code className="text-sm">{run.id.slice(0, 8)}...</code>
                        </td>
                        <td className="px-6 py-4">
                          <code className="text-sm text-muted-foreground">
                            {run.thread_id.slice(0, 8)}...
                          </code>
                        </td>
                        <td className="px-6 py-4 text-sm text-muted-foreground">
                          {new Date(run.created_at).toLocaleString()}
                        </td>
                        <td className="px-6 py-4 text-sm text-muted-foreground">
                          {duration !== null ? `${duration}s` : '-'}
                        </td>
                        <td className="px-6 py-4 text-right">
                          <div
                            className="flex justify-end gap-1"
                            onClick={(e) => e.stopPropagation()}
                          >
                            {(run.status === 'queued' || run.status === 'running') && (
                              <Button
                                variant="ghost"
                                size="sm"
                                onClick={() => setConfirmCancel(run)}
                              >
                                <XCircle className="h-4 w-4" />
                              </Button>
                            )}
                            {run.status === 'failed' && (
                              <Button
                                variant="ghost"
                                size="sm"
                                onClick={() => setConfirmRetry(run)}
                              >
                                <RotateCcw className="h-4 w-4" />
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    )
                  })
                )}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          {(totalPages > 0 || (runsCount?.count ?? 0) > 0) && (
            <div className="border-t border-border p-4">
              <Pagination
                page={page}
                totalPages={totalPages}
                totalItems={runsCount?.count ?? 0}
                limit={limit}
                onPageChange={setPage}
                onLimitChange={setLimit}
              />
            </div>
          )}
        </CardContent>
      </Card>

      {/* Run Details Panel */}
      {displayRun && (
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle className="text-lg">Run Details</CardTitle>
              <div className="flex gap-2">
                <Button variant="outline" size="sm" onClick={() => copyRunLink(displayRun)}>
                  <Copy className="mr-2 h-4 w-4" />
                  Copy Link
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setSelectedRun(null)
                    setParam('run', null)
                  }}
                >
                  Close
                </Button>
              </div>
            </div>
          </CardHeader>
          <CardContent>
            <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
              <div>
                <p className="text-sm text-muted-foreground">Run ID</p>
                <p className="break-all font-mono text-sm">{displayRun.id}</p>
              </div>
              <div>
                <p className="text-sm text-muted-foreground">Thread ID</p>
                <p className="break-all font-mono text-sm">{displayRun.thread_id}</p>
              </div>
              <div>
                <p className="text-sm text-muted-foreground">Status</p>
                <Badge variant={getStatusConfig(displayRun.status).variant}>
                  {displayRun.status}
                </Badge>
              </div>
              <div>
                <p className="text-sm text-muted-foreground">Created</p>
                <p className="text-sm">{new Date(displayRun.created_at).toLocaleString()}</p>
              </div>
              {displayRun.started_at && (
                <div>
                  <p className="text-sm text-muted-foreground">Started</p>
                  <p className="text-sm">{new Date(displayRun.started_at).toLocaleString()}</p>
                </div>
              )}
              {displayRun.finished_at && (
                <div>
                  <p className="text-sm text-muted-foreground">Finished</p>
                  <p className="text-sm">{new Date(displayRun.finished_at).toLocaleString()}</p>
                </div>
              )}
              <div>
                <p className="text-sm text-muted-foreground">Retries</p>
                <p className="text-sm">
                  {displayRun.retry_count} / {displayRun.max_retries}
                </p>
              </div>
              {displayRun.original_run_id && (
                <div>
                  <p className="text-sm text-muted-foreground">Original Run</p>
                  <p className="break-all font-mono text-sm">{displayRun.original_run_id}</p>
                </div>
              )}
              {displayRun.error && (
                <div className="md:col-span-2 lg:col-span-3">
                  <p className="text-sm text-muted-foreground">Error</p>
                  <p className="text-sm text-destructive">{displayRun.error}</p>
                </div>
              )}
            </div>

            {/* Event Timeline */}
            <div className="mt-6 border-t border-border pt-6">
              <div className="mb-4 flex items-center gap-2">
                <Activity className="h-5 w-5 text-muted-foreground" />
                <h3 className="text-lg font-semibold">Event Timeline</h3>
              </div>
              <EventTimeline
                events={runEvents || []}
                isLoading={eventsLoading}
              />
            </div>
          </CardContent>
        </Card>
      )}

      {/* Cancel Confirmation */}
      <ConfirmDialog
        open={!!confirmCancel}
        onOpenChange={(open) => !open && setConfirmCancel(null)}
        title="Cancel Run?"
        description="This will attempt to cancel the run. The cancellation may take a moment to complete."
        confirmText="Cancel Run"
        variant="destructive"
        onConfirm={() => confirmCancel && cancelMutation.mutate(confirmCancel.id)}
        loading={cancelMutation.isPending}
      />

      {/* Retry Confirmation */}
      <ConfirmDialog
        open={!!confirmRetry}
        onOpenChange={(open) => !open && setConfirmRetry(null)}
        title="Retry Run?"
        description={`This will create a new run to retry the failed generation. Retry ${(confirmRetry?.retry_count || 0) + 1} of ${confirmRetry?.max_retries || 3}.`}
        confirmText="Retry"
        onConfirm={() => confirmRetry && retryMutation.mutate(confirmRetry.id)}
        loading={retryMutation.isPending}
      />
    </div>
  )
}
