import { useState, useEffect } from 'react'
import { useQuery, useQueryClient, keepPreviousData } from '@tanstack/react-query'
import {
  RefreshCw,
  Filter,
  ChevronDown,
  Activity,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Dropdown, DropdownItem } from '@/components/ui/dropdown'
import { Pagination } from '@/components/ui/pagination'
import { RunCard } from '@/components/run-card'
import { usePagination } from '@/hooks/usePagination'
import { api } from '@/api/client'

const STATUS_OPTIONS = [
  { value: '', label: 'All Statuses' },
  { value: 'queued', label: 'Queued' },
  { value: 'running', label: 'Running' },
  { value: 'completed', label: 'Completed' },
  { value: 'failed', label: 'Failed' },
  { value: 'cancelled', label: 'Cancelled' },
]

export function RunsPage() {
  const [highlightRunId, setHighlightRunId] = useState<string | null>(null)
  const queryClient = useQueryClient()

  const { page, limit, offset, setPage, getParam, setParams } = usePagination({
    defaultLimit: 20,
  })

  const statusFilter = getParam('status') || ''
  const userFilter = getParam('user_id') || ''
  const threadFilter = getParam('thread_id') || ''
  const selectedRunId = getParam('run')

  // Fetch users for filter dropdown
  const { data: users } = useQuery({
    queryKey: ['users', 'all'],
    queryFn: () => api.users.listAll(),
    placeholderData: keepPreviousData,
  })

  // Fetch runs count
  const { data: runsCount } = useQuery({
    queryKey: ['runs', 'count', statusFilter, userFilter, threadFilter],
    queryFn: () =>
      api.runs.count({
        status: statusFilter || undefined,
        user_id: userFilter || undefined,
        thread_id: threadFilter || undefined,
      }),
    placeholderData: keepPreviousData,
  })

  // Fetch runs
  const {
    data: runs,
    isLoading,
    refetch,
  } = useQuery({
    queryKey: ['runs', 'list', statusFilter, userFilter, threadFilter, page, limit],
    queryFn: () =>
      api.runs.list({
        status: statusFilter || undefined,
        user_id: userFilter || undefined,
        thread_id: threadFilter || undefined,
        limit,
        offset,
      }),
    placeholderData: keepPreviousData,
    // Auto-refresh if any runs are active
    refetchInterval: (query) => {
      const data = query.state.data
      const hasActiveRuns = data?.some(
        (run) => run.status === 'running' || run.status === 'queued'
      )
      return hasActiveRuns ? 5000 : false
    },
  })

  // Highlight selected run from URL
  useEffect(() => {
    if (selectedRunId && runs) {
      setHighlightRunId(selectedRunId)
      // Remove highlight after animation
      const timer = setTimeout(() => setHighlightRunId(null), 2000)
      return () => clearTimeout(timer)
    }
  }, [selectedRunId, runs])

  const totalPages = Math.ceil((runsCount?.count || 0) / limit)

  const handleStatusChange = (status: string) => {
    setParams({ status: status || null, page: null })
  }

  const handleUserChange = (userId: string) => {
    setParams({ user_id: userId || null, thread_id: null, page: null })
  }

  const handleRefresh = () => {
    queryClient.invalidateQueries({ queryKey: ['runs'] })
    refetch()
  }

  // Build user options for dropdown
  const userOptions = [
    { value: '', label: 'All Users' },
    ...(users || []).map((u) => ({
      value: u.id,
      label: u.display_name || u.email || u.phone_number || u.id.slice(0, 8),
    })),
  ]

  const currentStatusLabel = STATUS_OPTIONS.find((s) => s.value === statusFilter)?.label || 'All Statuses'
  const currentUserLabel = userOptions.find((u) => u.value === userFilter)?.label || 'All Users'

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold flex items-center gap-2">
            <Activity className="h-8 w-8" />
            Runs
          </h1>
          <p className="text-muted-foreground">
            Monitor and debug agent executions ({runsCount?.count || 0} total)
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={handleRefresh}>
          <RefreshCw className="h-4 w-4 mr-2" />
          Refresh
        </Button>
      </div>

      {/* Filters */}
      <div className="flex items-center gap-4 flex-wrap">
        <div className="flex items-center gap-2">
          <Filter className="h-4 w-4 text-muted-foreground" />
          <span className="text-sm text-muted-foreground">Filters:</span>
        </div>

        {/* User Filter */}
        <Dropdown
          trigger={
            <Button variant="outline" size="sm" className="min-w-[140px] justify-between">
              {currentUserLabel}
              <ChevronDown className="h-4 w-4 ml-2" />
            </Button>
          }
        >
          {userOptions.map((option) => (
            <DropdownItem
              key={option.value}
              onClick={() => handleUserChange(option.value)}
              className={userFilter === option.value ? 'bg-muted' : ''}
            >
              {option.label}
            </DropdownItem>
          ))}
        </Dropdown>

        {/* Status Filter */}
        <Dropdown
          trigger={
            <Button variant="outline" size="sm" className="min-w-[140px] justify-between">
              {currentStatusLabel}
              <ChevronDown className="h-4 w-4 ml-2" />
            </Button>
          }
        >
          {STATUS_OPTIONS.map((option) => (
            <DropdownItem
              key={option.value}
              onClick={() => handleStatusChange(option.value)}
              className={statusFilter === option.value ? 'bg-muted' : ''}
            >
              {option.label}
            </DropdownItem>
          ))}
        </Dropdown>

        {/* Clear Filters */}
        {(statusFilter || userFilter || threadFilter) && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setParams({ status: null, user_id: null, thread_id: null, page: null })}
          >
            Clear
          </Button>
        )}
      </div>

      {/* Runs List */}
      <div className="space-y-3">
        {isLoading ? (
          <div className="flex items-center justify-center py-12 text-muted-foreground">
            Loading runs...
          </div>
        ) : runs && runs.length > 0 ? (
          runs.map((run) => (
            <RunCard
              key={run.id}
              run={run}
              isHighlighted={highlightRunId === run.id}
              defaultExpanded={selectedRunId === run.id}
            />
          ))
        ) : (
          <div className="flex flex-col items-center justify-center py-12 text-muted-foreground">
            <Activity className="h-12 w-12 mb-4 opacity-20" />
            <p>No runs found</p>
            {(statusFilter || userFilter) && (
              <p className="text-sm mt-1">Try adjusting your filters</p>
            )}
          </div>
        )}
      </div>

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="flex justify-center">
          <Pagination
            page={page}
            totalPages={totalPages}
            limit={limit}
            onPageChange={setPage}
          />
        </div>
      )}
    </div>
  )
}
