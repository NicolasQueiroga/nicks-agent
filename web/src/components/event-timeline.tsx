import { useState, useEffect } from 'react'
import {
  Play,
  CheckCircle,
  XCircle,
  Ban,
  MessageSquare,
  Bot,
  Brain,
  Loader2,
  Wrench,
  Terminal,
  ChevronRight,
  ChevronDown,
  Copy,
  Check,
  Filter,
} from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import type { RunEvent } from '@/types/api'

interface EventTimelineProps {
  events: RunEvent[]
  isLoading?: boolean
}

// Event type configuration
const eventConfig: Record<
  string,
  {
    icon: typeof Play
    color: string
    bgColor: string
    label: string
  }
> = {
  'run.created': {
    icon: Play,
    color: 'text-green-400',
    bgColor: 'bg-green-400/20',
    label: 'Run Created',
  },
  'run.completed': {
    icon: CheckCircle,
    color: 'text-green-400',
    bgColor: 'bg-green-400/20',
    label: 'Run Completed',
  },
  'run.failed': {
    icon: XCircle,
    color: 'text-red-400',
    bgColor: 'bg-red-400/20',
    label: 'Run Failed',
  },
  'run.cancelled': {
    icon: Ban,
    color: 'text-gray-400',
    bgColor: 'bg-gray-400/20',
    label: 'Run Cancelled',
  },
  'message.created': {
    icon: MessageSquare,
    color: 'text-blue-400',
    bgColor: 'bg-blue-400/20',
    label: 'Message Created',
  },
  'assistant.completed': {
    icon: Bot,
    color: 'text-purple-400',
    bgColor: 'bg-purple-400/20',
    label: 'Assistant Completed',
  },
  'assistant.token': {
    icon: Bot,
    color: 'text-purple-300',
    bgColor: 'bg-purple-300/10',
    label: 'Token',
  },
  'tool.started': {
    icon: Wrench,
    color: 'text-orange-400',
    bgColor: 'bg-orange-400/20',
    label: 'Tool Started',
  },
  'tool.completed': {
    icon: CheckCircle,
    color: 'text-green-400',
    bgColor: 'bg-green-400/20',
    label: 'Tool Completed',
  },
  'sandbox.created': {
    icon: Terminal,
    color: 'text-cyan-400',
    bgColor: 'bg-cyan-400/20',
    label: 'Sandbox Created',
  },
  'sandbox.running': {
    icon: Terminal,
    color: 'text-cyan-400',
    bgColor: 'bg-cyan-400/20',
    label: 'Sandbox Running',
  },
  'sandbox.terminated': {
    icon: Terminal,
    color: 'text-cyan-400',
    bgColor: 'bg-cyan-400/20',
    label: 'Sandbox Terminated',
  },
  'run.cache_hit': {
    icon: CheckCircle,
    color: 'text-yellow-400',
    bgColor: 'bg-yellow-400/20',
    label: 'Cache Hit',
  },
  'run.thinking_started': {
    icon: Loader2,
    color: 'text-violet-400',
    bgColor: 'bg-violet-400/20',
    label: 'Thinking Started',
  },
  'run.thinking': {
    icon: Brain,
    color: 'text-violet-400',
    bgColor: 'bg-violet-400/20',
    label: 'Thinking',
  },
  'run.iteration_limit': {
    icon: Ban,
    color: 'text-amber-400',
    bgColor: 'bg-amber-400/20',
    label: 'Iteration Limit',
  },
  'tool.finished': {
    icon: CheckCircle,
    color: 'text-orange-400',
    bgColor: 'bg-orange-400/20',
    label: 'Tool Finished',
  },
  'llm.request': {
    icon: Bot,
    color: 'text-blue-400',
    bgColor: 'bg-blue-400/20',
    label: 'LLM Request',
  },
  'llm.cache_hit': {
    icon: CheckCircle,
    color: 'text-yellow-400',
    bgColor: 'bg-yellow-400/20',
    label: 'LLM Cache Hit',
  },
  'run.started': {
    icon: Play,
    color: 'text-green-400',
    bgColor: 'bg-green-400/20',
    label: 'Run Started',
  },
  'run.responding': {
    icon: MessageSquare,
    color: 'text-cyan-400',
    bgColor: 'bg-cyan-400/20',
    label: 'Composing Response',
  },
}

