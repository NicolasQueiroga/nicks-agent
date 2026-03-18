import { useState, useRef, useEffect, useCallback } from 'react'
import { useQuery, useMutation } from '@tanstack/react-query'
import { Send, Square, Loader2, Bot, Shield } from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { ReasoningTicker } from '@/components/reasoning-ticker'
import {
  type ReasoningStep,
  TIMING,
  resolveLabel,
  buildReasoningStepsFromEvents,
} from '@/lib/thinking-utils'
import { api } from '@/api/client'
import type { Message, Run, RunEvent } from '@/types/api'

/** Persisted reasoning steps for a completed run (survives message finalization) */
interface PersistedRunSteps {
  steps: ReasoningStep[]
  events: RunEvent[] // raw events preserved for replay fidelity
}

// ---------------------------------------------------------------------------
// Step timing queue — enforces MIN_STEP_DURATION and POST_COMPLETE_PAUSE
// ---------------------------------------------------------------------------

type QueuedUpdate = { fn: () => void; delayMs: number }

function makeStepQueue() {
  const queue: QueuedUpdate[] = []
  let processing = false
  // Epoch: incremented on flush. Captured in each drain call so in-flight
  // setTimeout closures are invalidated even after the array is cleared.
  let epoch = 0

  function drain(queueEpoch: number) {
    if (queueEpoch !== epoch) {
      processing = false
      return
    }
    const next = queue.shift()
    if (!next) {
      processing = false
      return
    }
    processing = true
    setTimeout(() => {
      // Guard: only execute if this drain cycle is still current
      if (queueEpoch === epoch) next.fn()
      drain(queueEpoch)
    }, next.delayMs)
  }

  function enqueue(fn: () => void, delayMs = 0) {
    queue.push({ fn, delayMs })
    if (!processing) drain(epoch)
  }

  function flush() {
    epoch++ // invalidates all in-flight setTimeout closures
    queue.length = 0
    processing = false
  }

  return { enqueue, flush }
}

