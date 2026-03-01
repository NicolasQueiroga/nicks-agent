import { useState, useEffect, useRef } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  ChevronDown,
  ChevronUp,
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
  Copy,
  Zap,
  AlertTriangle,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Card } from '@/components/ui/card'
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
    borderColor: string
    label: string
    spin?: boolean
  }
> = {
  queued: {
    icon: Clock,
    color: 'text-yellow-600 dark:text-yellow-400',
    bgColor: 'bg-yellow-50 dark:bg-yellow-950/30',
    borderColor: 'border-yellow-200 dark:border-yellow-800',
    label: 'Queued',
  },
  running: {
    icon: Loader2,
    color: 'text-blue-600 dark:text-blue-400',
    bgColor: 'bg-blue-50 dark:bg-blue-950/30',
    borderColor: 'border-blue-200 dark:border-blue-800',
    label: 'Running',
    spin: true,
  },
  completed: {
    icon: CheckCircle,
    color: 'text-green-600 dark:text-green-400',
    bgColor: 'bg-green-50 dark:bg-green-950/30',
    borderColor: 'border-green-200 dark:border-green-800',
    label: 'Completed',
  },
  failed: {
    icon: AlertCircle,
    color: 'text-red-600 dark:text-red-400',
    bgColor: 'bg-red-50 dark:bg-red-950/30',
    borderColor: 'border-red-200 dark:border-red-800',
    label: 'Failed',
  },
  cancelled: {
    icon: Ban,
    color: 'text-gray-600 dark:text-gray-400',
    bgColor: 'bg-gray-50 dark:bg-gray-950/30',
    borderColor: 'border-gray-200 dark:border-gray-700',
    label: 'Cancelled',
  },
}

function formatTime(dateStr: string): string {
  return new Date(dateStr).toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
  })
}

