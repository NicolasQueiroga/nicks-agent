import { useState, useEffect, useRef } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  ChevronDown,
  ChevronRight,
  AlertCircle,
  Loader2,
  RotateCcw,
  XCircle,
  User,
  MessageSquare,
  Bot,
  Zap,
  Link2,
  Check,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent } from '@/components/ui/card'
import { EventTimeline } from '@/components/event-timeline'
import { api } from '@/api/client'
import { runStatusConfig, formatDuration, formatTime, truncate } from '@/lib/run-utils'
import { STALE_TIME_1M, REFETCH_INTERVAL_ACTIVE } from '@/lib/constants'
import type { Run, RunWithDetails } from '@/types/api'

interface RunCardProps {
  run: Run
  isHighlighted?: boolean
  defaultExpanded?: boolean
  onCancel?: () => void
  onRetry?: () => void
}

// Get unique event types as chips
function getEventChips(events: RunWithDetails['events']): string[] {
  const types = new Set<string>()
  events.forEach((e) => {
    const [category] = e.type.split('.')
    if (category === 'run') return // Skip run lifecycle events
    if (category === 'assistant' && e.type !== 'assistant.completed') return // Skip tokens
    types.add(e.type)
  })
  return Array.from(types)
}

export function RunCard({
  run,
  isHighlighted = false,
  defaultExpanded = false,
  onCancel,
  onRetry,
}: RunCardProps) {
  const [isExpanded, setIsExpanded] = useState(defaultExpanded)
  const [showTimeline, setShowTimeline] = useState(false)
  const cardRef = useRef<HTMLDivElement>(null)
  const queryClient = useQueryClient()

  const config = runStatusConfig[run.status] || runStatusConfig.queued
  const StatusIcon = config.icon
  const duration = formatDuration(run.started_at, run.finished_at)

  // Fetch details when expanded
  const { data: details, isLoading: detailsLoading } = useQuery({
    queryKey: ['run', run.id, 'details'],
    queryFn: () => api.runs.details(run.id),
    enabled: isExpanded,
    staleTime: STALE_TIME_1M,
    refetchInterval: run.status === 'running' || run.status === 'queued' ? REFETCH_INTERVAL_ACTIVE : false,
  })

  // Cancel mutation
  const cancelMutation = useMutation({
    mutationFn: () => api.runs.cancel(run.id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['runs'] })
      queryClient.invalidateQueries({ queryKey: ['run', run.id] })
      onCancel?.()
    },
  })

  // Retry mutation
  const retryMutation = useMutation({
    mutationFn: () => api.runs.retry(run.id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['runs'] })
      onRetry?.()
    },
  })

  // Scroll into view and highlight when isHighlighted changes
  useEffect(() => {
    if (isHighlighted && cardRef.current) {
      cardRef.current.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }
  }, [isHighlighted])

  const [copied, setCopied] = useState(false)
  const copyLink = () => {
    const url = new URL(window.location.href)
    url.searchParams.set('run', run.id)
    navigator.clipboard.writeText(url.toString())
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  const userName = details?.user?.display_name || details?.user?.email || 'Unknown'
  const inputPreview = details?.input_message?.content || run.metadata?.trigger_message_id ? '...' : 'No input'

  return (
    <Card
      ref={cardRef}
      className={`transition-all duration-300 ${
        isHighlighted ? 'ring-2 ring-primary ring-offset-2 animate-pulse' : ''
      } ${isExpanded ? 'shadow-md' : 'hover:shadow-sm'}`}
    >
      {/* Collapsed Header - Always Visible */}
      <button
        onClick={() => setIsExpanded(!isExpanded)}
        className="w-full text-left"
      >
        <CardContent className="py-3 px-4">
          <div className="flex items-center justify-between gap-4">
            {/* Left: Status + Duration */}
            <div className="flex items-center gap-3">
              <div className={`flex items-center gap-1.5 px-2 py-1 rounded-md ${config.bgColor}`}>
                <StatusIcon
                  className={`h-3.5 w-3.5 ${config.color} ${config.spin ? 'animate-spin' : ''}`}
                />
                <span className={`text-xs font-medium ${config.color}`}>{config.label}</span>
              </div>
              {duration && (
                <span className="text-xs text-muted-foreground">{duration}</span>
              )}
            </div>

            {/* Center: User + Input Preview */}
            <div className="flex-1 min-w-0 flex items-center gap-2">
              {details?.user && (
                <span className="text-xs text-muted-foreground flex items-center gap-1">
                  <User className="h-3 w-3" />
                  {userName}
                </span>
              )}
              <span className="text-sm truncate">
                {isExpanded ? '' : truncate(details?.input_message?.content || inputPreview, 60)}
              </span>
            </div>

            {/* Right: Time + Expand */}
            <div className="flex items-center gap-2 shrink-0">
              <span className="text-xs text-muted-foreground">{formatTime(run.created_at)}</span>
              {isExpanded ? (
                <ChevronDown className="h-4 w-4 text-muted-foreground" />
              ) : (
                <ChevronRight className="h-4 w-4 text-muted-foreground" />
              )}
            </div>
          </div>
        </CardContent>
      </button>

      {/* Expanded Content */}
      {isExpanded && (
        <CardContent className="pt-0 pb-4 px-4 border-t border-border">
          {detailsLoading ? (
            <div className="flex items-center justify-center py-8">
              <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
            </div>
          ) : details ? (
            <div className="space-y-4 mt-4">
              {/* Input Message */}
              {details.input_message && (
                <div className="space-y-1">
                  <div className="flex items-center gap-2 text-xs text-muted-foreground">
                    <MessageSquare className="h-3 w-3" />
                    <span>INPUT</span>
                  </div>
                  <div className="bg-muted/50 rounded-lg p-3">
                    <p className="text-sm whitespace-pre-wrap">{details.input_message.content}</p>
                  </div>
                </div>
              )}

              {/* Events Summary */}
              {details.events.length > 0 && (
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2 text-xs text-muted-foreground">
                      <Zap className="h-3 w-3" />
                      <span>EVENTS ({details.events.length})</span>
                    </div>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => setShowTimeline(!showTimeline)}
                      className="text-xs h-6"
                    >
                      {showTimeline ? 'Hide Details' : 'Show Details'}
                      {showTimeline ? (
                        <ChevronDown className="h-3 w-3 ml-1" />
                      ) : (
                        <ChevronRight className="h-3 w-3 ml-1" />
                      )}
                    </Button>
                  </div>

                  {/* Event Chips */}
                  {!showTimeline && (
                    <div className="flex flex-wrap gap-1">
                      {getEventChips(details.events).map((type) => (
                        <Badge key={type} variant="outline" className="text-xs">
                          {type.split('.').pop()}
                        </Badge>
                      ))}
                    </div>
                  )}

                  {/* Full Timeline */}
                  {showTimeline && (
                    <EventTimeline events={details.events} />
                  )}
                </div>
              )}

              {/* Output Message */}
              {details.output_message && (
                <div className="space-y-1">
                  <div className="flex items-center gap-2 text-xs text-muted-foreground">
                    <Bot className="h-3 w-3" />
                    <span>OUTPUT</span>
                    {details.output_message.status === 'partial' && (
                      <Badge variant="outline" className="text-xs">partial</Badge>
                    )}
                  </div>
                  <div className="bg-muted/50 rounded-lg p-3">
                    <p className="text-sm whitespace-pre-wrap">{details.output_message.content}</p>
                  </div>
                </div>
              )}

              {/* Error */}
              {run.error && (
                <div className="space-y-1">
                  <div className="flex items-center gap-2 text-xs text-red-500">
                    <AlertCircle className="h-3 w-3" />
                    <span>ERROR</span>
                  </div>
                  <div className="bg-red-500/10 rounded-lg p-3">
                    <p className="text-sm text-red-500">{run.error}</p>
                  </div>
                </div>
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
                    Retry ({run.retry_count}/{run.max_retries})
                  </Button>
                )}
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={copyLink}
                  className="text-xs ml-auto"
                >
                  {copied ? <Check className="h-3 w-3 mr-1 text-green-500" /> : <Link2 className="h-3 w-3 mr-1" />}
                  {copied ? 'Copied!' : 'Copy Link'}
                </Button>
              </div>
            </div>
          ) : (
            <div className="flex items-center justify-center py-8 text-muted-foreground">
              No details available
            </div>
          )}
        </CardContent>
      )}
    </Card>
  )
}
