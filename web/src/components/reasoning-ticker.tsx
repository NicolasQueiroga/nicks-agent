/**
 * ReasoningTicker — unified live reasoning display.
 *
 * Collapsed (default): one continuously-updating line showing the current step.
 * Expanded (on click): full chronological trace with nested tool details per step.
 *
 * Design spec: /Users/nick/.letta/plans/2026-03-reasoning-ticker.md
 */

import { useState, useRef, useEffect, useMemo, useCallback } from 'react'
import {
  ChevronRight,
  ChevronDown,
  Check,
  AlertTriangle,
  Loader2,
  Brain,
  Globe,
  Terminal,
  FileText,
  Wrench,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import {
  type ReasoningStep,
  TIMING,
  resolveTickerText,
  formatDurationMs,
} from '@/lib/thinking-utils'

// ---------------------------------------------------------------------------
// Tool icon helper
// ---------------------------------------------------------------------------

/** Returns a rendered icon element — NOT a component constructor — to satisfy
 *  react-hooks/static-components (no dynamic component creation in render). */
function renderToolIcon(name: string, className: string) {
  if (name.startsWith('exec_bash') || name === 'bash') return <Terminal className={className} />
  if (name.startsWith('web_search') || name === 'search') return <Globe className={className} />
  if (name.startsWith('core_memory') || name.startsWith('memory'))
    return <Brain className={className} />
  if (name.startsWith('file_')) return <FileText className={className} />
  return <Wrench className={className} />
}

// ---------------------------------------------------------------------------
// ExpandedStepRow — one row in the expanded trace view
// ---------------------------------------------------------------------------

interface ExpandedStepRowProps {
  step: ReasoningStep
}

function ExpandedStepRow({ step }: ExpandedStepRowProps) {
  const [toolExpanded, setToolExpanded] = useState(false)
  const isActive = step.status === 'active'
  const isError = step.status === 'done_error'
  const hasTool = !!step.tool

  const displayText = isError && step.failedText ? step.failedText : step.text

  return (
    <div className="text-xs">
      {/* Step row */}
      <div className="flex items-center gap-2 min-h-[20px]">
        {/* Status icon */}
        <span className="shrink-0 w-3 h-3 flex items-center justify-center">
          {isActive ? (
            <Loader2 className="h-3 w-3 animate-spin text-blue-400" />
          ) : isError ? (
            <AlertTriangle className="h-3 w-3 text-amber-400/80" />
          ) : (
            <Check className="h-3 w-3 text-green-500/60" />
          )}
        </span>

        {/* Step text */}
        <span
          className={cn(
            'flex-1',
            isActive && 'text-muted-foreground/80',
            isError && 'text-amber-400/70',
            !isActive && !isError && 'text-muted-foreground/60'
          )}
        >
          {displayText}
        </span>

        {/* Duration */}
        {step.durationMs != null && (
          <span className="text-muted-foreground/30 shrink-0 tabular-nums">
            {formatDurationMs(step.durationMs)}
          </span>
        )}
      </div>

      {/* Nested tool detail (collapsible) */}
      {hasTool && step.tool && (
        <div className="ml-5 mt-0.5">
          <button
            onClick={() => setToolExpanded((p) => !p)}
            className="flex items-center gap-1 text-[11px] text-muted-foreground/35 hover:text-muted-foreground/60 transition-colors"
          >
            {step.tool && renderToolIcon(step.tool.name, 'h-2.5 w-2.5 shrink-0')}
            <ChevronRight
              className={cn(
                'h-2.5 w-2.5 shrink-0 transition-transform duration-150',
                toolExpanded && 'rotate-90'
              )}
            />
            <span className="font-mono">{step.tool.name}</span>
          </button>

          {toolExpanded && (
            <div className="ml-4 mt-1 space-y-0.5 text-[11px] font-mono text-muted-foreground/35">
              {Object.keys(step.tool.args).length > 0 && (
                <div className="break-all">
                  <span className="text-muted-foreground/50">args: </span>
                  {JSON.stringify(step.tool.args).slice(0, 200)}
                  {JSON.stringify(step.tool.args).length > 200 ? '…' : ''}
                </div>
              )}
              {step.tool.result && (
                <div className="break-all">
                  <span className="text-muted-foreground/50">result: </span>
                  {JSON.stringify(step.tool.result).slice(0, 300)}
                  {JSON.stringify(step.tool.result).length > 300 ? '…' : ''}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// ReasoningTicker
// ---------------------------------------------------------------------------

interface ReasoningTickerProps {
  steps: ReasoningStep[]
  isActive: boolean
  // tone is reserved for future natural-language vocab switching
  // tone?: Tone
  className?: string
}

export function ReasoningTicker({ steps, isActive, className }: ReasoningTickerProps) {
  const [isExpanded, setIsExpanded] = useState(false)
  const isTransitioningRef = useRef(false)
  const pendingToggleRef = useRef(false)
  const thinkingStartRef = useRef<number | null>(null)
  const errorTimestampRef = useRef<number | null>(null)
  const contentRef = useRef<HTMLDivElement>(null)

  // Ticking clock — makes hasRecentError reactive (re-evaluates every 100ms)
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    if (!isActive) return
    const interval = setInterval(() => setNow(Date.now()), 100)
    return () => clearInterval(interval)
  }, [isActive])

  // Progressive vagueness — evolves thinking text without mutating steps
  const [thinkingOverride, setThinkingOverride] = useState<string | null>(null)

  useEffect(() => {
    const last = steps.at(-1)
    if (!last || !last.id.startsWith('__thinking') || last.status !== 'active') {
      setThinkingOverride(null)
      thinkingStartRef.current = null
      return
    }
    if (!thinkingStartRef.current) thinkingStartRef.current = Date.now()

    const interval = setInterval(() => {
      const elapsed = Date.now() - (thinkingStartRef.current ?? 0)
      const label = [...TIMING.THINKING_LABELS]
        .slice()
        .reverse()
        .find((l) => elapsed >= l.afterMs)
      setThinkingOverride((prev) => {
        const next = label?.text ?? null
        return prev === next ? prev : next // prevent re-firing animation on same label
      })
    }, 500)

    return () => clearInterval(interval)
  }, [steps])

  // Track error timestamp for amber pulse
  useEffect(() => {
    const hasError = steps.some((s) => s.status === 'done_error')
    if (hasError && errorTimestampRef.current === null) {
      errorTimestampRef.current = Date.now()
    }
    if (!hasError) {
      errorTimestampRef.current = null
    }
  }, [steps])

  // Derived values
  const tickerText = resolveTickerText(steps, isActive, isExpanded, thinkingOverride)

  const hasRecentError = useMemo(() => {
    return (
      steps.some((s) => s.status === 'done_error') &&
      errorTimestampRef.current != null &&
      now - errorTimestampRef.current < TIMING.ERROR_PULSE_DURATION_MS
    )
  }, [steps, now])

  // Mark transitioning when ticker text changes (for expand debounce)
  const prevTickerTextRef = useRef(tickerText)
  useEffect(() => {
    if (prevTickerTextRef.current !== tickerText) {
      prevTickerTextRef.current = tickerText
      isTransitioningRef.current = true
      // Will be reset in handleAnimationEnd; safety fallback timeout
      const timeout = setTimeout(() => {
        isTransitioningRef.current = false
        if (pendingToggleRef.current) {
          pendingToggleRef.current = false
          setIsExpanded((prev) => !prev)
        }
      }, TIMING.TRANSITION_DEFAULT_MS + 20)
      return () => clearTimeout(timeout)
    }
  }, [tickerText])

  const handleAnimationEnd = useCallback(() => {
    isTransitioningRef.current = false
    if (pendingToggleRef.current) {
      pendingToggleRef.current = false
      setIsExpanded((prev) => !prev)
    }
  }, [])

  const handleExpandClick = useCallback(() => {
    if (isTransitioningRef.current) {
      pendingToggleRef.current = true
      return
    }
    setIsExpanded((prev) => !prev)
  }, [])

  // Dot state
  const dotClass = cn(
    'h-2 w-2 rounded-full shrink-0 transition-colors duration-200',
    isActive && !hasRecentError && 'bg-blue-400 animate-pulse-dot',
    isActive && hasRecentError && 'bg-amber-400 animate-pulse-dot',
    !isActive && 'bg-green-500/60'
  )

  // Cap steps at 100 to prevent pathological runs from breaking UI
  const displaySteps = steps.length > 100 ? steps.slice(-100) : steps

  if (steps.length === 0 && !isActive) return null

  return (
    <div className={cn('text-xs', className)}>
      {/* Collapsed row — always visible */}
      <button
        onClick={handleExpandClick}
        className="flex items-center gap-2 w-full text-left group py-0.5"
      >
        <span className={dotClass} />

        {/* Text — React key triggers remount → CSS fade-in plays on change */}
        <span
          key={tickerText}
          className={cn(
            'animate-fade-in flex-1 truncate',
            isActive ? 'text-muted-foreground/80' : 'text-muted-foreground/55'
          )}
          onAnimationEnd={handleAnimationEnd}
        >
          {tickerText}
        </span>

        {/* Expand hint — invisible at rest, fades on hover */}
        <span className="shrink-0 opacity-0 group-hover:opacity-40 transition-opacity duration-150">
          {isExpanded ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
        </span>
      </button>

      {/* Expanded trace */}
      <div
        ref={contentRef}
        style={{
          maxHeight: isExpanded ? `${Math.min(displaySteps.length * 44 + 40, 360)}px` : '0px',
        }}
        className="overflow-hidden transition-[max-height] duration-200 ease-out"
      >
        <div
          className={cn(
            'pt-2 pb-1 pl-4 space-y-2 overflow-y-auto',
            displaySteps.length > 7 && 'max-h-72'
          )}
        >
          {displaySteps.map((step) => (
            <ExpandedStepRow key={step.id} step={step} />
          ))}

          {/* Terminal "Done" row when complete */}
          {!isActive && (
            <div className="flex items-center gap-2 text-xs text-muted-foreground/30 pt-0.5">
              <Check className="h-3 w-3 shrink-0 text-green-500/40" />
              <span>Done</span>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
