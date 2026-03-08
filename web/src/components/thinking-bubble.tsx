import { Loader2, ChevronDown, ChevronRight } from 'lucide-react'

interface ThinkingBubbleProps {
  /** First-sentence summary shown in the collapsed chip */
  summary: string
  /** Full raw thinking content (shown when expanded) */
  trace?: string
  /** True once this trace is complete */
  isDone: boolean
  /** Optional "Thought for Xs" label when done */
  durationLabel?: string | null
  /** Whether the full trace is currently expanded */
  expanded: boolean
  onToggle: () => void
}

/**
 * A single collapsible thinking trace chip.
 *
 * Collapsed: shows summary + optional duration
 * Expanded: shows full raw reasoning trace in a scrollable pre block
 *
 * Used by playground.tsx (live streaming) and chat-message.tsx (stored runs).
 */
export function ThinkingBubble({
  summary,
  trace,
  isDone,
  durationLabel,
  expanded,
  onToggle,
}: ThinkingBubbleProps) {
  return (
    <div className="text-xs">
      <button
        onClick={onToggle}
        className="flex items-center gap-1.5 text-muted-foreground/80 hover:text-foreground transition-colors w-full text-left"
      >
        {isDone ? (
          expanded ? (
            <ChevronDown className="h-3 w-3 shrink-0 text-muted-foreground/60" />
          ) : (
            <ChevronRight className="h-3 w-3 shrink-0 text-muted-foreground/60" />
          )
        ) : (
          <Loader2 className="h-3 w-3 shrink-0 animate-spin" />
        )}

        <span className="font-medium shrink-0">💭</span>

        <span className={isDone ? 'text-muted-foreground/60' : 'text-muted-foreground'}>
          {isDone ? summary : summary || 'Reasoning...'}
        </span>

        {isDone && durationLabel && (
          <span className="text-muted-foreground/40 shrink-0">· {durationLabel}</span>
        )}
      </button>

      {expanded && trace && (
        <pre className="mt-1.5 ml-4 p-2.5 rounded-md bg-muted/40 border border-border/40 text-[11px] text-muted-foreground/60 font-mono max-h-52 overflow-y-auto whitespace-pre-wrap leading-relaxed">
          {trace}
        </pre>
      )}
    </div>
  )
}
