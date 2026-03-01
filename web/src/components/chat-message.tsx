import { useState, useEffect, useRef } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  ChevronDown,
  ChevronRight,
  Clock,
  CheckCircle,
  AlertCircle,
  Loader2,
  Ban,
  User,
  Bot,
  Link2,
  RotateCcw,
  XCircle,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { EventTimeline } from '@/components/event-timeline'
import { api } from '@/api/client'
import type { Message, Run } from '@/types/api'

interface ChatMessageProps {
  message: Message
  run?: Run | null
  isHighlighted?: boolean
  onCopyLink?: () => void
}

const runStatusConfig: Record<
  string,
  {
    icon: typeof Clock
    color: string
    bgColor: string
    label: string
    spin?: boolean
  }
> = {
  queued: {
    icon: Clock,
    color: 'text-yellow-500',
    bgColor: 'bg-yellow-500/10',
    label: 'Queued',
  },
  running: {
    icon: Loader2,
    color: 'text-blue-500',
    bgColor: 'bg-blue-500/10',
    label: 'Running',
    spin: true,
  },
  completed: {
    icon: CheckCircle,
    color: 'text-green-500',
    bgColor: 'bg-green-500/10',
    label: 'Completed',
  },
  failed: {
    icon: AlertCircle,
    color: 'text-red-500',
    bgColor: 'bg-red-500/10',
    label: 'Failed',
  },
  cancelled: {
    icon: Ban,
    color: 'text-gray-500',
    bgColor: 'bg-gray-500/10',
    label: 'Cancelled',
  },
}

