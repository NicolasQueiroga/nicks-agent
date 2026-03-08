/**
 * Shared types and utilities for reasoning model thinking traces.
 *
 * Used by:
 * - playground.tsx  (live streaming traces)
 * - chat-message.tsx (stored traces from run_events DB)
 */

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface ThinkingTrace {
  /** 0-based index matching the `run.thinking` event `index` field */
  index: number
  /** Display text — latest step summary while streaming, first summary when done */
  content: string
  /** Full raw thinking trace (available after `run.thinking` arrives, shown on expand) */
  trace?: string
  /** True once </think> has been received (or run.thinking event arrives) */
  done: boolean
  /** Whether the full trace is expanded in the UI */
  expanded: boolean
  /** Timestamp when first thinking_step of this trace arrived (for duration display) */
  startTime: number
  /** Timestamp when trace completed (undefined while still streaming) */
  endTime?: number
}

// ---------------------------------------------------------------------------
// Summary extraction
// ---------------------------------------------------------------------------

/**
 * Extracts a short human-readable summary from raw thinking content.
 *
 * Takes the first sentence (up to . ! ?) from the first non-empty line,
 * capped at 120 characters. This is what the user sees in collapsed chips.
 *
 * Examples:
 *   "Okay, the user just said hi..." → "Okay, the user just said hi."
 *   "Let me analyze this step by step.\nFirst..." → "Let me analyze this step by step."
 *   (empty / whitespace only) → "Reasoning..."
 */
export function extractThinkingSummary(content: string): string {
  const trimmed = content.trim()
  if (!trimmed) return 'Reasoning...'

  // First non-empty line
  const firstLine = trimmed.split('\n').find((l) => l.trim()) ?? trimmed

  // First sentence within that line
  const match = firstLine.match(/^[^.!?]+[.!?]/)
  const summary = match ? match[0].trim() : firstLine.trim()

  return summary.length > 120 ? summary.slice(0, 117) + '...' : summary
}

// ---------------------------------------------------------------------------
// Duration formatting
// ---------------------------------------------------------------------------

export function formatThinkingDuration(startTime: number, endTime?: number): string | null {
  if (!endTime) return null
  const seconds = (endTime - startTime) / 1000
  return seconds < 10 ? `${seconds.toFixed(1)}s` : `${Math.round(seconds)}s`
}
