import { useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient, keepPreviousData } from '@tanstack/react-query'
import {
  RefreshCw,
  ChevronDown,
  Activity,
  Clock,
  CheckCircle,
  AlertCircle,
  Loader2,
  Ban,
  ExternalLink,
  Filter,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent } from '@/components/ui/card'
import { Dropdown, DropdownItem } from '@/components/ui/dropdown'
import { Pagination } from '@/components/ui/pagination'
import { usePagination } from '@/hooks/usePagination'
import { api } from '@/api/client'
import type { Run } from '@/types/api'

const TIME_RANGES = [
  { value: '1h', label: 'Last hour', hours: 1 },
  { value: '24h', label: 'Last 24 hours', hours: 24 },
  { value: '7d', label: 'Last 7 days', hours: 24 * 7 },
  { value: '30d', label: 'Last 30 days', hours: 24 * 30 },
  { value: 'all', label: 'All time', hours: null },
]

const STATUS_TABS = [
  { value: '', label: 'All', icon: Activity },
  { value: 'failed', label: 'Failed', icon: AlertCircle, color: 'text-red-500' },
  { value: 'running', label: 'Running', icon: Loader2, color: 'text-blue-500' },
  { value: 'queued', label: 'Queued', icon: Clock, color: 'text-yellow-500' },
  { value: 'completed', label: 'Completed', icon: CheckCircle, color: 'text-green-500' },
  { value: 'cancelled', label: 'Cancelled', icon: Ban, color: 'text-gray-500' },
]

const statusConfig: Record<
  string,
  { icon: typeof Clock; color: string; bgColor: string }
> = {
  queued: { icon: Clock, color: 'text-yellow-500', bgColor: 'bg-yellow-500/10' },
  running: { icon: Loader2, color: 'text-blue-500', bgColor: 'bg-blue-500/10' },
  completed: { icon: CheckCircle, color: 'text-green-500', bgColor: 'bg-green-500/10' },
  failed: { icon: AlertCircle, color: 'text-red-500', bgColor: 'bg-red-500/10' },
  cancelled: { icon: Ban, color: 'text-gray-500', bgColor: 'bg-gray-500/10' },
}

function formatDuration(startedAt: string | null, finishedAt: string | null): string {
  if (!startedAt || !finishedAt) return '-'
  const ms = new Date(finishedAt).getTime() - new Date(startedAt).getTime()
  const seconds = ms / 1000
  if (seconds < 60) return `${seconds.toFixed(1)}s`
  return `${Math.floor(seconds / 60)}m ${(seconds % 60).toFixed(0)}s`
}

