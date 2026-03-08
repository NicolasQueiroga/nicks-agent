import { useState, useRef, useEffect } from 'react'
import { useQuery, useMutation } from '@tanstack/react-query'
import { Send, Square, Loader2, Bot, Shield } from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { ThinkingBubble } from '@/components/thinking-bubble'
import {
  type ThinkingTrace,
  extractThinkingSummary,
  formatThinkingDuration,
} from '@/lib/thinking-utils'
import { api } from '@/api/client'
import type { Message, Run } from '@/types/api'

export function PlaygroundPage() {
  const [inputValue, setInputValue] = useState('')
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [currentRun, setCurrentRun] = useState<Run | null>(null)
  const [streamingContent, setStreamingContent] = useState('')
  const [isStreaming, setIsStreaming] = useState(false)
  const [thinkingTraces, setThinkingTraces] = useState<ThinkingTrace[]>([])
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

  // Scroll to bottom when messages change
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, streamingContent])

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

  // Cancel run mutation
  const cancelMutation = useMutation({
    mutationFn: api.runs.cancel,
    onSuccess: () => {
      if (eventSourceRef.current) {
        eventSourceRef.current.close()
        eventSourceRef.current = null
      }
      // Optimistically show partial message immediately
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
      setThinkingTraces([])
      // Refetch after a delay to get the real message from backend
      setTimeout(() => refetchMessages(), 500)
    },
  })

  const getApiKey = () => import.meta.env.VITE_API_KEY || localStorage.getItem('apiKey') || ''

  // Send message and handle streaming
  const sendMessage = async () => {
    if (!inputValue.trim() || !mainThread?.id) return

    const messageContent = inputValue.trim()

    // Clear input immediately for better UX
    setInputValue('')

    // If there's an ongoing run, cancel it first (backend saves partial content)
    if (currentRun && (currentRun.status === 'queued' || currentRun.status === 'running')) {
      if (eventSourceRef.current) {
        eventSourceRef.current.close()
        eventSourceRef.current = null
      }
      // Optimistically show partial message immediately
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
    setThinkingTraces([])

    try {
      // Create the message via API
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

      // Update user message with real data
      setMessages((prev) => prev.map((m) => (m.id === tempMessage.id ? data.message : m)))

      // Connect to SSE stream for the run
      const eventSource = new EventSource(
        `/api/v1/runs/${data.run.id}/events?api_key=${encodeURIComponent(getApiKey())}`
      )
      eventSourceRef.current = eventSource

      let fullContent = ''

      // Listen for thinking step summaries (sentence-level, not per-token)
      eventSource.addEventListener('run.thinking_step', (event) => {
        try {
          const { summary } = JSON.parse(event.data) as { summary: string }
          setThinkingTraces((prev) => {
            const last = prev[prev.length - 1]
            if (!last || last.done) {
              // Start a new trace slot on first step
              return [
                ...prev,
                {
                  index: prev.length,
                  content: summary,
                  done: false,
                  expanded: false,
                  startTime: Date.now(),
                },
              ]
            }
            // Update the current trace's display text with the latest step
            return [...prev.slice(0, -1), { ...last, content: summary }]
          })
        } catch (err) {
          console.error('Error parsing thinking_step event:', err)
        }
      })

      // Listen for thinking completion (durable — mark done, collapse)
      eventSource.addEventListener('run.thinking', (event) => {
        try {
          const { content, index } = JSON.parse(event.data) as { content: string; index: number }
          setThinkingTraces((prev) => {
            const updated = [...prev]
            if (updated[index]) {
              updated[index] = {
                ...updated[index],
                content: updated[index].content, // Keep the last step summary as display text
                trace: content, // Full trace available on expand
                done: true,
                expanded: false,
                endTime: Date.now(),
              }
            } else {
              // Safety: run.thinking arrived without prior thinking_step events
              updated[index] = {
                index,
                content: extractThinkingSummary(content),
                trace: content,
                done: true,
                expanded: false,
                startTime: Date.now(),
                endTime: Date.now(),
              }
            }
            return updated
          })
        } catch (err) {
          console.error('Error parsing thinking event:', err)
        }
      })

      // Listen for content tokens
      eventSource.addEventListener('assistant.token', (event) => {
        try {
          const eventData = JSON.parse(event.data)
          const token = eventData.token || ''
          fullContent += token
          setStreamingContent(fullContent)
        } catch (err) {
          console.error('Error parsing token event:', err)
        }
      })

      // Listen for completion events
      eventSource.addEventListener('assistant.completed', () => {
        eventSource.close()
        eventSourceRef.current = null
        // Optimistically show completed message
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
              metadata: null,
            },
          ])
        }
        setIsStreaming(false)
        setCurrentRun(null)
        setStreamingContent('')
        // NOTE: thinkingTraces intentionally NOT cleared — traces persist above the completed message
        // Refetch to sync with real data
        setTimeout(() => refetchMessages(), 500)
      })

      eventSource.addEventListener('run.completed', () => {
        eventSource.close()
        eventSourceRef.current = null
        // Optimistically show completed message if not already shown
        if (fullContent && mainThread) {
          setMessages((prev) => {
            // Check if we already added this message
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
                metadata: null,
              },
            ]
          })
        }
        setIsStreaming(false)
        setCurrentRun(null)
        setStreamingContent('')
        // NOTE: thinkingTraces intentionally NOT cleared — traces persist above the completed message
        // Refetch to sync with real data
        setTimeout(() => refetchMessages(), 500)
      })

      // Listen for error events
      eventSource.addEventListener('run.failed', (event) => {
        eventSource.close()
        eventSourceRef.current = null
        setIsStreaming(false)
        setCurrentRun(null)
        setStreamingContent('')
        setThinkingTraces([])
        try {
          const eventData = JSON.parse(event.data)
          const errorMsg = eventData.error || 'Unknown error'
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
        setThinkingTraces([])
        try {
          const eventData = JSON.parse((event as MessageEvent).data || '{}')
          const errorMsg = eventData.error || 'Connection error'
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
        } catch {
          // Connection closed, just refetch
          refetchMessages()
        }
      })

      // Generic error handler (connection issues)
      eventSource.onerror = () => {
        // Only handle if still streaming (not already closed)
        if (eventSourceRef.current === eventSource) {
          eventSource.close()
          eventSourceRef.current = null
          setIsStreaming(false)
          setCurrentRun(null)
          setStreamingContent('')
          setThinkingTraces([])
          refetchMessages()
        }
      }
    } catch (error) {
      console.error('Error sending message:', error)
      setIsStreaming(false)
      setCurrentRun(null)
      // Remove the temp message and show error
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

  // Show stop button when streaming AND input is empty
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

        {/* Admin indicator */}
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
              {messages.map((message) => (
                <div
                  key={message.id}
                  className={`flex ${message.role === 'user' ? 'justify-end' : 'justify-start'}`}
                >
                  <div
                    className={`max-w-[80%] rounded-lg px-4 py-2 ${
                      message.role === 'user' ? 'bg-primary text-primary-foreground' : 'bg-muted'
                    } ${message.status === 'partial' ? 'opacity-70 border-l-2 border-amber-500' : ''}`}
                  >
                    <div
                      className={`prose prose-sm max-w-none ${message.status === 'partial' ? 'italic' : ''} ${
                        message.role === 'user'
                          ? '[&>*]:text-primary-foreground'
                          : 'dark:prose-invert'
                      }`}
                    >
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
                    </div>
                    <p
                      className={`mt-1 text-xs ${message.role === 'user' ? 'text-primary-foreground/60' : 'text-muted-foreground'}`}
                    >
                      {new Date(message.created_at).toLocaleTimeString()}
                      {message.status === 'partial' && ' (interrupted)'}
                    </p>
                  </div>
                </div>
              ))}

              {/* Thinking traces — above the response bubble */}
              {thinkingTraces.length > 0 && (
                <div className="flex justify-start">
                  <div className="max-w-[80%] space-y-1 px-1">
                    {thinkingTraces.map((trace) => (
                      <ThinkingBubble
                        key={trace.index}
                        summary={
                          trace.done
                            ? extractThinkingSummary(trace.trace ?? trace.content)
                            : trace.content
                        }
                        trace={trace.trace}
                        isDone={trace.done}
                        durationLabel={formatThinkingDuration(trace.startTime, trace.endTime)}
                        expanded={trace.expanded}
                        onToggle={() =>
                          setThinkingTraces((prev) =>
                            prev.map((t) =>
                              t.index === trace.index ? { ...t, expanded: !t.expanded } : t
                            )
                          )
                        }
                      />
                    ))}
                  </div>
                </div>
              )}

              {/* Response bubble */}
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

              {/* Initial spinner — waiting for very first token */}
              {isStreaming && thinkingTraces.length === 0 && !streamingContent && (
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