export function PlaygroundPage() {
  const [inputValue, setInputValue] = useState('')
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [currentRun, setCurrentRun] = useState<Run | null>(null)
  const [streamingContent, setStreamingContent] = useState('')
  const [isStreaming, setIsStreaming] = useState(false)

  // --- Unified live reasoning steps ---
  const [liveSteps, setLiveSteps] = useState<ReasoningStep[]>([])

  // --- Persisted state (survives finalization) ---
  const [messageSteps, setMessageSteps] = useState<Map<string, PersistedRunSteps>>(new Map())

  const messagesEndRef = useRef<HTMLDivElement>(null)
  const eventSourceRef = useRef<EventSource | null>(null)
  const highestSeqRef = useRef(0) // forward-only gate
  const stepQueue = useRef(makeStepQueue())
  // Track step start times for MIN_STEP_DURATION enforcement
  const stepStartTimes = useRef<Map<string, number>>(new Map())
  // Counter for synthetic step IDs
  const thinkingCountRef = useRef(0)
  const respondingPushedRef = useRef(false)
  const respondingDoneRef = useRef(false)

  // Fetch users and find the admin user
  const { data: users, isLoading: usersLoading } = useQuery({
    queryKey: ['users', 'all'],
    queryFn: api.users.listAll,
  })

  const adminUser = users?.find((u) => u.is_admin && u.is_active)

  const { data: threads } = useQuery({
    queryKey: ['threads', adminUser?.id],
    queryFn: () => api.threads.list({ user_id: adminUser!.id, limit: 1 }),
    enabled: !!adminUser?.id,
  })

  const mainThread = threads?.find((t) => t.is_main) || threads?.[0]

  const { data: threadMessages, refetch: refetchMessages } = useQuery({
    queryKey: ['messages', mainThread?.id],
    queryFn: () => api.messages.list(mainThread!.id, 100),
    enabled: !!mainThread?.id,
  })

  useEffect(() => {
    if (threadMessages) setMessages(threadMessages)
  }, [threadMessages])

  // Load persisted reasoning steps from DB for past assistant messages
  useEffect(() => {
    const loadSteps = async () => {
      for (const msg of messages) {
        if (msg.role !== 'assistant') continue
        const runId = msg.metadata?.run_id as string | undefined
        if (!runId || messageSteps.has(runId)) continue
        try {
          const details = await api.runs.details(runId)
          if (details?.events?.length) {
            const steps = buildReasoningStepsFromEvents(details.events)
            if (steps.length > 0) {
              setMessageSteps((prev) =>
                new Map(prev).set(runId, { steps, events: details.events as RunEvent[] })
              )
            }
          }
        } catch {
          // Run details not available — skip silently
        }
      }
    }
    loadSteps()
  }, [messages]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, streamingContent, liveSteps])

  useEffect(() => {
    const textarea = textareaRef.current
    if (textarea) {
      textarea.style.height = 'auto'
      textarea.style.height = `${Math.min(textarea.scrollHeight, 200)}px`
    }
  }, [inputValue])

  useEffect(() => {
    return () => {
      if (eventSourceRef.current) eventSourceRef.current.close()
    }
  }, [])

  // Reconnect to active run on page load
  useEffect(() => {
    if (!mainThread?.id || isStreaming) return
    let cancelled = false

    const reconnect = async () => {
      try {
        const runs = await api.runs.list({ thread_id: mainThread.id, status: 'running', limit: 1 })
        const activeRun =
          runs?.[0] ??
          (await api.runs.list({ thread_id: mainThread.id, status: 'queued', limit: 1 }))?.[0]

        if (!activeRun || cancelled) return

        setCurrentRun(activeRun)
        setIsStreaming(true)
        resetLiveState()
        connectToRunStream(activeRun.id)
      } catch {
        // API not available — skip silently
      }
    }
    reconnect()
    return () => {
      cancelled = true
    }
  }, [mainThread?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const cancelMutation = useMutation({
    mutationFn: api.runs.cancel,
    onSuccess: () => {
      if (eventSourceRef.current) {
        eventSourceRef.current.close()
        eventSourceRef.current = null
      }
      if (streamingContent && mainThread) {
        setMessages((prev) => [
          ...prev,
          {
            id: `partial-${Date.now()}`,
            thread_id: mainThread.id,
            role: 'assistant',
            content: streamingContent,
            status: 'partial',
            created_at: new Date().toISOString(),
            metadata: null,
          },
        ])
      }
      setCurrentRun(null)
      setIsStreaming(false)
      setStreamingContent('')
      resetLiveState()
      setTimeout(() => refetchMessages(), 500)
    },
  })

  const getApiKey = () => import.meta.env.VITE_API_KEY || localStorage.getItem('apiKey') || ''

  const resetLiveState = useCallback(() => {
    stepQueue.current.flush()
    setLiveSteps([])
    highestSeqRef.current = 0
    thinkingCountRef.current = 0
    respondingPushedRef.current = false
    respondingDoneRef.current = false
    stepStartTimes.current.clear()
  }, [])

  // Push a new active step (goes through queue for rhythm)
  const pushStep = useCallback((step: ReasoningStep, delayMs = 0) => {
    stepQueue.current.enqueue(() => {
      setLiveSteps((prev) => {
        const next = [...prev, step]
        return next.length > 100 ? next.slice(-100) : next
      })
    }, delayMs)
  }, [])

  // Mark a step done by ID (goes through queue with min-duration enforcement)
  const completeStep = useCallback(
    (
      id: string,
      updates: Partial<Pick<ReasoningStep, 'status' | 'durationMs' | 'tool'>>,
      remainingMs = 0
    ) => {
      stepQueue.current.enqueue(() => {
        setLiveSteps((prev) => prev.map((s) => (s.id === id ? { ...s, ...updates } : s)))
      }, remainingMs)
    },
    []
  )

  // ------------------------------------------------------------------
  // SSE connection
  // ------------------------------------------------------------------
  const connectToRunStream = useCallback(
    (runId: string) => {
      if (eventSourceRef.current) eventSourceRef.current.close()

      const eventSource = new EventSource(
        `/api/v1/runs/${runId}/events?api_key=${encodeURIComponent(getApiKey())}`
      )
      eventSourceRef.current = eventSource

      let fullContent = ''

      // Forward-only gate: discard out-of-order events
      function gate(seq: number, handler: () => void) {
        if (seq <= highestSeqRef.current) {
          if (import.meta.env.DEV) {
            console.warn('[ReasoningTicker] Dropped out-of-order event', {
              expected: `>${highestSeqRef.current}`,
              got: seq,
            })
          }
          return
        }
        highestSeqRef.current = seq
        handler()
      }

      // Anchor seq on run start (reconnect safety)
      eventSource.addEventListener('run.started', (event) => {
        try {
          const parsed = JSON.parse(event.data) as { seq?: number }
          if (parsed.seq != null) {
            highestSeqRef.current = parsed.seq
            setLiveSteps([])
          }
        } catch {
          /* ignore */
        }
      })

      // Thinking started — push synthetic __thinking step
      eventSource.addEventListener('run.thinking_started', (event) => {
        try {
          const parsed = JSON.parse(event.data) as { seq?: number }
          const seq = parsed.seq ?? highestSeqRef.current + 1
          gate(seq, () => {
            const id = `__thinking-${thinkingCountRef.current++}`
            stepStartTimes.current.set(id, Date.now())
            pushStep(
              {
                id,
                text: 'Thinking…',
                status: 'active',
                startedAt: Date.now(),
              },
              TIMING.POST_COMPLETE_PAUSE_MS
            )
          })
        } catch (err) {
          console.error('Error parsing run.thinking_started:', err)
        }
      })

      // Thinking completed — mark done with duration
      eventSource.addEventListener('run.thinking', (event) => {
        try {
          const parsed = JSON.parse(event.data) as {
            seq?: number
            summary?: string
            duration_ms?: number
            iteration?: number
          }
          const seq = parsed.seq ?? highestSeqRef.current + 1
          gate(seq, () => {
            const id = `__thinking-${thinkingCountRef.current - 1}`
            const startTime = stepStartTimes.current.get(id) ?? Date.now()
            const elapsed = Date.now() - startTime
            const remaining = Math.max(0, TIMING.MIN_STEP_DURATION_MS - elapsed)
            completeStep(
              id,
              {
                status: 'done',
                durationMs: parsed.duration_ms,
              },
              remaining
            )
          })
        } catch (err) {
          console.error('Error parsing run.thinking:', err)
        }
      })

      // Tool started — push active tool step
      eventSource.addEventListener('tool.started', (event) => {
        try {
          const parsed = JSON.parse(event.data) as {
            seq?: number
            name: string
            arguments: string
            tool_call_id: string
          }
          const seq = parsed.seq ?? highestSeqRef.current + 1
          gate(seq, () => {
            let args: Record<string, unknown> = {}
            try {
              args = JSON.parse(parsed.arguments) as Record<string, unknown>
            } catch {
              /* ignore */
            }
            const label = resolveLabel(parsed.name)
            const id = parsed.tool_call_id
            stepStartTimes.current.set(id, Date.now())
            pushStep(
              {
                id,
                text: label.active,
                failedText: label.failed,
                status: 'active',
                startedAt: Date.now(),
                tool: { name: parsed.name, args },
              },
              TIMING.POST_COMPLETE_PAUSE_MS
            )
          })
        } catch (err) {
          console.error('Error parsing tool.started:', err)
        }
      })

      // Tool finished — mark done with result + duration
      eventSource.addEventListener('tool.finished', (event) => {
        try {
          const parsed = JSON.parse(event.data) as {
            seq?: number
            name: string
            tool_call_id: string
            result: Record<string, unknown>
            duration_ms?: number
          }
          const seq = parsed.seq ?? highestSeqRef.current + 1
          gate(seq, () => {
            const id = parsed.tool_call_id
            const startTime = stepStartTimes.current.get(id) ?? Date.now()
            const elapsed = Date.now() - startTime
            const isError = parsed.result?.status === 'error'
            const remaining = Math.max(
              0,
              isError
                ? Math.max(TIMING.MIN_STEP_DURATION_MS, TIMING.ERROR_PULSE_DURATION_MS) - elapsed
                : TIMING.MIN_STEP_DURATION_MS - elapsed
            )
            const label = resolveLabel(parsed.name)
            completeStep(
              id,
              {
                status: isError ? 'done_error' : 'done',
                durationMs: parsed.duration_ms,
                tool: { name: parsed.name, args: {}, result: parsed.result },
                // Update text to done/failed label
                ...(isError && label.failed ? { text: label.failed } : { text: label.done }),
              },
              remaining
            )
          })
        } catch (err) {
          console.error('Error parsing tool.finished:', err)
        }
      })

      // Run responding — push __responding step
      eventSource.addEventListener('run.responding', (event) => {
        try {
          const parsed = JSON.parse(event.data) as { seq?: number }
          const seq = parsed.seq ?? highestSeqRef.current + 1
          gate(seq, () => {
            if (respondingPushedRef.current) return
            respondingPushedRef.current = true
            pushStep(
              {
                id: '__responding',
                text: 'Composing response…',
                status: 'active',
                startedAt: Date.now(),
              },
              TIMING.POST_COMPLETE_PAUSE_MS
            )
          })
        } catch (err) {
          console.error('Error parsing run.responding:', err)
        }
      })

      // Content tokens — first token closes __responding step
      eventSource.addEventListener('assistant.token', (event) => {
        try {
          const eventData = JSON.parse(event.data) as { token?: string; seq?: number }
          const token = eventData.token || ''
          fullContent += token
          setStreamingContent(fullContent)

          // First token: mark __responding done
          if (!respondingDoneRef.current && respondingPushedRef.current) {
            respondingDoneRef.current = true
            completeStep('__responding', { status: 'done' })
          }
        } catch (err) {
          console.error('Error parsing assistant.token:', err)
        }
      })

      // Finalize: persist steps, close SSE
      const finalizeRun = () => {
        eventSource.close()
        eventSourceRef.current = null

        // Flush queue FIRST — cancels any in-flight setTimeout closures
        // (e.g. pushStep(__responding) with POST_COMPLETE_PAUSE_MS delay)
        // so they never fire after the run is complete.
        stepQueue.current.flush()

        setLiveSteps((current) => {
          // Mark any remaining active steps as done
          const settled = current.map((s) =>
            s.status === 'active' ? { ...s, status: 'done' as const } : s
          )
          if (settled.length > 0) {
            setMessageSteps((m) => new Map(m).set(runId, { steps: settled, events: [] }))
          }
          return []
        })
      }

      eventSource.addEventListener('assistant.completed', () => {
        finalizeRun()
        if (fullContent && mainThread) {
          setMessages((prev) => [
            ...prev,
            {
              id: `completed-${Date.now()}`,
              thread_id: mainThread.id,
              role: 'assistant',
              content: fullContent,
              status: 'completed',
              created_at: new Date().toISOString(),
              metadata: { run_id: runId },
            },
          ])
        }
        setIsStreaming(false)
        setCurrentRun(null)
        setStreamingContent('')
        setTimeout(() => refetchMessages(), 500)
      })

      eventSource.addEventListener('run.completed', () => {
        finalizeRun()
        if (fullContent && mainThread) {
          setMessages((prev) => {
            if (prev.some((m) => m.id.startsWith('completed-'))) return prev
            return [
              ...prev,
              {
                id: `completed-${Date.now()}`,
                thread_id: mainThread.id,
                role: 'assistant',
                content: fullContent,
                status: 'completed',
                created_at: new Date().toISOString(),
                metadata: { run_id: runId },
              },
            ]
          })
        }
        setIsStreaming(false)
        setCurrentRun(null)
        setStreamingContent('')
        setTimeout(() => refetchMessages(), 500)
      })

      eventSource.addEventListener('run.failed', (event) => {
        eventSource.close()
        eventSourceRef.current = null
        setIsStreaming(false)
        setCurrentRun(null)
        setStreamingContent('')
        resetLiveState()
        try {
          const eventData = JSON.parse(event.data) as { error?: string }
          const errorMsg = eventData.error || 'Unknown error'
          if (mainThread) {
            setMessages((prev) => [
              ...prev,
              {
                id: `error-${Date.now()}`,
                thread_id: mainThread.id,
                role: 'assistant',
                content: `Error: ${errorMsg}`,
                status: 'completed',
                created_at: new Date().toISOString(),
                metadata: null,
              },
            ])
          }
        } catch (err) {
          console.error('Error parsing run.failed:', err)
        }
      })

      eventSource.addEventListener('error', (event) => {
        eventSource.close()
        eventSourceRef.current = null
        setIsStreaming(false)
        setCurrentRun(null)
        setStreamingContent('')
        resetLiveState()
        try {
          const eventData = JSON.parse((event as MessageEvent).data || '{}') as {
            error?: string
          }
          const errorMsg = eventData.error || 'Connection error'
          if (mainThread) {
            setMessages((prev) => [
              ...prev,
              {
                id: `error-${Date.now()}`,
                thread_id: mainThread.id,
                role: 'assistant',
                content: `Error: ${errorMsg}`,
                status: 'completed',
                created_at: new Date().toISOString(),
                metadata: null,
              },
            ])
          }
        } catch {
          refetchMessages()
        }
      })

      eventSource.onerror = () => {
        if (eventSourceRef.current === eventSource) {
          eventSource.close()
          eventSourceRef.current = null
          setIsStreaming(false)
          setCurrentRun(null)
          setStreamingContent('')
          resetLiveState()
          refetchMessages()
        }
      }
    },
    [mainThread, pushStep, completeStep, resetLiveState, refetchMessages] // eslint-disable-line react-hooks/exhaustive-deps
  )

  const sendMessage = async () => {
    if (!inputValue.trim() || !mainThread?.id) return

    const messageContent = inputValue.trim()
    setInputValue('')

    if (currentRun && (currentRun.status === 'queued' || currentRun.status === 'running')) {
      if (eventSourceRef.current) {
        eventSourceRef.current.close()
        eventSourceRef.current = null
      }
      if (streamingContent && mainThread) {
        setMessages((prev) => [
          ...prev,
          {
            id: `partial-${Date.now()}`,
            thread_id: mainThread.id,
            role: 'assistant',
            content: streamingContent,
            status: 'partial',
            created_at: new Date().toISOString(),
            metadata: null,
          },
        ])
      }
      setStreamingContent('')
      try {
        await api.runs.cancel(currentRun.id)
      } catch {
        /* ignore */
      }
    }

    const tempMessage: Message = {
      id: `temp-${Date.now()}`,
      thread_id: mainThread.id,
      role: 'user',
      content: messageContent,
      status: 'completed',
      created_at: new Date().toISOString(),
      metadata: null,
    }
    setMessages((prev) => [...prev, tempMessage])
    setStreamingContent('')
    setIsStreaming(true)
    resetLiveState()

    try {
      const response = await fetch(`/api/v1/threads/${mainThread.id}/messages`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-API-Key': getApiKey() },
        body: JSON.stringify({ content: messageContent }),
      })

      if (!response.ok) {
        const errorData = (await response.json().catch(() => ({}))) as { detail?: string }
        throw new Error(errorData.detail || 'Failed to send message')
      }

      const data = (await response.json()) as { run: Run; message: Message }
      setCurrentRun(data.run)
      setMessages((prev) => prev.map((m) => (m.id === tempMessage.id ? data.message : m)))
      connectToRunStream(data.run.id)
    } catch (error) {
      console.error('Error sending message:', error)
      setIsStreaming(false)
      setCurrentRun(null)
      setMessages((prev) => [
        ...prev.filter((m) => m.id !== tempMessage.id),
        {
          id: `error-${Date.now()}`,
          thread_id: mainThread.id,
          role: 'assistant',
          content: `Error: ${(error as Error).message}`,
          status: 'completed',
          created_at: new Date().toISOString(),
          metadata: null,
        },
      ])
    }
  }

  const handleStop = () => {
    if (currentRun) cancelMutation.mutate(currentRun.id)
  }

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      sendMessage()
    }
  }

  const showStopButton = isStreaming && !inputValue.trim()

  if (usersLoading) {
    return (
      <div className="flex h-[calc(100vh-8rem)] items-center justify-center">
        <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
      </div>
    )
  }

  if (!adminUser) {
    return (
      <div className="flex h-[calc(100vh-8rem)] flex-col items-center justify-center space-y-4">
        <Bot className="h-16 w-16 text-muted-foreground opacity-50" />
        <div className="text-center">
          <h2 className="text-xl font-semibold">No Admin User Found</h2>
          <p className="text-muted-foreground">Please complete the onboarding process first.</p>
        </div>
      </div>
    )
  }

  return (
    <div className="flex h-[calc(100vh-8rem)] flex-col space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold">Playground</h1>
          <p className="text-muted-foreground">Test chat as admin</p>
        </div>

        <div className="flex items-center gap-2 rounded-lg border border-border bg-card px-3 py-2">
          <Shield className="h-4 w-4 text-primary" />
          <span className="text-sm font-medium">{adminUser.display_name || adminUser.email}</span>
          <Badge variant="default" className="text-xs">
            Admin
          </Badge>
        </div>
      </div>

      <Card className="flex-1 flex flex-col overflow-hidden">
        <CardHeader className="py-3 border-b">
          <div className="flex items-center justify-between">
            <CardTitle className="text-sm font-medium">Your Chat</CardTitle>
            {mainThread && (
              <Badge variant="outline" className="font-mono text-xs">
                {mainThread.title || 'Main Thread'}
              </Badge>
            )}
          </div>
        </CardHeader>

        <CardContent className="flex-1 overflow-y-auto p-4 space-y-4">
          {messages.length === 0 && !streamingContent ? (
            <div className="flex h-full items-center justify-center text-muted-foreground">
              <p>No messages yet. Start a conversation!</p>
            </div>
          ) : (
            <>
              {messages.map((message) => {
                const runId = message.metadata?.run_id as string | undefined
                const persisted = runId ? messageSteps.get(runId) : undefined

                return (
                  <div key={message.id}>
                    {/* Past assistant messages: ReasoningTicker (not active) */}
                    {message.role === 'assistant' && persisted && persisted.steps.length > 0 && (
                      <div className="flex justify-start mb-1">
                        <div className="max-w-[80%] px-1">
                          <ReasoningTicker steps={persisted.steps} isActive={false} />
                        </div>
                      </div>
                    )}

                    {/* Message bubble */}
                    <div
                      className={`flex ${message.role === 'user' ? 'justify-end' : 'justify-start'}`}
                    >
                      <div
                        className={`max-w-[80%] rounded-lg px-4 py-2 ${
                          message.role === 'user'
                            ? 'bg-primary text-primary-foreground'
                            : 'bg-muted'
                        } ${message.status === 'partial' ? 'opacity-70 border-l-2 border-amber-500' : ''}`}
                      >
                        <div
                          className={`prose prose-sm max-w-none ${message.status === 'partial' ? 'italic' : ''} ${
                            message.role === 'user'
                              ? '[&>*]:text-primary-foreground'
                              : 'dark:prose-invert'
                          }`}
                        >
                          <ReactMarkdown remarkPlugins={[remarkGfm]}>
                            {message.content}
                          </ReactMarkdown>
                        </div>
                        <p
                          className={`mt-1 text-xs ${message.role === 'user' ? 'text-primary-foreground/60' : 'text-muted-foreground'}`}
                        >
                          {new Date(message.created_at).toLocaleTimeString()}
                          {message.status === 'partial' && ' (interrupted)'}
                        </p>
                      </div>
                    </div>
                  </div>
                )
              })}

              {/* Waiting for first event — before any steps arrive */}
              {isStreaming && liveSteps.length === 0 && (
                <div className="flex justify-start">
                  <div className="max-w-[80%] px-1 flex items-center gap-2 text-xs text-muted-foreground/50 py-0.5">
                    <Loader2 className="h-3 w-3 animate-spin shrink-0" />
                    <span>Starting…</span>
                  </div>
                </div>
              )}

              {/* Live ReasoningTicker — only while streaming AND steps exist.
                  isStreaming=false guard prevents stale steps from rendering
                  after finalizeRun clears liveSteps. */}
              {isStreaming && liveSteps.length > 0 && (
                <div className="flex justify-start">
                  <div className="max-w-[80%] px-1">
                    <ReasoningTicker steps={liveSteps} isActive={true} />
                  </div>
                </div>
              )}

              {/* Streaming response bubble */}
              {streamingContent && (
                <div className="flex justify-start">
                  <div className="max-w-[80%] rounded-lg px-4 py-3 bg-muted">
                    <div className="prose prose-sm dark:prose-invert max-w-none">
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>{streamingContent}</ReactMarkdown>
                    </div>
                    {isStreaming && (
                      <Loader2 className="h-3 w-3 animate-spin text-muted-foreground mt-1" />
                    )}
                  </div>
                </div>
              )}

              <div ref={messagesEndRef} />
            </>
          )}
        </CardContent>

        <div className="border-t p-4">
          <div className="flex items-end gap-2">
            <textarea
              ref={textareaRef}
              value={inputValue}
              onChange={(e) => setInputValue(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Type a message... (Enter to send, Shift+Enter for newline)"
              className="flex-1 resize-none rounded-md border border-input bg-background px-3 py-2 text-sm placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring min-h-[40px] max-h-[200px]"
              rows={1}
            />

            {showStopButton ? (
              <Button
                variant="destructive"
                size="icon"
                onClick={handleStop}
                disabled={cancelMutation.isPending}
                title="Stop generation"
              >
                <Square className="h-4 w-4" />
              </Button>
            ) : (
              <Button
                size="icon"
                onClick={sendMessage}
                disabled={!inputValue.trim() || !mainThread}
                title={isStreaming ? 'Send (will cancel current generation)' : 'Send message'}
              >
                <Send className="h-4 w-4" />
              </Button>
            )}
          </div>
        </div>
      </Card>
    </div>
  )
}