function formatTime(dateStr: string): string {
  return new Date(dateStr).toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

function formatDuration(startedAt: string | null, finishedAt: string | null): string | null {
  if (!startedAt || !finishedAt) return null
  const ms = new Date(finishedAt).getTime() - new Date(startedAt).getTime()
  const seconds = ms / 1000
  if (seconds < 60) return `${seconds.toFixed(1)}s`
  return `${Math.floor(seconds / 60)}m ${(seconds % 60).toFixed(0)}s`
}

export function ChatMessage({
  message,
  run,
  isHighlighted = false,
  onCopyLink,
}: ChatMessageProps) {
  const [showRunDetails, setShowRunDetails] = useState(false)
  const messageRef = useRef<HTMLDivElement>(null)
  const queryClient = useQueryClient()

  const isUser = message.role === 'user'
  const isAssistant = message.role === 'assistant'

  // Fetch run details when expanded
  const { data: runDetails, isLoading: runDetailsLoading } = useQuery({
    queryKey: ['run', run?.id, 'details'],
    queryFn: () => api.runs.details(run!.id),
    enabled: showRunDetails && !!run?.id,
    refetchInterval: run?.status === 'running' || run?.status === 'queued' ? 2000 : false,
  })

  // Cancel mutation
  const cancelMutation = useMutation({
    mutationFn: () => api.runs.cancel(run!.id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['runs'] })
      queryClient.invalidateQueries({ queryKey: ['run', run?.id] })
    },
  })

  // Retry mutation
  const retryMutation = useMutation({
    mutationFn: () => api.runs.retry(run!.id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['runs'] })
    },
  })

  // Scroll into view when highlighted
  useEffect(() => {
    if (isHighlighted && messageRef.current) {
      messageRef.current.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }
  }, [isHighlighted])

  const runConfig = run ? runStatusConfig[run.status] || runStatusConfig.queued : null
  const duration = run ? formatDuration(run.started_at, run.finished_at) : null

  return (
    <div
      ref={messageRef}
      className={`group transition-all duration-300 ${
        isHighlighted ? 'ring-2 ring-primary ring-offset-2 rounded-lg animate-pulse' : ''
      }`}
    >
      {/* Message Bubble */}
      <div
        className={`flex gap-3 ${isUser ? 'flex-row-reverse' : ''}`}
      >
        {/* Avatar */}
        <div
          className={`flex-shrink-0 w-8 h-8 rounded-full flex items-center justify-center ${
            isUser ? 'bg-primary/20' : 'bg-muted'
          }`}
        >
          {isUser ? (
            <User className="h-4 w-4 text-primary" />
          ) : (
            <Bot className="h-4 w-4 text-muted-foreground" />
          )}
        </div>

        {/* Content */}
        <div className={`flex-1 max-w-[80%] ${isUser ? 'text-right' : ''}`}>
          {/* Message Header */}
          <div
            className={`flex items-center gap-2 mb-1 text-xs text-muted-foreground ${
              isUser ? 'justify-end' : ''
            }`}
          >
            <span className="font-medium">{isUser ? 'User' : 'Assistant'}</span>
            <span>{formatTime(message.created_at)}</span>
            {onCopyLink && (
              <Button
                variant="ghost"
                size="sm"
                className="h-5 w-5 p-0 opacity-0 group-hover:opacity-100 transition-opacity"
                onClick={onCopyLink}
                title="Copy link to message"
              >
                <Link2 className="h-3 w-3" />
              </Button>
            )}
          </div>

          {/* Message Body */}
          <div
            className={`rounded-lg p-3 ${
              isUser
                ? 'bg-primary text-primary-foreground'
                : 'bg-muted'
            }`}
          >
            <p className="text-sm whitespace-pre-wrap">{message.content}</p>
            {message.status === 'partial' && (
              <Badge variant="outline" className="mt-2 text-xs">
                partial
              </Badge>
            )}
          </div>

          {/* Run Status (for assistant messages) */}
          {isAssistant && run && runConfig && (
            <div className="mt-2">
              <button
                onClick={() => setShowRunDetails(!showRunDetails)}
                className={`inline-flex items-center gap-1.5 px-2 py-1 rounded text-xs ${runConfig.bgColor} hover:opacity-80 transition-opacity`}
              >
                <runConfig.icon
                  className={`h-3 w-3 ${runConfig.color} ${runConfig.spin ? 'animate-spin' : ''}`}
                />
                <span className={`font-medium ${runConfig.color}`}>{runConfig.label}</span>
                {duration && (
                  <>
                    <span className="text-muted-foreground">·</span>
                    <span className="text-muted-foreground">{duration}</span>
                  </>
                )}
                {showRunDetails ? (
                  <ChevronDown className="h-3 w-3 text-muted-foreground ml-1" />
                ) : (
                  <ChevronRight className="h-3 w-3 text-muted-foreground ml-1" />
                )}
              </button>

              {/* Expanded Run Details */}
              {showRunDetails && (
                <div className="mt-2 rounded-lg border border-border bg-card p-4">
                  {runDetailsLoading ? (
                    <div className="flex items-center justify-center py-4">
                      <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
                    </div>
                  ) : runDetails ? (
                    <div className="space-y-4">
                      {/* Run Info */}
                      <div className="grid grid-cols-2 gap-2 text-xs">
                        <div>
                          <span className="text-muted-foreground">Run ID:</span>
                          <span className="ml-2 font-mono">{run.id.slice(0, 8)}...</span>
                        </div>
                        <div>
                          <span className="text-muted-foreground">Duration:</span>
                          <span className="ml-2">{duration || 'N/A'}</span>
                        </div>
                        {run.retry_count > 0 && (
                          <div>
                            <span className="text-muted-foreground">Retries:</span>
                            <span className="ml-2">{run.retry_count}/{run.max_retries}</span>
                          </div>
                        )}
                      </div>

                      {/* Error */}
                      {run.error && (
                        <div className="rounded-md bg-red-500/10 p-3">
                          <p className="text-xs text-red-500">{run.error}</p>
                        </div>
                      )}

                      {/* Event Timeline */}
                      {runDetails.events && runDetails.events.length > 0 && (
                        <EventTimeline events={runDetails.events} />
                      )}

                      {/* Actions */}
                      <div className="flex items-center gap-2 pt-2 border-t border-border">
                        {(run.status === 'running' || run.status === 'queued') && (
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => cancelMutation.mutate()}
                            disabled={cancelMutation.isPending}
                            className="text-xs"
                          >
                            <XCircle className="h-3 w-3 mr-1" />
                            Cancel
                          </Button>
                        )}
                        {run.status === 'failed' && run.retry_count < run.max_retries && (
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => retryMutation.mutate()}
                            disabled={retryMutation.isPending}
                            className="text-xs"
                          >
                            <RotateCcw className="h-3 w-3 mr-1" />
                            Retry
                          </Button>
                        )}
                      </div>
                    </div>
                  ) : (
                    <p className="text-sm text-muted-foreground">No run details available</p>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
