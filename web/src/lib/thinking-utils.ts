/**
 * Shared types and utilities for reasoning model thinking traces.
 *
 * Used by:
 * - playground.tsx  (live streaming traces)
 * - chat-message.tsx (stored traces from run_events DB)
 */

import type { RunEvent } from '@/types/api'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface ThinkingTrace {
  /** 0-based index matching the `run.thinking` event `iteration` field */
  index: number
  /** Short summary displayed in the chip */
  content: string
  /** True once run.thinking has been received */
  done: boolean
  /** Whether tool details are expanded in the UI */
  expanded: boolean
  /** Timestamp when thinking_started arrived (for duration display during streaming) */
  startTime: number
  /** Timestamp when trace completed */
  endTime?: number
  /** Server-measured duration in ms (from backend) */
  durationMs?: number
  /** Tool calls associated with this thinking step */
  tools?: ToolCallInfo[]
}

/** Parsed tool call info for display in thinking bubbles */
export interface ToolCallInfo {
  name: string
  args: Record<string, unknown>
  result?: Record<string, unknown>
  status: 'ok' | 'error'
}

// ---------------------------------------------------------------------------
// Live tool step — individual tool call card (Claude/Perplexity style)
// ---------------------------------------------------------------------------

/** One individual tool call — each gets its own card in the UI */
export interface LiveToolStep {
  /** tool_call_id from the tool.started event */
  toolCallId: string
  /** Tool function name */
  name: string
  /** Parsed arguments */
  args: Record<string, unknown>
  /** Result from tool.finished (undefined while running) */
  result?: Record<string, unknown>
  /** Current state */
  status: 'running' | 'done_ok' | 'done_error'
  /** Backend-measured duration in ms (from tool.finished) */
  durationMs?: number
  /** Timestamp when tool.started was received (for live duration) */
  startTime: number
  /** Timestamp when tool.finished was received */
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

export function formatDurationMs(ms: number | undefined | null): string | null {
  if (ms == null) return null
  const seconds = ms / 1000
  return seconds < 10 ? `${seconds.toFixed(1)}s` : `${Math.round(seconds)}s`
}

// ---------------------------------------------------------------------------
// Iteration grouping — groups run events into per-iteration steps
// ---------------------------------------------------------------------------

/** One iteration of the agentic loop: thinking + optional tool calls */
export interface IterationStep {
  iteration: number
  summary: string
  durationMs: number | null
  tools: ToolCallInfo[]
}

/**
 * Groups run events by iteration into IterationStep objects.
 * Pairs tool.started args with tool.finished results using tool_call_id.
 *
 * Each iteration has one `run.thinking` event and zero or more
 * `tool.started`/`tool.finished` pairs, all sharing the same `iteration`
 * field in their event data.
 */
export function groupEventsByIterationFull(events: RunEvent[]): IterationStep[] {
  const thinkingByIter = new Map<number, RunEvent>()
  // tool.started keyed by tool_call_id → args
  const toolArgsByCallId = new Map<string, string>()
  const toolsByIter = new Map<number, ToolCallInfo[]>()

  for (const event of events) {
    const iteration = event.data?.iteration as number | undefined

    if (event.type === 'run.thinking' && iteration != null) {
      thinkingByIter.set(iteration, event)
    }

    if (event.type === 'tool.started') {
      const callId = event.data?.tool_call_id as string
      if (callId) {
        toolArgsByCallId.set(callId, (event.data?.arguments as string) ?? '{}')
      }
    }

    if (event.type === 'tool.finished' && iteration != null) {
      const tools = toolsByIter.get(iteration) ?? []
      const result = event.data?.result as Record<string, unknown> | undefined
      const callId = event.data?.tool_call_id as string
      let args: Record<string, unknown> = {}
      try {
        args = JSON.parse(toolArgsByCallId.get(callId) ?? '{}') as Record<string, unknown>
      } catch {
        /* ignore parse errors */
      }
      tools.push({
        name: (event.data?.name as string) ?? 'unknown',
        args,
        result,
        status: result?.status === 'error' ? 'error' : 'ok',
      })
      toolsByIter.set(iteration, tools)
    }
  }

  const iterations = [...new Set([...thinkingByIter.keys(), ...toolsByIter.keys()])].sort(
    (a, b) => a - b
  )

  return iterations.map((iter) => {
    const thinkingEvent = thinkingByIter.get(iter)
    return {
      iteration: iter,
      summary:
        (thinkingEvent?.data?.summary as string) ||
        extractThinkingSummary((thinkingEvent?.data?.content as string) ?? ''),
      durationMs: (thinkingEvent?.data?.duration_ms as number) ?? null,
      tools: toolsByIter.get(iter) ?? [],
    }
  })
}

// ---------------------------------------------------------------------------
// Build individual tool steps from DB events (for past messages)
// ---------------------------------------------------------------------------

/**
 * Builds per-tool-call LiveToolStep objects from persisted run events.
 * Pairs `tool.started` (args) with `tool.finished` (result, duration) by tool_call_id.
 * Returns steps ordered by event seq.
 */
export function buildToolStepsFromEvents(events: RunEvent[]): LiveToolStep[] {
  const startedByCallId = new Map<
    string,
    { name: string; args: Record<string, unknown>; seq: number }
  >()
  const steps: LiveToolStep[] = []

  // Sort by seq to maintain order
  const sorted = [...events].sort((a, b) => a.seq - b.seq)

  for (const event of sorted) {
    if (event.type === 'tool.started') {
      const callId = event.data?.tool_call_id as string
      if (!callId) continue
      let args: Record<string, unknown> = {}
      try {
        args = JSON.parse((event.data?.arguments as string) ?? '{}') as Record<string, unknown>
      } catch {
        /* ignore */
      }
      startedByCallId.set(callId, {
        name: (event.data?.name as string) ?? 'unknown',
        args,
        seq: event.seq,
      })
    }

    if (event.type === 'tool.finished') {
      const callId = event.data?.tool_call_id as string
      if (!callId) continue
      const started = startedByCallId.get(callId)
      const result = event.data?.result as Record<string, unknown> | undefined
      const durationMs = event.data?.duration_ms as number | undefined

      steps.push({
        toolCallId: callId,
        name: started?.name ?? (event.data?.name as string) ?? 'unknown',
        args: started?.args ?? {},
        result,
        status: result?.status === 'error' ? 'done_error' : 'done_ok',
        durationMs,
        startTime: 0, // not meaningful for persisted events
        endTime: 0,
      })
    }
  }

  return steps
}
