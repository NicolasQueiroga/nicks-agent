import { useState, useRef, useEffect } from 'react'
import { useQuery, useMutation } from '@tanstack/react-query'
import { Send, Square, Loader2, Bot, Shield } from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { ThinkingBubble } from '@/components/thinking-bubble'
import { AgentSteps } from '@/components/agent-trace'
import {
  type LiveToolStep,
  formatDurationMs,
  buildToolStepsFromEvents,
  extractThinkingSummary,
} from '@/lib/thinking-utils'
import { api } from '@/api/client'
import type { Message, Run, RunEvent } from '@/types/api'

/** Persisted steps for a completed run (survives message finalization) */
interface PersistedRunSteps {
  toolSteps: LiveToolStep[]
  thinkingSummary?: string
  thinkingDurationMs?: number
}

export function PlaygroundPage() {
  const [inputValue, setInputValue] = useState('')
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [currentRun, setCurrentRun] = useState<Run | null>(null)
  const [streamingContent, setStreamingContent] = useState('')
  const [isStreaming, setIsStreaming] = useState(false)

  // --- Live streaming state ---
  const [thinkingActive, setThinkingActive] = useState(false) // top-level spinner
  const [isResponding, setIsResponding] = useState(false) // "Composing response..."
  const [liveSteps, setLiveSteps] = useState<LiveToolStep[]>([]) // per-tool cards
  const [liveThinking, setLiveThinking] = useState<{
    summary: string
    durationMs?: number
    done: boolean
  } | null>(null)

  // --- Persisted state (survives finalization) ---
  const [messageSteps, setMessageSteps] = useState<Map<string, PersistedRunSteps>>(new Map())

  const messagesEndRef = useRef<HTMLDivElement>(null)
  const eventSourceRef = useRef<EventSource | null>(null)

  // Fetch users and find the admin user (current logged-in user)
  const { data: users, isLoading: usersLoading } = useQuery({
    queryKey: ['users', 'all'],
    queryFn: api.users.listAll,
  })

  // Get the admin user
  const adminUser = users?.find((u) => u.is_admin && u.is_active)

  // Fetch admin user's main thread
  const { data: threads } = useQuery({
    queryKey: ['threads', adminUser?.id],
    queryFn: () => api.threads.list({ user_id: adminUser!.id, limit: 1 }),
    enabled: !!adminUser?.id,
  })

  const mainThread = threads?.find((t) => t.is_main) || threads?.[0]

  // Fetch messages when thread changes
  const { data: threadMessages, refetch: refetchMessages } = useQuery({
    queryKey: ['messages', mainThread?.id],
    queryFn: () => api.messages.list(mainThread!.id, 100),
    enabled: !!mainThread?.id,
  })

  // Update messages when thread messages load
  useEffect(() => {
    if (threadMessages) {
      setMessages(threadMessages)
    }
  }, [threadMessages])

  // Load persisted steps from DB for messages with run_id metadata
  useEffect(() => {
    const loadSteps = async () => {
      for (const msg of messages) {
        if (msg.role !== 'assistant') continue
        const runId = msg.metadata?.run_id as string | undefined
        if (!runId || messageSteps.has(runId)) continue
        try {
          const details = await api.runs.details(runId)
          if (details?.events?.length) {
            const toolSteps = buildToolStepsFromEvents(details.events)
            // Extract thinking info from run.thinking events
            const thinkingEvents = details.events.filter((e: RunEvent) => e.type === 'run.thinking')
            const persisted: PersistedRunSteps = { toolSteps }
            if (thinkingEvents.length > 0) {
              // Use the last thinking event that has no tools (pure reasoning)
              const pureThinking = thinkingEvents.find(
                (e: RunEvent) => (e.data?.summary as string) === 'Thinking'
              )
              if (pureThinking) {
                persisted.thinkingSummary = (pureThinking.data?.summary as string) || 'Thinking'
                persisted.thinkingDurationMs = pureThinking.data?.duration_ms as number | undefined
              }
            }
            if (toolSteps.length > 0 || persisted.thinkingSummary) {
              setMessageSteps((prev) => new Map(prev).set(runId, persisted))
            }
          }
        } catch {
          // Run details not available — skip silently
        }
      }
    }
    loadSteps()
  }, [messages]) // eslint-disable-line react-hooks/exhaustive-deps

  // Scroll to bottom when messages change
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, streamingContent, liveSteps, thinkingActive])

  // Auto-resize textarea
  useEffect(() => {
    const textarea = textareaRef.current
    if (textarea) {
      textarea.style.height = 'auto'
      textarea.style.height = `${Math.min(textarea.scrollHeight, 200)}px`
    }
  }, [inputValue])

  // Cleanup event source on unmount
  useEffect(() => {
    return () => {
      if (eventSourceRef.current) {
        eventSourceRef.current.close()
      }
    }
  }, [])

  // Reconnect to an active run on page load
  useEffect(() => {
    if (!mainThread?.id || isStreaming) return
    let cancelled = false

    const reconnect = async () => {
      try {
        const runs = await api.runs.list({
          thread_id: mainThread.id,
          status: 'running',
          limit: 1,
        })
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

  // Cancel run mutation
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

  const resetLiveState = () => {
    setThinkingActive(false)
    setIsResponding(false)
    setLiveSteps([])
    setLiveThinking(null)
  }

  // ------------------------------------------------------------------
  // Shared SSE connection
  // ------------------------------------------------------------------
  const connectToRunStream = (runId: string) => {
    if (eventSourceRef.current) {
      eventSourceRef.current.close()
    }

    const eventSource = new EventSource(
      `/api/v1/runs/${runId}/events?api_key=${encodeURIComponent(getApiKey())}`
    )
    eventSourceRef.current = eventSource

    let fullContent = ''

    // Thinking started — show spinner
    eventSource.addEventListener('run.thinking_started', () => {
      setThinkingActive(true)
    })

    // Thinking completed — update chip (for reasoning models without tools)
    eventSource.addEventListener('run.thinking', (event) => {
      try {
        const parsed = JSON.parse(event.data) as {
          summary: string
          duration_ms?: number
        }
        setThinkingActive(false)
        setLiveThinking({
          summary: parsed.summary || 'Thinking',
          durationMs: parsed.duration_ms,
          done: true,
        })
      } catch (err) {
        console.error('Error parsing run.thinking event:', err)
      }
    })

    // Tool started — add card
    eventSource.addEventListener('tool.started', (event) => {
      try {
        const parsed = JSON.parse(event.data) as {
          name: string
          arguments: string
          tool_call_id: string
        }
        setThinkingActive(false) // tool card replaces spinner
        setLiveSteps((prev) => [
          ...prev,
          {
            toolCallId: parsed.tool_call_id,
            name: parsed.name,
            args: (() => {
              try {
                return JSON.parse(parsed.arguments) as Record<string, unknown>
              } catch {
                return {}
              }
            })(),
            status: 'running',
            startTime: Date.now(),
          },
        ])
      } catch (err) {
        console.error('Error parsing tool.started event:', err)
      }
    })

    // Tool finished — update card
    eventSource.addEventListener('tool.finished', (event) => {
      try {
        const parsed = JSON.parse(event.data) as {
          name: string
          tool_call_id: string
          result: Record<string, unknown>
          duration_ms?: number
        }
        setLiveSteps((prev) =>
          prev.map((step) =>
            step.toolCallId === parsed.tool_call_id
              ? {
                  ...step,
                  result: parsed.result,
                  status: parsed.result?.status === 'error' ? 'done_error' : 'done_ok',
                  durationMs: parsed.duration_ms,
                  endTime: Date.now(),
                }
              : step
          )
        )
      } catch (err) {
        console.error('Error parsing tool.finished event:', err)
      }
    })

    // Run responding — close spinner, show "Composing response..."
    eventSource.addEventListener('run.responding', () => {
      setThinkingActive(false)
      setIsResponding(true)
    })

    // Content tokens
    eventSource.addEventListener('assistant.token', (event) => {
      try {
        const eventData = JSON.parse(event.data)
        const token = eventData.token || ''
        fullContent += token
        setStreamingContent(fullContent)
        setIsResponding(false) // first token closes "Composing..."
      } catch (err) {
        console.error('Error parsing token event:', err)
      }
    })

    // Helper: save state + finalize
    const finalizeRun = () => {
      eventSource.close()
      eventSourceRef.current = null

      // Persist live steps for this run
      setLiveSteps((prev) => {
        const completedSteps = prev.filter((s) => s.status !== 'running')
        if (completedSteps.length > 0) {
          setMessageSteps((m) => {
            const persisted: PersistedRunSteps = { toolSteps: completedSteps }
            return new Map(m).set(runId, persisted)
          })
        }
        return []
      })
      setLiveThinking((prev) => {
        if (prev?.done) {
          setMessageSteps((m) => {
            const existing = m.get(runId)
            const updated: PersistedRunSteps = {
              toolSteps: existing?.toolSteps ?? [],
              thinkingSummary: prev.summary,
              thinkingDurationMs: prev.durationMs,
            }
            return new Map(m).set(runId, updated)
          })
        }
        return null
      })
    }

    // Completion events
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
      setIsResponding(false)
      setTimeout(() => refetchMessages(), 500)
    })

    eventSource.addEventListener('run.completed', () => {
      finalizeRun()
      if (fullContent && mainThread) {
        setMessages((prev) => {
          const hasTemp = prev.some((m) => m.id.startsWith('completed-'))
          if (hasTemp) return prev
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
      setIsResponding(false)
      setTimeout(() => refetchMessages(), 500)
    })

    // Error events
    eventSource.addEventListener('run.failed', (event) => {
      eventSource.close()
      eventSourceRef.current = null
      setIsStreaming(false)
      setCurrentRun(null)
      setStreamingContent('')
      resetLiveState()
      try {
        const eventData = JSON.parse(event.data)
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
        console.error('Error parsing error event:', err)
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
        const eventData = JSON.parse((event as MessageEvent).data || '{}')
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
  }

  // Send message and handle streaming
  const sendMessage = async () => {
    if (!inputValue.trim() || !mainThread?.id) return

    const messageContent = inputValue.trim()
    setInputValue('')

    // Cancel ongoing run if any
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
        // Ignore cancel errors
      }
    }

    // Add user message immediately (optimistic update)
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
        headers: {
          'Content-Type': 'application/json',
          'X-API-Key': getApiKey(),
        },
        body: JSON.stringify({ content: messageContent }),
      })

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({}))
        throw new Error(errorData.detail || 'Failed to send message')
      }

      const data = await response.json()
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
    if (currentRun) {
      cancelMutation.mutate(currentRun.id)
    }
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

        {/* Messages area */}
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
                    {/* Persisted thinking + tool steps above assistant messages */}
                    {message.role === 'assistant' && persisted && (
                      <div className="flex justify-start mb-1">
                        <div className="max-w-[80%] space-y-1 px-1">
                          {persisted.thinkingSummary && (
                            <ThinkingBubble
                              summary={persisted.thinkingSummary}
                              isDone={true}
                              durationLabel={formatDurationMs(persisted.thinkingDurationMs)}
                            />
                          )}
                          {persisted.toolSteps.length > 0 && (
                            <AgentSteps steps={persisted.toolSteps} collapsed />
                          )}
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

              {/* Live thinking bubble — reasoning model thinking (before any tool or response) */}
              {liveThinking?.done && (
                <div className="flex justify-start">
                  <div className="max-w-[80%] space-y-1 px-1">
                    <ThinkingBubble
                      summary={liveThinking.summary}
                      isDone={true}
                      durationLabel={formatDurationMs(liveThinking.durationMs)}
                    />
                  </div>
                </div>
              )}

              {/* Top-level thinking spinner — before first tool card */}
              {thinkingActive && (
                <div className="flex justify-start">
                  <div className="max-w-[80%] px-1">
                    <ThinkingBubble summary="Reasoning..." isDone={false} />
                  </div>
                </div>
              )}

              {/* Individual tool step cards */}
              {liveSteps.length > 0 && (
                <div className="flex justify-start">
                  <div className="max-w-[80%] px-1">
                    <AgentSteps steps={liveSteps} />
                  </div>
                </div>
              )}

              {/* "Composing response..." indicator */}
              {isResponding && !streamingContent && (
                <div className="flex justify-start">
                  <div className="max-w-[80%] px-1 text-xs text-muted-foreground/60 flex items-center gap-1.5">
                    <Loader2 className="h-3 w-3 animate-spin" />
                    <span>Composing response...</span>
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

              {/* Initial spinner — waiting for very first event */}
              {isStreaming &&
                !thinkingActive &&
                !liveThinking &&
                liveSteps.length === 0 &&
                !isResponding &&
                !streamingContent && (
                  <div className="flex justify-start">
                    <div className="rounded-lg px-4 py-2 bg-muted">
                      <Loader2 className="h-4 w-4 animate-spin" />
                    </div>
                  </div>
                )}

              <div ref={messagesEndRef} />
            </>
          )}
        </CardContent>

        {/* Input area */}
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
