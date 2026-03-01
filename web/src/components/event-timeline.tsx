import { useState } from 'react'
import {
  Play,
  CheckCircle,
  XCircle,
  Ban,
  MessageSquare,
  Bot,
  Wrench,
  Terminal,
  ChevronRight,
  ChevronDown,
  Copy,
  Filter,
} from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import type { RunEvent } from '@/types/api'

interface EventTimelineProps {
  events: RunEvent[]
  isLoading?: boolean
  showTokens?: boolean
  onToggleTokens?: (show: boolean) => void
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
      fractionalSecondDigits: 3 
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
}

function EventNode({ event, baseTime, isLast }: EventNodeProps) {
  const [isExpanded, setIsExpanded] = useState(false)
  const config = getEventConfig(event.type)
  const Icon = config.icon
  const hasData = event.data && Object.keys(event.data).length > 0

  const copyEventData = () => {
    navigator.clipboard.writeText(JSON.stringify(event, null, 2))
  }

  return (
    <div className="relative flex gap-3">
      {/* Timeline connector */}
      <div className="flex flex-col items-center">
        <div className={`flex h-8 w-8 items-center justify-center rounded-full ${config.bgColor}`}>
          <Icon className={`h-4 w-4 ${config.color}`} />
        </div>
        {!isLast && <div className="w-px flex-1 bg-border" />}
      </div>

      {/* Event content */}
      <div className="flex-1 pb-4">
        <div className="flex items-start justify-between gap-2">
          <div className="flex items-center gap-2">
            <button
              onClick={() => hasData && setIsExpanded(!isExpanded)}
              className={`flex items-center gap-1 text-sm font-medium ${hasData ? 'cursor-pointer hover:text-foreground' : ''}`}
              disabled={!hasData}
            >
              {hasData && (
                isExpanded ? (
                  <ChevronDown className="h-4 w-4" />
                ) : (
                  <ChevronRight className="h-4 w-4" />
                )
              )}
              <span>{config.label}</span>
            </button>
            <Badge variant="outline" className="text-xs font-mono">
              #{event.seq}
            </Badge>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-xs text-muted-foreground font-mono">
              {formatTimestamp(event.created_at, baseTime)}
            </span>
            <Button
              variant="ghost"
              size="sm"
              className="h-6 w-6 p-0 opacity-0 group-hover:opacity-100"
              onClick={copyEventData}
              title="Copy event JSON"
            >
              <Copy className="h-3 w-3" />
            </Button>
          </div>
        </div>

        {/* Event data preview */}
        {event.data && !isExpanded && (
          <p className="mt-1 text-xs text-muted-foreground truncate max-w-md">
            {Object.entries(event.data)
              .slice(0, 2)
              .map(([k, v]) => `${k}: ${typeof v === 'string' ? v.slice(0, 30) : JSON.stringify(v).slice(0, 30)}`)
              .join(', ')}
            {Object.keys(event.data).length > 2 && '...'}
          </p>
        )}

        {/* Expanded data */}
        {isExpanded && event.data && (
          <pre className="mt-2 overflow-x-auto rounded-md bg-muted p-3 text-xs">
            {JSON.stringify(event.data, null, 2)}
          </pre>
        )}
      </div>
    </div>
  )
}

export function EventTimeline({
  events,
  isLoading,
  showTokens = false,
  onToggleTokens,
}: EventTimelineProps) {
  const [expandAll, setExpandAll] = useState(false)
  const [filterType, setFilterType] = useState<string | null>(null)

  // Get unique event types for filter
  const eventTypes = [...new Set(events.map((e) => e.type))]

  // Filter events
  const filteredEvents = events.filter((e) => {
    if (filterType && e.type !== filterType) return false
    if (!showTokens && e.type === 'assistant.token') return false
    return true
  })

  // Get base time for relative timestamps
  const baseTime = events.length > 0 ? events[0].created_at : undefined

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
      <div className="flex items-center justify-between gap-4">
        <div className="flex items-center gap-2">
          <Filter className="h-4 w-4 text-muted-foreground" />
          <div className="flex flex-wrap gap-1">
            <Badge
              variant={filterType === null ? 'default' : 'outline'}
              className="cursor-pointer"
              onClick={() => setFilterType(null)}
            >
              All ({events.filter((e) => showTokens || e.type !== 'assistant.token').length})
            </Badge>
            {eventTypes
              .filter((t) => showTokens || t !== 'assistant.token')
              .slice(0, 5)
              .map((type) => (
                <Badge
                  key={type}
                  variant={filterType === type ? 'default' : 'outline'}
                  className="cursor-pointer"
                  onClick={() => setFilterType(filterType === type ? null : type)}
                >
                  {type.split('.')[1] || type}
                </Badge>
              ))}
          </div>
        </div>
        <div className="flex items-center gap-2">
          {onToggleTokens && (
            <Button
              variant="outline"
              size="sm"
              onClick={() => onToggleTokens(!showTokens)}
            >
              {showTokens ? 'Hide Tokens' : 'Show Tokens'}
            </Button>
          )}
          <Button
            variant="outline"
            size="sm"
            onClick={() => setExpandAll(!expandAll)}
          >
            {expandAll ? 'Collapse All' : 'Expand All'}
          </Button>
        </div>
      </div>

      {/* Timeline */}
      <div className="rounded-lg border border-border bg-card p-4">
        <div className="space-y-0">
          {filteredEvents.map((event, index) => (
            <div key={event.id} className="group">
              <EventNode
                event={event}
                baseTime={baseTime}
                isLast={index === filteredEvents.length - 1}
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
            Total duration:{' '}
            {formatTimestamp(
              filteredEvents[filteredEvents.length - 1].created_at,
              baseTime
            )}
          </span>
        )}
      </div>
    </div>
  )
}