function formatFullTime(dateStr: string): string {
  return new Date(dateStr).toLocaleString([], {
    month: 'short',
    day: 'numeric',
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

// Get event type summary chips
function getEventChips(events: Array<{ type: string }>): string[] {
  const chips: string[] = []
  const seen = new Set<string>()
  
  events.forEach((e) => {
    if (e.type.startsWith('tool.') && !seen.has('tool')) {
      chips.push('tool')
      seen.add('tool')
    } else if (e.type.startsWith('memory.') && !seen.has('memory')) {
      chips.push('memory')
      seen.add('memory')
    } else if (e.type === 'assistant.completed' && !seen.has('llm')) {
      chips.push('llm')
      seen.add('llm')
    }
  })
  
  return chips
}

export function ChatMessage({
  message,
  run,
  isHighlighted = false,
  onCopyLink,
}: ChatMessageProps) {
  // Smart default: auto-expand failed/cancelled runs
  const shouldAutoExpand = run?.status === 'failed' || run?.status === 'cancelled'
  const [showRunDetails, setShowRunDetails] = useState(shouldAutoExpand)
  const messageRef = useRef<HTMLDivElement>(null)
  const queryClient = useQueryClient()

  const isUser = message.role === 'user'
  const isAssistant = message.role === 'assistant'

  // Fetch run details when expanded
  const { data: runDetails, isLoading: runDetailsLoading } = useQuery({
    queryKey: ['run', run?.id, 'details'],
    queryFn: () => api.runs.details(run!.id),
    enabled: showRunDetails && !!run?.id,
    staleTime: 1000 * 60, // 1 minute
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

  const copyRunId = () => {
    if (run) navigator.clipboard.writeText(run.id)
  }

  const runConfig = run ? runStatusConfig[run.status] || runStatusConfig.queued : null
  const duration = run ? formatDuration(run.started_at, run.finished_at) : null
  const eventChips = runDetails?.events ? getEventChips(runDetails.events) : []

  return (
    <div
      ref={messageRef}
      className={`transition-all duration-500 ${
        isHighlighted ? 'ring-2 ring-primary ring-offset-4 rounded-xl' : ''
      }`}
    >
      {/* Message Container */}
      <div className={`flex gap-4 ${isUser ? 'flex-row-reverse' : ''}`}>
        {/* Avatar */}
        <div
          className={`flex-shrink-0 w-10 h-10 rounded-full flex items-center justify-center shadow-sm ${
            isUser 
              ? 'bg-gradient-to-br from-primary to-primary/80 text-primary-foreground' 
              : 'bg-gradient-to-br from-muted to-muted/80 border border-border'
          }`}
        >
          {isUser ? (
            <User className="h-5 w-5" />
          ) : (
            <Bot className="h-5 w-5 text-muted-foreground" />
          )}
        </div>

        {/* Content */}
        <div className={`flex-1 max-w-[85%] space-y-2 ${isUser ? 'items-end' : ''}`}>
          {/* Header */}
          <div
            className={`flex items-center gap-2 text-xs text-muted-foreground ${
              isUser ? 'justify-end' : ''
            }`}
          >
            <span className="font-semibold text-foreground/80">
              {isUser ? 'User' : 'Assistant'}
            </span>
            <span className="opacity-70">{formatTime(message.created_at)}</span>
            {onCopyLink && (
              <Button
                variant="ghost"
                size="sm"
                className="h-6 w-6 p-0 opacity-0 group-hover:opacity-100 transition-opacity"
                onClick={onCopyLink}
                title="Copy link to message"
              >
                <Link2 className="h-3.5 w-3.5" />
              </Button>
            )}
          </div>

          {/* Message Bubble */}
          <div
            className={`rounded-2xl px-4 py-3 shadow-sm ${
              isUser
                ? 'bg-primary text-primary-foreground rounded-tr-md'
                : 'bg-card border border-border rounded-tl-md'
            }`}
          >
            <p className="text-sm leading-relaxed whitespace-pre-wrap">{message.content}</p>
            {message.status === 'partial' && (
              <div className="flex items-center gap-1 mt-2 text-xs opacity-70">
                <AlertTriangle className="h-3 w-3" />
                <span>Partial response (generation interrupted)</span>
              </div>
            )}
          </div>

          {/* Run Status Bar (for assistant messages with runs) */}
          {isAssistant && run && runConfig && (
            <Card className={`overflow-hidden ${runConfig.borderColor} border`}>
              {/* Status Header - Always Visible */}
              <button
                onClick={() => setShowRunDetails(!showRunDetails)}
                className={`w-full flex items-center justify-between px-4 py-2.5 ${runConfig.bgColor} hover:opacity-90 transition-all`}
              >
                <div className="flex items-center gap-3">
                  <runConfig.icon
                    className={`h-4 w-4 ${runConfig.color} ${runConfig.spin ? 'animate-spin' : ''}`}
                  />
                  <span className={`text-sm font-medium ${runConfig.color}`}>
                    {runConfig.label}
                  </span>
                  {duration && (
                    <span className="text-xs text-muted-foreground">
                      {duration}
                    </span>
                  )}
                  
                  {/* Event chips preview when collapsed */}
                  {!showRunDetails && eventChips.length > 0 && (
                    <div className="flex items-center gap-1 ml-2">
                      {eventChips.map((chip) => (
                        <Badge 
                          key={chip} 
                          variant="outline" 
                          className="text-[10px] px-1.5 py-0 h-5"
                        >
                          {chip}
                        </Badge>
                      ))}
                    </div>
                  )}
                </div>
                
                <div className="flex items-center gap-2">
                  <span className="text-xs text-muted-foreground">
                    {showRunDetails ? 'Hide details' : 'Show details'}
                  </span>
                  {showRunDetails ? (
                    <ChevronUp className="h-4 w-4 text-muted-foreground" />
                  ) : (
                    <ChevronDown className="h-4 w-4 text-muted-foreground" />
                  )}
                </div>
              </button>

              {/* Expanded Run Details */}
              {showRunDetails && (
                <div className="border-t border-border bg-card">
                  {runDetailsLoading ? (
                    <div className="flex items-center justify-center py-8">
                      <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
                      <span className="ml-2 text-sm text-muted-foreground">Loading run details...</span>
                    </div>
                  ) : runDetails ? (
                    <div className="divide-y divide-border">
                      {/* Run Metadata */}
                      <div className="px-4 py-3">
                        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-xs">
                          <div>
                            <p className="text-muted-foreground mb-1">Run ID</p>
                            <div className="flex items-center gap-1">
                              <code className="font-mono text-foreground">{run.id.slice(0, 12)}...</code>
                              <Button
                                variant="ghost"
                                size="sm"
                                className="h-5 w-5 p-0"
                                onClick={copyRunId}
                              >
                                <Copy className="h-3 w-3" />
                              </Button>
                            </div>
                          </div>
                          <div>
                            <p className="text-muted-foreground mb-1">Duration</p>
                            <p className="font-medium">{duration || 'N/A'}</p>
                          </div>
                          <div>
                            <p className="text-muted-foreground mb-1">Started</p>
                            <p className="font-medium">
                              {run.started_at ? formatFullTime(run.started_at) : 'N/A'}
                            </p>
                          </div>
                          {run.retry_count > 0 && (
                            <div>
                              <p className="text-muted-foreground mb-1">Retries</p>
                              <p className="font-medium">{run.retry_count} / {run.max_retries}</p>
                            </div>
                          )}
                        </div>
                      </div>

                      {/* Error Display */}
                      {run.error && (
                        <div className="px-4 py-3 bg-red-50 dark:bg-red-950/20">
                          <div className="flex items-start gap-2">
                            <AlertCircle className="h-4 w-4 text-red-500 mt-0.5 shrink-0" />
                            <div>
                              <p className="text-sm font-medium text-red-700 dark:text-red-400">
                                Error
                              </p>
                              <p className="text-sm text-red-600 dark:text-red-300 mt-1">
                                {run.error}
                              </p>
                            </div>
                          </div>
                        </div>
                      )}

                      {/* Event Timeline */}
                      {runDetails.events && runDetails.events.length > 0 && (
                        <div className="px-4 py-3">
                          <div className="flex items-center gap-2 mb-3">
                            <Zap className="h-4 w-4 text-muted-foreground" />
                            <h4 className="text-sm font-medium">Event Timeline</h4>
                            <Badge variant="outline" className="text-xs">
                              {runDetails.events.length} events
                            </Badge>
                          </div>
                          <EventTimeline events={runDetails.events} />
                        </div>
                      )}

                      {/* Actions */}
                      <div className="px-4 py-3 bg-muted/30 flex items-center justify-between">
                        <div className="flex items-center gap-2">
                          {(run.status === 'running' || run.status === 'queued') && (
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => cancelMutation.mutate()}
                              disabled={cancelMutation.isPending}
                              className="text-red-600 hover:text-red-700 hover:bg-red-50"
                            >
                              <XCircle className="h-4 w-4 mr-1.5" />
                              {cancelMutation.isPending ? 'Cancelling...' : 'Cancel Run'}
                            </Button>
                          )}
                          {run.status === 'failed' && run.retry_count < run.max_retries && (
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => retryMutation.mutate()}
                              disabled={retryMutation.isPending}
                            >
                              <RotateCcw className="h-4 w-4 mr-1.5" />
                              {retryMutation.isPending ? 'Retrying...' : 'Retry Run'}
                            </Button>
                          )}
                        </div>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={copyRunId}
                          className="text-muted-foreground"
                        >
                          <Copy className="h-4 w-4 mr-1.5" />
                          Copy Run ID
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <div className="px-4 py-8 text-center text-muted-foreground">
                      <p className="text-sm">No run details available</p>
                    </div>
                  )}
                </div>
              )}
            </Card>
          )}
        </div>
      </div>
    </div>
  )
}
