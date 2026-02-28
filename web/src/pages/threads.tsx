import { useEffect, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, keepPreviousData } from '@tanstack/react-query'
import { MessageSquare, ChevronRight, User as UserIcon, Star, Link2 } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { Pagination } from '@/components/ui/pagination'
import { api } from '@/api/client'
import type { User, Thread, Message } from '@/types/api'

export function ThreadsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const messageRefs = useRef<Map<string, HTMLDivElement>>(new Map())

  // URL state
  const selectedUserId = searchParams.get('user')
  const selectedThreadId = searchParams.get('thread')
  const highlightMessageId = searchParams.get('message')
  const searchQuery = searchParams.get('q') || ''
  const messagesPage = parseInt(searchParams.get('mpage') || '1', 10)
  const messagesLimit = 20

  // Fetch all users (small list, no pagination needed here)
  const { data: users, isLoading: usersLoading } = useQuery({
    queryKey: ['users', 'all'],
    queryFn: api.users.listAll,
  })

  const selectedUser = users?.find((u) => u.id === selectedUserId) || null

  // Fetch threads count for selected user
  const { data: threadsCount } = useQuery({
    queryKey: ['threads', 'count', selectedUserId],
    queryFn: () => api.threads.count({ user_id: selectedUserId || undefined }),
    enabled: !!selectedUserId,
    placeholderData: keepPreviousData,
  })

  // Fetch threads for selected user
  const { data: threads, isLoading: threadsLoading } = useQuery({
    queryKey: ['threads', selectedUserId],
    queryFn: () => api.threads.list({ user_id: selectedUserId || undefined, limit: 50 }),
    enabled: !!selectedUserId,
    placeholderData: keepPreviousData,
  })

  const selectedThread = threads?.find((t) => t.id === selectedThreadId) || null

  // Fetch messages for selected thread
  const { data: messages, isLoading: messagesLoading } = useQuery({
    queryKey: ['messages', selectedThreadId, messagesPage],
    queryFn: () =>
      api.messages.list(selectedThreadId!, messagesLimit, (messagesPage - 1) * messagesLimit),
    enabled: !!selectedThreadId,
    placeholderData: keepPreviousData,
  })

  // Reset to page 1 if we're on an invalid page (no messages but page > 1)
  useEffect(() => {
    if (messages && messages.length === 0 && messagesPage > 1 && !messagesLoading) {
      setSearchParams((prev) => {
        const next = new URLSearchParams(prev)
        next.delete('mpage')
        return next
      })
    }
  }, [messages, messagesPage, messagesLoading, setSearchParams])

  // Filter users by search
  const filteredUsers = users?.filter(
    (user) =>
      !searchQuery ||
      user.display_name?.toLowerCase().includes(searchQuery.toLowerCase()) ||
      user.email?.toLowerCase().includes(searchQuery.toLowerCase()) ||
      user.phone_number?.includes(searchQuery) ||
      user.id.includes(searchQuery)
  )

  // Scroll to and highlight message if specified in URL
  useEffect(() => {
    if (highlightMessageId && messages) {
      const messageEl = messageRefs.current.get(highlightMessageId)
      if (messageEl) {
        messageEl.scrollIntoView({ behavior: 'smooth', block: 'center' })
        messageEl.classList.add('ring-2', 'ring-primary', 'ring-offset-2')
        setTimeout(() => {
          messageEl.classList.remove('ring-2', 'ring-primary', 'ring-offset-2')
        }, 3000)
      }
    }
  }, [highlightMessageId, messages])

  const setUrlParam = (key: string, value: string | null) => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev)
      if (value === null) {
        next.delete(key)
      } else {
        next.set(key, value)
      }
      return next
    })
  }

  const selectUser = (user: User) => {
    setSearchParams({ user: user.id })
  }

  const selectThread = (thread: Thread) => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev)
      next.set('thread', thread.id)
      next.delete('message')
      next.delete('mpage')
      return next
    })
  }

  const copyMessageLink = (message: Message) => {
    const url = new URL(window.location.href)
    url.searchParams.set('user', selectedUserId!)
    url.searchParams.set('thread', selectedThreadId!)
    url.searchParams.set('message', message.id)
    navigator.clipboard.writeText(url.toString())
  }

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold">Threads</h1>
        <p className="text-muted-foreground">Browse conversations by user</p>
      </div>

      <div className="grid gap-6 lg:grid-cols-4">
        {/* Users List */}
        <Card className="lg:col-span-1">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm font-medium">Users ({users?.length || 0})</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <Input
              placeholder="Search users..."
              value={searchQuery}
              onChange={(e) => setUrlParam('q', e.target.value || null)}
              className="h-8"
            />

            <div className="max-h-[500px] space-y-1 overflow-y-auto">
              {usersLoading ? (
                <p className="py-4 text-center text-sm text-muted-foreground">Loading...</p>
              ) : filteredUsers?.length === 0 ? (
                <p className="py-4 text-center text-sm text-muted-foreground">No users found</p>
              ) : (
                filteredUsers?.map((user) => (
                  <button
                    key={user.id}
                    onClick={() => selectUser(user)}
                    className={`flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm transition-colors hover:bg-muted ${
                      selectedUserId === user.id ? 'bg-muted' : ''
                    } ${!user.is_active ? 'opacity-60' : ''}`}
                  >
                    <UserIcon
                      className={`h-4 w-4 shrink-0 ${user.is_active ? 'text-muted-foreground' : 'text-amber-500'}`}
                    />
                    <span className="truncate flex-1">
                      {user.display_name || user.email || user.id.slice(0, 8)}
                    </span>
                    {!user.is_active && (
                      <span className="text-[10px] px-1 py-0.5 rounded bg-amber-500/20 text-amber-500 shrink-0">
                        inactive
                      </span>
                    )}
                  </button>
                ))
              )}
            </div>
          </CardContent>
        </Card>

        {/* Threads List */}
        <Card className="lg:col-span-1">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm font-medium">
              {selectedUser
                ? `Threads (${threadsCount?.count || threads?.length || 0})`
                : 'Select a user'}
            </CardTitle>
          </CardHeader>
          <CardContent>
            {!selectedUser ? (
              <p className="py-4 text-center text-sm text-muted-foreground">
                Select a user to view threads
              </p>
            ) : threadsLoading ? (
              <p className="py-4 text-center text-sm text-muted-foreground">Loading...</p>
            ) : threads?.length === 0 ? (
              <p className="py-4 text-center text-sm text-muted-foreground">No threads found</p>
            ) : (
              <div className="max-h-[500px] space-y-1 overflow-y-auto">
                {threads?.map((thread) => (
                  <button
                    key={thread.id}
                    onClick={() => selectThread(thread)}
                    className={`flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm transition-colors hover:bg-muted ${
                      selectedThreadId === thread.id ? 'bg-muted' : ''
                    }`}
                  >
                    <MessageSquare className="h-4 w-4 shrink-0 text-muted-foreground" />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1">
                        {thread.is_main && (
                          <Star className="h-3 w-3 fill-yellow-500 text-yellow-500" />
                        )}
                        <span className="truncate">
                          {thread.title || (thread.is_main ? 'Main Thread' : 'Untitled')}
                        </span>
                      </div>
                      <p className="truncate text-xs text-muted-foreground">
                        {new Date(thread.updated_at).toLocaleDateString()}
                      </p>
                    </div>
                    <ChevronRight className="h-4 w-4 shrink-0 text-muted-foreground" />
                  </button>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        {/* Messages View */}
        <Card className="lg:col-span-2">
          <CardHeader className="pb-3">
            <div className="flex items-center justify-between">
              <CardTitle className="text-sm font-medium">
                {selectedThread
                  ? selectedThread.title || (selectedThread.is_main ? 'Main Thread' : 'Messages')
                  : 'Select a thread'}
              </CardTitle>
              {selectedThread && (
                <Badge variant="outline" className="font-mono text-xs">
                  {selectedThread.id.slice(0, 8)}...
                </Badge>
              )}
            </div>
          </CardHeader>
          <CardContent>
            {!selectedThread ? (
              <div className="flex h-[400px] items-center justify-center text-muted-foreground">
                Select a thread to view messages
              </div>
            ) : messagesLoading ? (
              <div className="flex h-[400px] items-center justify-center text-muted-foreground">
                Loading messages...
              </div>
            ) : messages?.length === 0 ? (
              <div className="flex h-[400px] items-center justify-center text-muted-foreground">
                No messages in this thread
              </div>
            ) : (
              <div className="space-y-4">
                <div className="max-h-[450px] space-y-4 overflow-y-auto">
                  {messages?.map((message: Message) => (
                    <div
                      key={message.id}
                      ref={(el) => {
                        if (el) messageRefs.current.set(message.id, el)
                      }}
                      className={`group flex transition-all duration-300 ${
                        message.role === 'user' ? 'justify-end' : 'justify-start'
                      }`}
                    >
                      <div
                        className={`relative max-w-[85%] rounded-lg px-4 py-2 ${
                          message.role === 'user'
                            ? 'bg-primary text-primary-foreground'
                            : 'bg-muted'
                        }`}
                      >
                        <div className="mb-1 flex items-center gap-2">
                          <Badge
                            variant={message.role === 'user' ? 'secondary' : 'outline'}
                            className="text-xs"
                          >
                            {message.role}
                          </Badge>
                          <span className="text-xs opacity-70">
                            {new Date(message.created_at).toLocaleTimeString()}
                          </span>
                          <Button
                            variant="ghost"
                            size="icon"
                            className="h-5 w-5 opacity-0 group-hover:opacity-100 transition-opacity"
                            onClick={() => copyMessageLink(message)}
                            title="Copy link to message"
                          >
                            <Link2 className="h-3 w-3" />
                          </Button>
                        </div>
                        <p className="whitespace-pre-wrap text-sm">{message.content}</p>
                        <p className="mt-1 font-mono text-xs opacity-50">
                          {message.id.slice(0, 8)}
                        </p>
                      </div>
                    </div>
                  ))}
                </div>

                {/* Messages Pagination */}
                {messages && messages.length > 0 && (
                  <div className="border-t border-border pt-4">
                    <Pagination
                      page={messagesPage}
                      // If we got a full page, assume there's at least one more page
                      // If we got fewer, we're on the last page
                      totalPages={
                        messages.length >= messagesLimit
                          ? messagesPage + 1
                          : Math.max(messagesPage, 1)
                      }
                      limit={messagesLimit}
                      onPageChange={(p) => setUrlParam('mpage', p === 1 ? null : String(p))}
                    />
                  </div>
                )}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
