/**
 * Shared types and utilities for reasoning model thinking traces.
 *
 * Used by:
 * - playground.tsx  (live streaming traces)
 * - chat-message.tsx (stored traces from run_events DB)
 * - reasoning-ticker.tsx (unified live/past reasoning display)
 */

import type { RunEvent } from '@/types/api'

// ---------------------------------------------------------------------------
// Legacy types (preserved for backward compat — event-timeline, etc.)
// ---------------------------------------------------------------------------

export interface ThinkingTrace {
  index: number
  content: string
  done: boolean
  expanded: boolean
  startTime: number
  endTime?: number
  durationMs?: number
  tools?: ToolCallInfo[]
}

export interface ToolCallInfo {
  name: string
  args: Record<string, unknown>
  result?: Record<string, unknown>
  status: 'ok' | 'error'
}

/** @deprecated Use ReasoningStep instead */
export interface LiveToolStep {
  toolCallId: string
  name: string
  args: Record<string, unknown>
  result?: Record<string, unknown>
  status: 'running' | 'done_ok' | 'done_error'
  durationMs?: number
  startTime: number
  endTime?: number
}

// ---------------------------------------------------------------------------
// ReasoningTicker types
// ---------------------------------------------------------------------------

export type StepStatus = 'active' | 'done' | 'done_error' | 'upcoming'
export type Tone = 'system' | 'natural'

export interface StepLabel {
  active: string
  done: string
  failed?: string
}

/**
 * One step in the reasoning trace — the primary data structure for ReasoningTicker.
 *
 * Rules:
 * - `text` is NEVER mutated after creation (progressive vagueness is render-layer only)
 * - `startedAt` is always Date.now() at creation (for latency debugging + replay ordering)
 * - `repeatCount` is computed on render from the steps array, never stored here
 */
export interface ReasoningStep {
  /** Unique ID: tool_call_id for tool steps, '__thinking-N' or '__responding' for synthetic */
  id: string
  /** Resolved label — never a raw tool name */
  text: string
  /** Resolved failed label shown in ticker on done_error (from vocab) */
  failedText?: string
  status: StepStatus
  /** Date.now() when step became active — ordering, latency debugging */
  startedAt: number
  /** Server-measured duration in ms (done/done_error only) */
  durationMs?: number
  /** Reserved: for future step grouping (e.g. 'web' groups search+read+parse) */
  groupId?: string
  /** Tool details for steps that came from tool calls */
  tool?: {
    name: string
    args: Record<string, unknown>
    result?: Record<string, unknown>
  }
}

// ---------------------------------------------------------------------------
// TIMING — all durations in one place
// ---------------------------------------------------------------------------

export const TIMING = {
  /** Active step must be visible for at least this long (legibility) */
  MIN_STEP_DURATION_MS: 400,
  /** Rhythm pause after a step completes before next activates */
  POST_COMPLETE_PAUSE_MS: 200,
  /** Error pulse duration — one full amber cycle (visibility) */
  ERROR_PULSE_DURATION_MS: 1800,
  /** Normal text crossfade */
  TRANSITION_DEFAULT_MS: 150,
  /** Vague→specific transition (feels like resolution, not correction) */
  TRANSITION_FROM_THINKING_MS: 80,
  /** Height expand animation */
  EXPAND_MS: 200,
  /** Height collapse animation */
  COLLAPSE_MS: 150,
  /** Progressive vagueness schedule for long __thinking steps */
  THINKING_LABELS: [
    { afterMs: 0, text: 'Thinking…' },
    { afterMs: 2500, text: 'Still thinking…' },
    { afterMs: 5000, text: 'Reasoning through this…' },
  ] as const,
} as const

// ---------------------------------------------------------------------------
// Vocabulary maps
// ---------------------------------------------------------------------------

const VOCAB_SYSTEM: Record<string, StepLabel> = {
  core_memory_save: {
    active: 'Saving to memory…',
    done: 'Saved to memory',
    failed: "Couldn't save to memory",
  },
  core_memory_remove: {
    active: 'Forgetting…',
    done: 'Removed from memory',
    failed: "Couldn't remove from memory",
  },
  memory_search: { active: 'Searching memory…', done: 'Searched memory' },
  memory_remember: { active: 'Remembering…', done: 'Stored to memory' },
  web_search: { active: 'Searching the web…', done: 'Found results', failed: 'Search failed' },
  exec_bash: {
    active: 'Running command…',
    done: 'Command finished',
    failed: 'Command failed',
  },
  file_read: { active: 'Reading file…', done: 'Read file', failed: "Couldn't read file" },
  file_write: { active: 'Writing file…', done: 'Wrote file', failed: "Couldn't write file" },
  // Synthetic lifecycle steps
  __thinking: { active: 'Thinking…', done: 'Thought through' },
  __responding: { active: 'Composing response…', done: 'Done' },
}

const VOCAB_NATURAL: Record<string, StepLabel> = {
  core_memory_save: { active: 'Remembering this…', done: 'Got it', failed: "Couldn't remember" },
  core_memory_remove: { active: 'Forgetting this…', done: 'Forgotten' },
  memory_search: { active: 'Looking that up…', done: 'Found it' },
  memory_remember: { active: 'Remembering…', done: 'Remembered' },
  web_search: { active: 'Checking the web…', done: 'Found results', failed: 'Search failed' },
  exec_bash: { active: 'Running something…', done: 'Done', failed: 'Something went wrong' },
  file_read: { active: 'Reading…', done: 'Read it' },
  file_write: { active: 'Writing…', done: 'Written' },
  __thinking: { active: 'Thinking…', done: 'Done thinking' },
  __responding: { active: 'Composing response…', done: 'Done' },
}