const defaultConfig = {
  icon: Play,
  color: 'text-muted-foreground',
  bgColor: 'bg-muted',
  label: 'Event',
}

function getEventConfig(type: string) {
  return eventConfig[type] || { ...defaultConfig, label: type }
}

function formatTimestamp(timestamp: string, baseTime?: string): string {
  const date = new Date(timestamp)
  if (!baseTime) {
    return date.toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    })
  }

  const base = new Date(baseTime)
  const diff = date.getTime() - base.getTime()
  const seconds = diff / 1000

  if (seconds < 60) {
    return `+${seconds.toFixed(3)}s`
  }
  return `+${Math.floor(seconds / 60)}m ${(seconds % 60).toFixed(1)}s`
}

interface EventNodeProps {
  event: RunEvent
  baseTime?: string
  isLast: boolean
  forceExpanded?: boolean
}

function EventNode({ event, baseTime, isLast, forceExpanded }: EventNodeProps) {
  const [isExpanded, setIsExpanded] = useState(false)
  const config = getEventConfig(event.type)
  const Icon = config.icon
  const hasData = event.data && Object.keys(event.data).length > 0

  // Sync with forceExpanded prop
  useEffect(() => {
    if (forceExpanded !== undefined) {
      setIsExpanded(forceExpanded)
    }
  }, [forceExpanded])

  const [copied, setCopied] = useState(false)
  const copyEventData = (e: React.MouseEvent) => {
    e.stopPropagation()
    navigator.clipboard.writeText(JSON.stringify(event, null, 2))
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  // For token events, show a condensed view
  const isTokenEvent = event.type === 'assistant.token'
  const tokenContent = isTokenEvent
    ? ((event.data?.token || event.data?.content || '') as string)
    : ''

  return (
    <div className="relative flex gap-3">
      {/* Timeline connector */}
      <div className="flex flex-col items-center">
        <div
          className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full ${config.bgColor}`}
        >
          <Icon className={`h-3 w-3 ${config.color}`} />
        </div>
        {!isLast && <div className="w-px flex-1 bg-border min-h-[8px]" />}
      </div>

      {/* Event content */}
      <div className="flex-1 pb-3 min-w-0">
        <div className="flex items-start justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0 flex-1">
            <button
              onClick={() => hasData && setIsExpanded(!isExpanded)}
              className={`flex items-center gap-1 text-sm font-medium shrink-0 ${hasData ? 'cursor-pointer hover:text-foreground' : ''}`}
              disabled={!hasData}
            >
              {hasData &&
                (isExpanded ? (
                  <ChevronDown className="h-3 w-3" />
                ) : (
                  <ChevronRight className="h-3 w-3" />
                ))}
              <span className="text-xs">{config.label}</span>
            </button>
            {isTokenEvent && tokenContent && (
              <code className="text-xs bg-muted px-1 py-0.5 rounded truncate max-w-[200px]">
                "{tokenContent}"
              </code>
            )}
            <Badge variant="outline" className="text-[10px] font-mono shrink-0">
              #{event.seq}
            </Badge>
          </div>
          <div className="flex items-center gap-1 shrink-0">
            <span className="text-[10px] text-muted-foreground font-mono">
              {formatTimestamp(event.created_at, baseTime)}
            </span>
            <Button
              variant="ghost"
              size="sm"
              className="h-5 w-5 p-0 opacity-0 group-hover:opacity-100 transition-opacity"
              onClick={copyEventData}
              title={copied ? 'Copied!' : 'Copy event JSON'}
            >
              {copied ? <Check className="h-3 w-3 text-green-500" /> : <Copy className="h-3 w-3" />}
            </Button>
          </div>
        </div>

        {/* Event data preview (only for non-token events) */}
        {!isTokenEvent && event.data && !isExpanded && (
          <p className="mt-1 text-xs text-muted-foreground truncate">
            {Object.entries(event.data)
              .slice(0, 2)
              .map(
                ([k, v]) =>
                  `${k}: ${typeof v === 'string' ? v.slice(0, 30) : JSON.stringify(v).slice(0, 30)}`
              )
              .join(', ')}
            {Object.keys(event.data).length > 2 && '...'}
          </p>
        )}

        {/* Expanded data */}
        {isExpanded && event.data && (
          <pre className="mt-2 overflow-x-auto rounded-md bg-muted p-2 text-xs max-h-[200px] overflow-y-auto">
            {(() => {
              try {
                return JSON.stringify(event.data, null, 2)
              } catch {
                return '[Error displaying event data]'
              }
            })()}
          </pre>
        )}
      </div>
    </div>
  )
}

export function EventTimeline({ events, isLoading }: EventTimelineProps) {
  const [expandAll, setExpandAll] = useState(false)
  const [filterType, setFilterType] = useState<string | null>(null)

  // Get unique event types for filter
  const eventTypes = [...new Set(events.map((e) => e.type))]

  // Filter events
  const filteredEvents = events.filter((e) => {
    if (filterType && e.type !== filterType) return false
    return true
  })

  // Get base time for relative timestamps
  const baseTime = events.length > 0 ? events[0].created_at : undefined

  // Reset expandAll when events change
  useEffect(() => {
    setExpandAll(false)
  }, [events])

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-8 text-muted-foreground">
        Loading events...
      </div>
    )
  }

  if (events.length === 0) {
    return (
      <div className="flex items-center justify-center py-8 text-muted-foreground">
        No events recorded for this run
      </div>
    )
  }

  return (
    <div className="space-y-4">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 flex-wrap">
          <Filter className="h-4 w-4 text-muted-foreground shrink-0" />
          <div className="flex flex-wrap gap-1">
            <Badge
              variant={filterType === null ? 'default' : 'outline'}
              className="cursor-pointer text-xs"
              onClick={() => setFilterType(null)}
            >
              All ({events.length})
            </Badge>
            {eventTypes.slice(0, 5).map((type) => {
              const config = getEventConfig(type)
              return (
                <Badge
                  key={type}
                  variant={filterType === type ? 'default' : 'outline'}
                  className="cursor-pointer text-xs"
                  onClick={() => setFilterType(filterType === type ? null : type)}
                >
                  {config.label}
                </Badge>
              )
            })}
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => setExpandAll(!expandAll)}
            className="text-xs"
          >
            {expandAll ? 'Collapse All' : 'Expand All'}
          </Button>
        </div>
      </div>

      {/* Timeline */}
      <div className="rounded-lg border border-border bg-card p-4 max-h-[500px] overflow-y-auto">
        <div className="space-y-0">
          {filteredEvents.map((event, index) => (
            <div key={event.id} className="group">
              <EventNode
                event={event}
                baseTime={baseTime}
                isLast={index === filteredEvents.length - 1}
                forceExpanded={expandAll}
              />
            </div>
          ))}
        </div>
      </div>

      {/* Summary */}
      <div className="flex items-center justify-between text-xs text-muted-foreground">
        <span>
          {filteredEvents.length} event{filteredEvents.length !== 1 ? 's' : ''}
          {filterType && ` (filtered by ${filterType})`}
        </span>
        {baseTime && filteredEvents.length > 0 && (
          <span>
            Duration:{' '}
            {formatTimestamp(filteredEvents[filteredEvents.length - 1].created_at, baseTime)}
          </span>
        )}
      </div>
    </div>
  )
}
