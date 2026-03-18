import { Loader2 } from 'lucide-react'

interface ThinkingBubbleProps {
  /** Summary text shown in the chip (e.g. "Thinking", "Reasoning...") */
  summary: string
  /** True once thinking is complete */
  isDone: boolean
  /** Optional duration label (e.g. "1.2s") */
  durationLabel?: string | null
}

/**
 * A simple thinking indicator chip.
 *
 * Shows a spinner while the model is reasoning, then a summary + duration
 * when done. Tool call details are handled by AgentSteps/ToolStepCard.
 */
export function ThinkingBubble({ summary, isDone, durationLabel }: ThinkingBubbleProps) {
  return (
    <div className="text-xs">
      <div className="flex items-center gap-1.5 text-muted-foreground/80">
        {isDone ? (
          <span className="h-3 w-3 shrink-0" />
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
      </div>
    </div>
  )
}