const VOCABS: Record<Tone, Record<string, StepLabel>> = {
  system: VOCAB_SYSTEM,
  natural: VOCAB_NATURAL,
}

function humanizeFallback(toolName: string, tone: Tone): StepLabel {
  const words = toolName.replace(/_/g, ' ')
  const cap = words.charAt(0).toUpperCase() + words.slice(1)
  if (tone === 'natural') return { active: 'Working on this…', done: cap }
  return { active: `${cap}…`, done: cap }
}

export function resolveLabel(toolName: string, tone: Tone = 'system'): StepLabel {
  return VOCABS[tone][toolName] ?? humanizeFallback(toolName, tone)
}

// ---------------------------------------------------------------------------
// resolveTickerText — derived display string for collapsed ticker
// ---------------------------------------------------------------------------

/** What label does a step show in the ticker? Accounts for error state. */
function getStepDisplay(s: ReasoningStep): string {
  return s.status === 'done_error' && s.failedText ? s.failedText : s.text
}

/**
 * Derives the collapsed ticker text from the current steps array.
 * Pure function — never stored as state.
 *
 * Rules:
 * - isActive=false + isExpanded=false → always "Done"
 * - active step → step text (never count)
 * - trailing repeated done steps → "Label (×N)" using display label (not raw text)
 */
export function resolveTickerText(
  steps: ReasoningStep[],
  isActive: boolean,
  isExpanded: boolean,
  thinkingOverride?: string | null
): string {
  if (!isActive && !isExpanded) return 'Done'

  const last = steps.at(-1)
  if (!last) return 'Thinking…'

  if (last.status === 'active') {
    // Apply progressive vagueness override (render-layer only — step.text unchanged)
    if (thinkingOverride && last.id.startsWith('__thinking')) return thinkingOverride
    return last.text
  }

  const displayText = getStepDisplay(last)

  // Count consecutive trailing done steps with the same display label
  let count = 0
  for (let i = steps.length - 1; i >= 0; i--) {
    if (getStepDisplay(steps[i]) === displayText && steps[i].status !== 'active') count++
    else break
  }

  return count > 1 ? `${displayText} (×${count})` : displayText
}

// ---------------------------------------------------------------------------
// buildReasoningStepsFromEvents — DB replay → ReasoningStep[]
// ---------------------------------------------------------------------------

/**
 * Reconstructs a ReasoningStep[] from persisted run events (for past messages).
 * Pairs tool.started (args) with tool.finished (result, duration) by tool_call_id.
 * Synthetic __thinking steps are derived from run.thinking events.
 * Steps are ordered by event seq.
 */
export function buildReasoningStepsFromEvents(events: RunEvent[]): ReasoningStep[] {
  const steps: ReasoningStep[] = []
  const startedByCallId = new Map<
    string,
    { name: string; args: Record<string, unknown>; seq: number }
  >()

  const sorted = [...events].sort((a, b) => a.seq - b.seq)
  let thinkingCount = 0

  for (const event of sorted) {
    if (event.type === 'run.thinking') {
      const summary = (event.data?.summary as string) || 'Thinking'
      const durationMs = event.data?.duration_ms as number | undefined
      steps.push({
        id: `__thinking-${thinkingCount++}`,
        text: summary,
        status: 'done',
        startedAt: 0, // not meaningful for persisted events
        durationMs,
      })
    }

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
      const toolName = started?.name ?? (event.data?.name as string) ?? 'unknown'
      const result = event.data?.result as Record<string, unknown> | undefined
      const durationMs = event.data?.duration_ms as number | undefined
      const isError = result?.status === 'error'
      const label = resolveLabel(toolName)

      steps.push({
        id: callId,
        text: label.done,
        failedText: label.failed,
        status: isError ? 'done_error' : 'done',
        startedAt: 0,
        durationMs,
        tool: {
          name: toolName,
          args: started?.args ?? {},
          result,
        },
      })
    }
  }

  return steps
}

// ---------------------------------------------------------------------------
// Legacy helpers (preserved for event-timeline and other consumers)
// ---------------------------------------------------------------------------

export function extractThinkingSummary(content: string): string {
  const trimmed = content.trim()
  if (!trimmed) return 'Reasoning...'
  const firstLine = trimmed.split('\n').find((l) => l.trim()) ?? trimmed
  const match = firstLine.match(/^[^.!?]+[.!?]/)
  const summary = match ? match[0].trim() : firstLine.trim()
  return summary.length > 120 ? summary.slice(0, 117) + '...' : summary
}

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

export interface IterationStep {
  iteration: number
  summary: string
  durationMs: number | null
  tools: ToolCallInfo[]
}

export function groupEventsByIterationFull(events: RunEvent[]): IterationStep[] {
  const thinkingByIter = new Map<number, RunEvent>()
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
        /* ignore */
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

/** @deprecated Use buildReasoningStepsFromEvents instead */
export function buildToolStepsFromEvents(events: RunEvent[]): LiveToolStep[] {
  const startedByCallId = new Map<
    string,
    { name: string; args: Record<string, unknown>; seq: number }
  >()
  const steps: LiveToolStep[] = []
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
        startTime: 0,
        endTime: 0,
      })
    }
  }

  return steps
}
