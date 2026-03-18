import { useState } from 'react'
import {
  Loader2,
  ChevronDown,
  ChevronRight,
  Wrench,
  Check,
  XCircle,
  Terminal,
  Globe,
  Brain,
  FileText,
} from 'lucide-react'
import type { LiveToolStep } from '@/lib/thinking-utils'
import { formatDurationMs } from '@/lib/thinking-utils'

// ---------------------------------------------------------------------------
// Tool icon by name
// ---------------------------------------------------------------------------

/** Returns a rendered icon element — NOT a component constructor — to satisfy
 *  react-hooks/static-components (no dynamic component creation in render). */
function renderToolIcon(name: string, className: string) {
  if (name.startsWith('exec_bash') || name === 'bash') return <Terminal className={className} />
  if (name.startsWith('web_search') || name === 'search') return <Globe className={className} />
  if (name.startsWith('core_memory')) return <Brain className={className} />
  if (name.startsWith('file_')) return <FileText className={className} />
  return <Wrench className={className} />
}

// ---------------------------------------------------------------------------
// ToolStepCard — one individual tool call
// ---------------------------------------------------------------------------

interface ToolStepCardProps {
  step: LiveToolStep
  defaultExpanded?: boolean
}

function formatArgsShort(args: Record<string, unknown>): string {
  const entries = Object.entries(args)
  if (entries.length === 0) return ''
  return entries
    .map(([k, v]) => {
      const val = typeof v === 'string' ? v : JSON.stringify(v)
      return `${k}: ${val.length > 40 ? val.slice(0, 37) + '...' : val}`
    })
    .join(', ')
}

function ToolStepCard({ step, defaultExpanded = false }: ToolStepCardProps) {
  const [expanded, setExpanded] = useState(defaultExpanded)
  const isRunning = step.status === 'running'
  const isError = step.status === 'done_error'
  const hasDetails = Object.keys(step.args).length > 0 || step.result

  const toolIconClass = `h-3 w-3 shrink-0 ${isRunning ? 'text-blue-400' : 'text-orange-400/80'}`

  return (
    <div className="text-xs">
      <button
        onClick={hasDetails && !isRunning ? () => setExpanded((p) => !p) : undefined}
        className={`flex items-center gap-1.5 w-full text-left transition-colors ${
          hasDetails && !isRunning ? 'hover:text-foreground cursor-pointer' : 'cursor-default'
        } text-muted-foreground/80`}
      >
        {/* Status indicator */}
        {isRunning ? (
          <Loader2 className="h-3 w-3 shrink-0 animate-spin text-blue-400" />
        ) : hasDetails ? (
          expanded ? (
            <ChevronDown className="h-3 w-3 shrink-0 text-muted-foreground/60" />
          ) : (
            <ChevronRight className="h-3 w-3 shrink-0 text-muted-foreground/60" />
          )
        ) : (
          <span className="h-3 w-3 shrink-0" />
        )}

        {/* Tool icon — called as a function, not used as a component constructor */}
        {renderToolIcon(step.name, toolIconClass)}

        {/* Tool name */}
        <span className="font-mono font-medium text-foreground/70">{step.name}</span>

        {/* Status icon */}
        {!isRunning &&
          (isError ? (
            <XCircle className="h-3 w-3 shrink-0 text-red-500/70" />
          ) : (
            <Check className="h-3 w-3 shrink-0 text-green-500/70" />
          ))}

        {/* Duration */}
        {!isRunning && step.durationMs != null && (
          <span className="text-muted-foreground/40 shrink-0">
            · {formatDurationMs(step.durationMs)}
          </span>
        )}

        {/* Inline args preview when collapsed */}
        {!expanded && !isRunning && Object.keys(step.args).length > 0 && (
          <span className="text-muted-foreground/40 truncate font-mono">
            {formatArgsShort(step.args)}
          </span>
        )}
      </button>

      {/* Expanded details */}
      {expanded && (
        <div className="ml-7 mt-1.5 rounded-md border border-border/40 bg-muted/20 p-2 space-y-1">
          {Object.keys(step.args).length > 0 && (
            <div className="text-[11px] text-muted-foreground/50">
              <span className="font-medium">args:</span>{' '}
              <span className="font-mono">{formatArgsShort(step.args)}</span>
            </div>
          )}
          {step.result && (
            <div className="text-[11px] text-muted-foreground/50">
              <span className="font-medium">result:</span>{' '}
              <span className="font-mono">
                {JSON.stringify(step.result).slice(0, 200)}
                {JSON.stringify(step.result).length > 200 ? '...' : ''}
              </span>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// AgentSteps — container for all tool step cards
// ---------------------------------------------------------------------------

interface AgentStepsProps {
  steps: LiveToolStep[]
  /** Start collapsed for past messages */
  collapsed?: boolean
}

export function AgentSteps({ steps, collapsed = false }: AgentStepsProps) {
  const [isCollapsed, setIsCollapsed] = useState(collapsed)

  if (steps.length === 0) return null

  const totalMs = steps.reduce((acc, s) => acc + (s.durationMs ?? 0), 0)
  const allDone = steps.every((s) => s.status !== 'running')

  if (isCollapsed && allDone) {
    return (
      <button
        onClick={() => setIsCollapsed(false)}
        className="flex items-center gap-1.5 text-xs text-muted-foreground/60 hover:text-foreground transition-colors"
      >
        <ChevronRight className="h-3 w-3" />
        <Wrench className="h-3 w-3" />
        <span>
          {steps.length} tool {steps.length === 1 ? 'call' : 'calls'}
        </span>
        {totalMs > 0 && (
          <span className="text-muted-foreground/40">· {formatDurationMs(totalMs)}</span>
        )}
      </button>
    )
  }

  return (
    <div className="space-y-1">
      {allDone && !collapsed && steps.length > 1 && (
        <button
          onClick={() => setIsCollapsed(true)}
          className="flex items-center gap-1 text-xs text-muted-foreground/40 hover:text-muted-foreground/60 transition-colors"
        >
          <ChevronDown className="h-2.5 w-2.5" />
          <span>collapse</span>
        </button>
      )}
      {steps.map((step) => (
        <ToolStepCard key={step.toolCallId} step={step} />
      ))}
    </div>
  )
}
