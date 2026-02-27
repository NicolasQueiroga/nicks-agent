import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { RefreshCw, XCircle, RotateCcw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { api } from '@/api/client'
import type { Run } from '@/types/api'

const statusVariant = (status: Run['status']) => {
  switch (status) {
    case 'completed':
      return 'success'
    case 'failed':
      return 'destructive'
    case 'cancelled':
      return 'secondary'
    case 'running':
      return 'default'
    case 'queued':
      return 'outline'
    default:
      return 'secondary'
  }
}

export function RunsPage() {
  const [runId, setRunId] = useState('')
  const [selectedRun, setSelectedRun] = useState<Run | null>(null)
  const queryClient = useQueryClient()

  const { refetch, isFetching } = useQuery({
    queryKey: ['run', runId],
    queryFn: () => api.runs.get(runId),
    enabled: false,
  })

  const cancelMutation = useMutation({
    mutationFn: api.runs.cancel,
    onSuccess: (data) => {
      setSelectedRun(data)
      queryClient.invalidateQueries({ queryKey: ['run', data.id] })
    },
  })

  const retryMutation = useMutation({
    mutationFn: api.runs.retry,
    onSuccess: (data) => {
      setSelectedRun(data)
      setRunId(data.id)
    },
  })

  const handleSearch = async () => {
    if (!runId) return
    const result = await refetch()
    if (result.data) {
      setSelectedRun(result.data)
    }
  }

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold">Runs</h1>
        <p className="text-muted-foreground">
          Monitor and manage generation runs
        </p>
      </div>

      {/* Search */}
      <Card>
        <CardHeader>
          <CardTitle className="text-lg">Lookup Run</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="flex gap-2">
            <Input
              placeholder="Enter run ID..."
              value={runId}
              onChange={(e) => setRunId(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && handleSearch()}
            />
            <Button onClick={handleSearch} disabled={isFetching || !runId}>
              {isFetching ? (
                <RefreshCw className="h-4 w-4 animate-spin" />
              ) : (
                'Search'
              )}
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* Run Details */}
      {selectedRun && (
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle className="text-lg">Run Details</CardTitle>
              <div className="flex gap-2">
                {selectedRun.status === 'running' && (
                  <Button
                    variant="destructive"
                    size="sm"
                    onClick={() => cancelMutation.mutate(selectedRun.id)}
                    disabled={cancelMutation.isPending}
                  >
                    <XCircle className="mr-2 h-4 w-4" />
                    Cancel
                  </Button>
                )}
                {selectedRun.status === 'failed' && (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => retryMutation.mutate(selectedRun.id)}
                    disabled={retryMutation.isPending}
                  >
                    <RotateCcw className="mr-2 h-4 w-4" />
                    Retry
                  </Button>
                )}
              </div>
            </div>
          </CardHeader>
          <CardContent>
            <div className="grid gap-4 md:grid-cols-2">
              <div>
                <p className="text-sm text-muted-foreground">Run ID</p>
                <p className="font-mono text-sm">{selectedRun.id}</p>
              </div>
              <div>
                <p className="text-sm text-muted-foreground">Thread ID</p>
                <p className="font-mono text-sm">{selectedRun.thread_id}</p>
              </div>
              <div>
                <p className="text-sm text-muted-foreground">Status</p>
                <Badge variant={statusVariant(selectedRun.status)}>
                  {selectedRun.status}
                </Badge>
              </div>
              <div>
                <p className="text-sm text-muted-foreground">Created</p>
                <p className="text-sm">
                  {new Date(selectedRun.created_at).toLocaleString()}
                </p>
              </div>
              {selectedRun.started_at && (
                <div>
                  <p className="text-sm text-muted-foreground">Started</p>
                  <p className="text-sm">
                    {new Date(selectedRun.started_at).toLocaleString()}
                  </p>
                </div>
              )}
              {selectedRun.finished_at && (
                <div>
                  <p className="text-sm text-muted-foreground">Finished</p>
                  <p className="text-sm">
                    {new Date(selectedRun.finished_at).toLocaleString()}
                  </p>
                </div>
              )}
              <div>
                <p className="text-sm text-muted-foreground">Retries</p>
                <p className="text-sm">
                  {selectedRun.retry_count} / {selectedRun.max_retries}
                </p>
              </div>
              {selectedRun.original_run_id && (
                <div>
                  <p className="text-sm text-muted-foreground">Original Run</p>
                  <p className="font-mono text-sm">
                    {selectedRun.original_run_id}
                  </p>
                </div>
              )}
              {selectedRun.error && (
                <div className="md:col-span-2">
                  <p className="text-sm text-muted-foreground">Error</p>
                  <p className="text-sm text-destructive">{selectedRun.error}</p>
                </div>
              )}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Instructions */}
      <Card>
        <CardContent className="pt-6">
          <p className="text-sm text-muted-foreground">
            <strong>Tip:</strong> Run IDs are returned when you send a message.
            Check the response or look at the SSE events to find the run ID.
          </p>
        </CardContent>
      </Card>
    </div>
  )
}