function formatTime(dateStr: string): string {
  const date = new Date(dateStr)
  const now = new Date()
  const diffMs = now.getTime() - date.getTime()
  const diffHours = diffMs / (1000 * 60 * 60)
  
  if (diffHours < 24) {
    return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  }
  return date.toLocaleDateString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

function truncate(str: string, maxLen: number): string {
  if (str.length <= maxLen) return str
  return str.slice(0, maxLen - 3) + '...'
}

export function RunsPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { page, limit, offset, setPage, getParam, setParams } = usePagination({ defaultLimit: 50 })

  const statusFilter = getParam('status') || ''
  const timeRange = getParam('time') || '24h'

  // Calculate time filter
  const timeConfig = TIME_RANGES.find((t) => t.value === timeRange)
  const createdAfter = timeConfig?.hours
    ? new Date(Date.now() - timeConfig.hours * 60 * 60 * 1000).toISOString()
    : undefined

  // Fetch stats for tabs
  const { data: stats } = useQuery({
    queryKey: ['runs', 'stats', createdAfter],
    queryFn: () => api.runs.stats({ created_after: createdAfter }),
    staleTime: 1000 * 60, // 1 minute
    // No auto-refetch - user can click Refresh button
  })

  // Fetch runs
  const { data: runs, isLoading, refetch } = useQuery({
    queryKey: ['runs', 'list', statusFilter, createdAfter, page, limit],
    queryFn: () =>
      api.runs.list({
        status: statusFilter || undefined,
        created_after: createdAfter,
        limit,
        offset,
      }),
    placeholderData: keepPreviousData,
    staleTime: 1000 * 30, // 30 seconds
    // Only auto-refetch for active runs
    refetchInterval: statusFilter === 'running' || statusFilter === 'queued' ? 5000 : false,
  })

  // Get count for pagination
  const totalCount = statusFilter
    ? stats?.by_status[statusFilter as keyof typeof stats.by_status] || 0
    : stats?.total || 0
  const totalPages = Math.ceil(totalCount / limit)

  const handleStatusChange = (status: string) => {
    setParams({ status: status || null, page: null })
  }

  const handleTimeChange = (time: string) => {
    setParams({ time: time || null, page: null })
  }

  const handleRefresh = () => {
    queryClient.invalidateQueries({ queryKey: ['runs'] })
    refetch()
  }

  const jumpToChat = async (run: Run) => {
    try {
      // Fetch run details to get user info and output message
      const details = await api.runs.details(run.id)
      
      if (details.user) {
        const params = new URLSearchParams()
        params.set('user', details.user.id)
        params.set('thread', run.thread_id)
        
        // Use output_message.id (the assistant message) for highlighting
        // This is the message that should be highlighted when viewing the run
        if (details.output_message?.id) {
          params.set('message', details.output_message.id)
        } else {
          // Fallback: use message_id from run metadata (same as output_message.id)
          const metadata = run.metadata || run.metadata_
          const msgId = metadata?.message_id as string | undefined
          if (msgId) {
            params.set('message', msgId)
          }
        }
        
        navigate(`/users?${params.toString()}`)
      } else {
        // No user context - try to navigate with thread only
        // This can happen for orphaned runs
        const params = new URLSearchParams()
        params.set('thread', run.thread_id)
        navigate(`/users?${params.toString()}`)
      }
    } catch (error) {
      console.error('Failed to fetch run details:', error)
      // Fallback: navigate to thread without message highlight
      navigate(`/users?thread=${run.thread_id}`)
    }
  }

  const currentTimeLabel = TIME_RANGES.find((t) => t.value === timeRange)?.label || 'All time'

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold flex items-center gap-2">
            <Activity className="h-8 w-8" />
            Runs Monitor
          </h1>
          <p className="text-muted-foreground">
            System-wide run monitoring and triage
          </p>
        </div>
        <div className="flex items-center gap-2">
          {/* Time Range Filter */}
          <Dropdown
            trigger={
              <Button variant="outline" size="sm" className="min-w-[140px] justify-between">
                <Filter className="h-4 w-4 mr-2" />
                {currentTimeLabel}
                <ChevronDown className="h-4 w-4 ml-2" />
              </Button>
            }
          >
            {TIME_RANGES.map((range) => (
              <DropdownItem
                key={range.value}
                onClick={() => handleTimeChange(range.value)}
                className={timeRange === range.value ? 'bg-muted' : ''}
              >
                {range.label}
              </DropdownItem>
            ))}
          </Dropdown>
          <Button variant="outline" size="sm" onClick={handleRefresh}>
            <RefreshCw className="h-4 w-4 mr-2" />
            Refresh
          </Button>
        </div>
      </div>

      {/* Stats Cards */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
        <Card className="col-span-2 md:col-span-1">
          <CardContent className="pt-4">
            <div className="text-2xl font-bold">{stats?.total?.toLocaleString() || '-'}</div>
            <p className="text-xs text-muted-foreground">Total Runs</p>
          </CardContent>
        </Card>
        <Card className={stats?.by_status.failed ? 'border-red-500/50' : ''}>
          <CardContent className="pt-4">
            <div className="text-2xl font-bold text-red-500">
              {stats?.by_status.failed?.toLocaleString() || '0'}
            </div>
            <p className="text-xs text-muted-foreground">Failed</p>
          </CardContent>
        </Card>
        <Card className={stats?.by_status.running ? 'border-blue-500/50' : ''}>
          <CardContent className="pt-4">
            <div className="text-2xl font-bold text-blue-500">
              {stats?.by_status.running?.toLocaleString() || '0'}
            </div>
            <p className="text-xs text-muted-foreground">Running</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="pt-4">
            <div className="text-2xl font-bold text-green-500">
              {stats?.by_status.completed?.toLocaleString() || '0'}
            </div>
            <p className="text-xs text-muted-foreground">Completed</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="pt-4">
            <div className="text-2xl font-bold text-yellow-500">
              {stats?.by_status.queued?.toLocaleString() || '0'}
            </div>
            <p className="text-xs text-muted-foreground">Queued</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="pt-4">
            <div className="text-2xl font-bold">
              {stats?.avg_duration_ms ? `${(stats.avg_duration_ms / 1000).toFixed(1)}s` : '-'}
            </div>
            <p className="text-xs text-muted-foreground">Avg Duration</p>
          </CardContent>
        </Card>
      </div>

      {/* Status Tabs */}
      <div className="flex items-center gap-1 border-b border-border">
        {STATUS_TABS.map((tab) => {
          const count = tab.value
            ? stats?.by_status[tab.value as keyof typeof stats.by_status]
            : stats?.total
          const isActive = statusFilter === tab.value

          return (
            <button
              key={tab.value}
              onClick={() => handleStatusChange(tab.value)}
              className={`flex items-center gap-2 px-4 py-2 text-sm font-medium border-b-2 transition-colors ${
                isActive
                  ? 'border-primary text-foreground'
                  : 'border-transparent text-muted-foreground hover:text-foreground'
              }`}
            >
              <tab.icon className={`h-4 w-4 ${tab.color || ''} ${tab.value === 'running' && isActive ? 'animate-spin' : ''}`} />
              {tab.label}
              {count !== undefined && count > 0 && (
                <Badge variant={isActive ? 'default' : 'secondary'} className="text-xs">
                  {count.toLocaleString()}
                </Badge>
              )}
            </button>
          )
        })}
      </div>

      {/* Runs Table */}
      <Card>
        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-border bg-muted/30">
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wider">
                    Status
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wider">
                    Input Preview
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wider">
                    Duration
                  </th>
                  <th className="px-4 py-3 text-left text-xs font-medium text-muted-foreground uppercase tracking-wider">
                    Time
                  </th>
                  <th className="px-4 py-3 text-right text-xs font-medium text-muted-foreground uppercase tracking-wider">
                    Action
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {isLoading ? (
                  <tr>
                    <td colSpan={5} className="px-4 py-12 text-center">
                      <Loader2 className="h-6 w-6 animate-spin mx-auto text-muted-foreground" />
                      <p className="mt-2 text-sm text-muted-foreground">Loading runs...</p>
                    </td>
                  </tr>
                ) : runs?.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="px-4 py-12 text-center text-muted-foreground">
                      <Activity className="h-12 w-12 mx-auto mb-4 opacity-20" />
                      <p>No runs found</p>
                      <p className="text-sm mt-1">Try adjusting your filters</p>
                    </td>
                  </tr>
                ) : (
                  runs?.map((run) => {
                    const config = statusConfig[run.status] || statusConfig.queued
                    const StatusIcon = config.icon
                    const triggerText = run.metadata?.trigger_message_id
                      ? 'Click to view'
                      : '-'

                    return (
                      <tr
                        key={run.id}
                        className="hover:bg-muted/30 transition-colors cursor-pointer"
                        onClick={() => jumpToChat(run)}
                      >
                        <td className="px-4 py-3">
                          <div className={`inline-flex items-center gap-2 px-2 py-1 rounded ${config.bgColor}`}>
                            <StatusIcon
                              className={`h-4 w-4 ${config.color} ${run.status === 'running' ? 'animate-spin' : ''}`}
                            />
                            <span className={`text-sm font-medium ${config.color}`}>
                              {run.status}
                            </span>
                          </div>
                          {run.error && (
                            <p className="mt-1 text-xs text-red-500 truncate max-w-[200px]">
                              {truncate(run.error, 40)}
                            </p>
                          )}
                        </td>
                        <td className="px-4 py-3">
                          <p className="text-sm text-muted-foreground">
                            {triggerText}
                          </p>
                          <p className="text-xs text-muted-foreground/60 font-mono">
                            {run.id.slice(0, 12)}...
                          </p>
                        </td>
                        <td className="px-4 py-3 text-sm">
                          {formatDuration(run.started_at, run.finished_at)}
                        </td>
                        <td className="px-4 py-3 text-sm text-muted-foreground">
                          {formatTime(run.created_at)}
                        </td>
                        <td className="px-4 py-3 text-right">
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={(e) => {
                              e.stopPropagation()
                              jumpToChat(run)
                            }}
                          >
                            <ExternalLink className="h-4 w-4" />
                          </Button>
                        </td>
                      </tr>
                    )
                  })
                )}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          {totalPages > 1 && (
            <div className="border-t border-border p-4">
              <Pagination
                page={page}
                totalPages={totalPages}
                totalItems={totalCount}
                limit={limit}
                onPageChange={setPage}
              />
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
