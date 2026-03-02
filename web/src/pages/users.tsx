import { useState, useEffect, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient, keepPreviousData } from '@tanstack/react-query'
import {
  Plus,
  MoreHorizontal,
  Copy,
  Check,
  Key,
  Eye,
  Mail,
  Phone,
  Calendar,
  Globe,
  Ban,
  CheckCircle,
  MessageSquare,
  ChevronRight,
  ArrowLeft,
  Link2,
  Users,
  Loader2,
  AlertCircle,
  ChevronUp,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { ConfirmDialog } from '@/components/ui/dialog'
import { Dropdown, DropdownItem, DropdownSeparator } from '@/components/ui/dropdown'
import { Pagination } from '@/components/ui/pagination'
import { ChatMessage } from '@/components/chat-message'
import { usePagination } from '@/hooks/usePagination'
import { api } from '@/api/client'
import { STALE_TIME_30S, STALE_TIME_1M, STALE_TIME_2M, MESSAGES_PER_PAGE } from '@/lib/constants'
import type { User, Thread, Run, Message } from '@/types/api'

export function UsersPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [showCreateForm, setShowCreateForm] = useState(false)
  const [newUserKey, setNewUserKey] = useState<string | null>(null)
  const [confirmRegenerate, setConfirmRegenerate] = useState<User | null>(null)
  const [confirmDelete, setConfirmDelete] = useState<User | null>(null)
  const [confirmPromote, setConfirmPromote] = useState<User | null>(null)
  const [confirmDemote, setConfirmDemote] = useState<User | null>(null)
  const [highlightMessageId, setHighlightMessageId] = useState<string | null>(null)
  const [messagePage, setMessagePage] = useState(1)
  const [loadingOlder, setLoadingOlder] = useState(false)
  const [allMessages, setAllMessages] = useState<Message[]>([])
  const messageRefs = useRef<Map<string, HTMLDivElement>>(new Map())
  const chatContainerRef = useRef<HTMLDivElement>(null)
  const queryClient = useQueryClient()

  const { page, limit, offset, setPage, setLimit } = usePagination({ defaultLimit: 20 })

  // URL state
  const selectedUserId = searchParams.get('user')
  const selectedThreadId = searchParams.get('thread')
  const highlightMessage = searchParams.get('message')

  // Fetch users with error handling
  const { data: usersCount } = useQuery({
    queryKey: ['users', 'count'],
    queryFn: api.users.count,
    placeholderData: keepPreviousData,
    staleTime: STALE_TIME_2M,
  })

  const {
    data: users,
    isLoading: usersLoading,
    error: usersError,
  } = useQuery({
    queryKey: ['users', limit, offset],
    queryFn: () => api.users.list({ limit, offset }),
    placeholderData: keepPreviousData,
    staleTime: STALE_TIME_1M,
  })

  // Fetch selected user
  const { data: selectedUser, error: userError } = useQuery({
    queryKey: ['user', selectedUserId],
    queryFn: () => api.users.get(selectedUserId!),
    enabled: !!selectedUserId,
    staleTime: STALE_TIME_2M,
  })

  // Fetch threads for selected user with pagination
  const {
    data: userThreads,
    isLoading: threadsLoading,
    error: threadsError,
  } = useQuery({
    queryKey: ['threads', 'user', selectedUserId],
    queryFn: () => api.threads.list({ user_id: selectedUserId!, limit: 50 }),
    enabled: !!selectedUserId,
    staleTime: STALE_TIME_1M,
  })

  // Fetch initial messages for selected thread (paginated)
  const {
    data: threadMessages,
    isLoading: messagesLoading,
    error: messagesError,
  } = useQuery({
    queryKey: ['messages', selectedThreadId, messagePage],
    queryFn: () =>
      api.messages.list(
        selectedThreadId!,
        MESSAGES_PER_PAGE,
        (messagePage - 1) * MESSAGES_PER_PAGE
      ),
    enabled: !!selectedThreadId,
    staleTime: STALE_TIME_30S,
  })

  // Sync allMessages with threadMessages
  // Using a ref to track which thread the current allMessages belongs to
  const loadedThreadRef = useRef<string | null>(null)

  useEffect(() => {
    // Thread changed - reset
    if (selectedThreadId !== loadedThreadRef.current) {
      loadedThreadRef.current = selectedThreadId
      setAllMessages([])
      setMessagePage(1)
    }

    // Populate messages when data arrives
    if (threadMessages && selectedThreadId === loadedThreadRef.current) {
      if (messagePage === 1) {
        setAllMessages(threadMessages)
      } else {
        // Prepend older messages
        setAllMessages((prev) => {
          const existingIds = new Set(prev.map((m) => m.id))
          const newMessages = threadMessages.filter((m) => !existingIds.has(m.id))
          if (newMessages.length === 0) return prev
          return [...newMessages, ...prev]
        })
        setLoadingOlder(false)
      }
    }
  }, [threadMessages, messagePage, selectedThreadId])

  // Fetch runs for selected thread (to map to messages)
  const { data: threadRuns, error: runsError } = useQuery({
    queryKey: ['runs', 'thread', selectedThreadId],
    queryFn: () => api.runs.list({ thread_id: selectedThreadId!, limit: 200 }),
    enabled: !!selectedThreadId,
    staleTime: STALE_TIME_30S,
  })

  // Map assistant messages to their runs
  const messageRunMap = new Map<string, Run>()
  if (threadRuns && threadRuns.length > 0 && allMessages.length > 0) {
    const getRunMetadata = (run: Run): Record<string, unknown> | null => {
      return run.metadata
    }

    // STEP 1: Map completed/failed runs using message_id (definitive mapping)
    // These runs store the assistant message ID they produced in metadata.message_id
    threadRuns.forEach((run) => {
      const metadata = getRunMetadata(run)
      const outputMsgId = metadata?.message_id as string | undefined

      if (outputMsgId) {
        const messageExists = allMessages.some((m) => m.id === outputMsgId)
        if (messageExists) {
          messageRunMap.set(outputMsgId, run)
        }
      }
    })

    // STEP 2: Map cancelled/failed runs without message_id using trigger_message_id
    // These runs may have produced partial messages before being cancelled
    // Only map to assistant messages that don't already have a mapping
    threadRuns.forEach((run) => {
      const metadata = getRunMetadata(run)
      const hasMessageId = !!metadata?.message_id

      // Skip runs that already have message_id (handled in step 1)
      if (hasMessageId) return

      // Only process cancelled/failed runs
      if (run.status !== 'cancelled' && run.status !== 'failed') return

      const triggerId = metadata?.trigger_message_id as string | undefined
      if (!triggerId) return

      // Find the trigger message index
      const triggerIndex = allMessages.findIndex((m) => m.id === triggerId)
      if (triggerIndex === -1) return

      // Find the next assistant message after the trigger
      for (let i = triggerIndex + 1; i < allMessages.length; i++) {
        const nextMsg = allMessages[i]
        // Stop if we hit another user message (different conversation turn)
        if (nextMsg.role === 'user') break

        if (nextMsg.role === 'assistant' && !messageRunMap.has(nextMsg.id)) {
          messageRunMap.set(nextMsg.id, run)
          break
        }
      }
    })
  }

  const totalPages = Math.ceil((usersCount?.count || 0) / limit)
  const hasMoreMessages = threadMessages?.length === MESSAGES_PER_PAGE

  // Handle URL-based message highlighting with scroll
  useEffect(() => {
    if (highlightMessage && allMessages.length > 0) {
      // Check if message exists in current messages
      const messageExists = allMessages.some((m) => m.id === highlightMessage)

      if (messageExists) {
        setHighlightMessageId(highlightMessage)

        // Scroll to the message after a short delay to ensure rendering
        setTimeout(() => {
          const messageEl = messageRefs.current.get(highlightMessage)
          if (messageEl) {
            messageEl.scrollIntoView({ behavior: 'smooth', block: 'center' })
          }
        }, 100)

        // Remove highlight after animation
        const timer = setTimeout(() => {
          setHighlightMessageId(null)
          setSearchParams((prev) => {
            const next = new URLSearchParams(prev)
            next.delete('message')
            return next
          })
        }, 3000)

        return () => clearTimeout(timer)
      }
    }
  }, [highlightMessage, allMessages, setSearchParams])

  // Load older messages
  const loadOlderMessages = () => {
    if (!loadingOlder && hasMoreMessages) {
      setLoadingOlder(true)
      setMessagePage((prev) => prev + 1)
    }
  }

  // Mutations
  const createMutation = useMutation({
    mutationFn: api.users.create,
    onSuccess: (data) => {
      setNewUserKey(data.api_key)
      setShowCreateForm(false)
      queryClient.invalidateQueries({ queryKey: ['users'] })
    },
  })

  const regenerateMutation = useMutation({
    mutationFn: api.users.regenerateKey,
    onSuccess: (data) => {
      setNewUserKey(data.api_key)
      setConfirmRegenerate(null)
      queryClient.invalidateQueries({ queryKey: ['users'] })
    },
  })

  const activateMutation = useMutation({
    mutationFn: api.users.activate,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['users'] })
      queryClient.invalidateQueries({ queryKey: ['user', selectedUserId] })
    },
  })

  const deactivateMutation = useMutation({
    mutationFn: api.users.deactivate,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['users'] })
      queryClient.invalidateQueries({ queryKey: ['user', selectedUserId] })
    },
  })

  const promoteMutation = useMutation({
    mutationFn: api.users.promote,
    onSuccess: () => {
      setConfirmPromote(null)
      queryClient.invalidateQueries({ queryKey: ['users'] })
      queryClient.invalidateQueries({ queryKey: ['user', selectedUserId] })
    },
  })

  const demoteMutation = useMutation({
    mutationFn: api.users.demote,
    onSuccess: () => {
      setConfirmDemote(null)
      queryClient.invalidateQueries({ queryKey: ['users'] })
      queryClient.invalidateQueries({ queryKey: ['user', selectedUserId] })
    },
  })

  // Handlers
  const handleCreateUser = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const formData = new FormData(e.currentTarget)
    createMutation.mutate({
      email: (formData.get('email') as string) || undefined,
      phone_number: (formData.get('phone_number') as string) || undefined,
      display_name: (formData.get('display_name') as string) || undefined,
    })
  }

  const [copiedId, setCopiedId] = useState<string | null>(null)
  const copyToClipboard = (text: string, id?: string) => {
    navigator.clipboard.writeText(text)
    setCopiedId(id || text)
    setTimeout(() => setCopiedId(null), 2000)
  }

  const selectUser = (user: User | null) => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev)
      if (user) {
        next.set('user', user.id)
        next.delete('thread')
        next.delete('message')
      } else {
        next.delete('user')
        next.delete('thread')
        next.delete('message')
      }
      return next
    })
  }

  const selectThread = (thread: Thread | null) => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev)
      if (thread) {
        next.set('thread', thread.id)
        next.delete('message')
      } else {
        next.delete('thread')
        next.delete('message')
      }
      return next
    })
    setMessagePage(1)
    setAllMessages([])
  }

  const copyLink = (params: Record<string, string>, id?: string) => {
    const url = new URL(window.location.href)
    Object.entries(params).forEach(([key, value]) => {
      url.searchParams.set(key, value)
    })
    navigator.clipboard.writeText(url.toString())
    setCopiedId(id || 'link')
    setTimeout(() => setCopiedId(null), 2000)
  }

  // Get selected thread
  const selectedThread = userThreads?.find((t) => t.id === selectedThreadId)

  // Build breadcrumb
  const breadcrumb: { label: string; onClick?: () => void }[] = [
    { label: 'Users', onClick: () => selectUser(null) },
  ]
  if (selectedUser) {
    breadcrumb.push({
      label: selectedUser.display_name || selectedUser.email || 'User',
      onClick: () => selectThread(null),
    })
  }
  if (selectedThread) {
    breadcrumb.push({
      label: selectedThread.title || 'Main Thread',
    })
  }

  // Error display helper
  const hasError = usersError || userError || threadsError || messagesError || runsError

  return (
    <div className="h-full flex flex-col">
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div>
          {/* Breadcrumb */}
          <div className="flex items-center gap-2 text-sm text-muted-foreground mb-1">
            {breadcrumb.map((crumb, index) => (
              <div key={index} className="flex items-center gap-2">
                {index > 0 && <ChevronRight className="h-4 w-4" />}
                {crumb.onClick ? (
                  <button
                    onClick={crumb.onClick}
                    className="hover:text-foreground transition-colors"
                  >
                    {crumb.label}
                  </button>
                ) : (
                  <span className="text-foreground">{crumb.label}</span>
                )}
              </div>
            ))}
          </div>
          <h1 className="text-3xl font-bold flex items-center gap-2">
            <Users className="h-8 w-8" />
            {selectedThread
              ? selectedThread.title || 'Main Thread'
              : selectedUser
                ? selectedUser.display_name || 'User'
                : 'Users'}
          </h1>
          <p className="text-muted-foreground">
            {selectedThread
              ? `${allMessages.length} messages loaded`
              : selectedUser
                ? `${userThreads?.length || 0} threads`
                : `${usersCount?.count || 0} users`}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {selectedUserId && (
            <Button variant="outline" size="sm" onClick={() => selectUser(null)}>
              <ArrowLeft className="h-4 w-4 mr-2" />
              Back
            </Button>
          )}
          {!selectedUserId && (
            <Button onClick={() => setShowCreateForm(true)}>
              <Plus className="mr-2 h-4 w-4" />
              Create User
            </Button>
          )}
        </div>
      </div>

      {/* Error Display */}
      {hasError && (
        <Card className="mb-6 border-red-500/50 bg-red-500/10">
          <CardContent className="pt-6">
            <div className="flex items-center gap-2 text-red-500">
              <AlertCircle className="h-5 w-5" />
              <span>Error loading data. Please try refreshing the page.</span>
              <Button
                variant="outline"
                size="sm"
                onClick={() => window.location.reload()}
                className="ml-auto"
              >
                Refresh
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {/* New API Key Display */}
      {newUserKey && (
        <Card className="border-green-500/50 bg-green-500/10 mb-6">
          <CardContent className="pt-6">
            <div className="flex items-center justify-between gap-4">
              <div className="min-w-0 flex-1">
                <p className="font-medium text-green-400">New API Key Created</p>
                <p className="text-sm text-muted-foreground">
                  Copy this key now. It won't be shown again.
                </p>
                <code className="mt-2 block overflow-x-auto rounded bg-background p-2 text-sm">
                  {newUserKey}
                </code>
              </div>
              <div className="flex shrink-0 gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => copyToClipboard(newUserKey, 'newKey')}
                >
                  {copiedId === 'newKey' ? (
                    <Check className="mr-2 h-4 w-4 text-green-500" />
                  ) : (
                    <Copy className="mr-2 h-4 w-4" />
                  )}
                  {copiedId === 'newKey' ? 'Copied!' : 'Copy'}
                </Button>
                <Button variant="ghost" size="sm" onClick={() => setNewUserKey(null)}>
                  Dismiss
                </Button>
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Create User Form */}
      {showCreateForm && (
        <Card className="mb-6">
          <CardHeader>
            <CardTitle>Create New User</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleCreateUser} className="space-y-4">
              <div className="grid gap-4 md:grid-cols-3">
                <Input name="email" type="email" placeholder="Email" />
                <Input name="phone_number" placeholder="Phone (+5511...)" />
                <Input name="display_name" placeholder="Display Name" />
              </div>
              <div className="flex gap-2">
                <Button type="submit" disabled={createMutation.isPending}>
                  {createMutation.isPending ? 'Creating...' : 'Create'}
                </Button>
                <Button type="button" variant="outline" onClick={() => setShowCreateForm(false)}>
                  Cancel
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      {/* Main Content */}
      <div className="flex-1 overflow-hidden">
        {/* Level 1: User List */}
        {!selectedUserId && (
          <Card className="h-full">
            <CardContent className="p-0 h-full overflow-auto">
              <table className="w-full">
                <thead className="sticky top-0 bg-card z-10">
                  <tr className="border-b border-border">
                    <th className="px-6 py-3 text-left text-sm font-medium text-muted-foreground">
                      User
                    </th>
                    <th className="px-6 py-3 text-left text-sm font-medium text-muted-foreground">
                      Contact
                    </th>
                    <th className="px-6 py-3 text-left text-sm font-medium text-muted-foreground">
                      Status
                    </th>
                    <th className="px-6 py-3 text-left text-sm font-medium text-muted-foreground">
                      Created
                    </th>
                    <th className="px-6 py-3 text-right text-sm font-medium text-muted-foreground">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {usersLoading ? (
                    <tr>
                      <td colSpan={5} className="px-6 py-8 text-center text-muted-foreground">
                        <Loader2 className="h-6 w-6 animate-spin mx-auto mb-2" />
                        Loading users...
                      </td>
                    </tr>
                  ) : usersError ? (
                    <tr>
                      <td colSpan={5} className="px-6 py-8 text-center text-red-500">
                        <AlertCircle className="h-6 w-6 mx-auto mb-2" />
                        Failed to load users. Please refresh.
                      </td>
                    </tr>
                  ) : users?.length === 0 ? (
                    <tr>
                      <td colSpan={5} className="px-6 py-8 text-center text-muted-foreground">
                        No users found. Create one to get started.
                      </td>
                    </tr>
                  ) : (
                    users?.map((user: User) => (
                      <tr
                        key={user.id}
                        onClick={() => selectUser(user)}
                        className="border-b border-border cursor-pointer transition-colors hover:bg-muted/50"
                      >
                        <td className="px-6 py-4">
                          <div>
                            <p className="font-medium">{user.display_name || 'Unnamed User'}</p>
                            <p className="font-mono text-sm text-muted-foreground">
                              {user.id.slice(0, 8)}...
                            </p>
                          </div>
                        </td>
                        <td className="px-6 py-4">
                          <p className="text-sm">{user.email || user.phone_number || '-'}</p>
                        </td>
                        <td className="px-6 py-4">
                          <div className="flex flex-wrap gap-1">
                            <Badge variant={user.is_active ? 'success' : 'secondary'}>
                              {user.is_active ? 'Active' : 'Inactive'}
                            </Badge>
                            {user.is_admin && (
                              <Badge variant="default" className="bg-purple-600">
                                Admin
                              </Badge>
                            )}
                          </div>
                        </td>
                        <td className="px-6 py-4 text-sm text-muted-foreground">
                          {new Date(user.created_at).toLocaleDateString()}
                        </td>
                        <td className="px-6 py-4 text-right" onClick={(e) => e.stopPropagation()}>
                          <Dropdown
                            trigger={
                              <Button variant="ghost" size="icon">
                                <MoreHorizontal className="h-4 w-4" />
                              </Button>
                            }
                          >
                            <DropdownItem onClick={() => selectUser(user)}>
                              <Eye className="mr-2 h-4 w-4" />
                              View Threads
                            </DropdownItem>
                            <DropdownItem onClick={() => copyToClipboard(user.id, `id-${user.id}`)}>
                              {copiedId === `id-${user.id}` ? (
                                <Check className="mr-2 h-4 w-4 text-green-500" />
                              ) : (
                                <Copy className="mr-2 h-4 w-4" />
                              )}
                              {copiedId === `id-${user.id}` ? 'Copied!' : 'Copy ID'}
                            </DropdownItem>
                            <DropdownItem
                              onClick={() => copyLink({ user: user.id }, `link-${user.id}`)}
                            >
                              {copiedId === `link-${user.id}` ? (
                                <Check className="mr-2 h-4 w-4 text-green-500" />
                              ) : (
                                <Link2 className="mr-2 h-4 w-4" />
                              )}
                              {copiedId === `link-${user.id}` ? 'Copied!' : 'Copy Link'}
                            </DropdownItem>
                            <DropdownSeparator />
                            <DropdownItem onClick={() => setConfirmRegenerate(user)}>
                              <Key className="mr-2 h-4 w-4" />
                              Regenerate Key
                            </DropdownItem>
                          </Dropdown>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
              {totalPages > 1 && (
                <div className="border-t border-border p-4">
                  <Pagination
                    page={page}
                    totalPages={totalPages}
                    totalItems={usersCount?.count ?? 0}
                    limit={limit}
                    onPageChange={setPage}
                    onLimitChange={setLimit}
                  />
                </div>
              )}
            </CardContent>
          </Card>
        )}

        {/* Level 2: User's Threads */}
        {selectedUserId && !selectedThreadId && (
          <div className="grid gap-6 lg:grid-cols-3 h-full">
            {/* Threads List */}
            <Card className="lg:col-span-2 h-full overflow-hidden">
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <MessageSquare className="h-5 w-5" />
                  Threads
                </CardTitle>
              </CardHeader>
              <CardContent className="p-0 overflow-auto" style={{ maxHeight: 'calc(100% - 80px)' }}>
                {threadsLoading ? (
                  <div className="px-6 py-8 text-center text-muted-foreground">
                    <Loader2 className="h-6 w-6 animate-spin mx-auto mb-2" />
                    Loading threads...
                  </div>
                ) : threadsError ? (
                  <div className="px-6 py-8 text-center text-red-500">
                    <AlertCircle className="h-6 w-6 mx-auto mb-2" />
                    Failed to load threads.
                  </div>
                ) : userThreads?.length === 0 ? (
                  <div className="px-6 py-8 text-center text-muted-foreground">
                    No threads found for this user.
                  </div>
                ) : (
                  <div className="divide-y divide-border">
                    {userThreads?.map((thread) => (
                      <button
                        key={thread.id}
                        onClick={() => selectThread(thread)}
                        className="w-full px-6 py-4 text-left hover:bg-muted/50 transition-colors flex items-center justify-between group"
                      >
                        <div>
                          <div className="flex items-center gap-2">
                            <p className="font-medium">{thread.title || 'Main Thread'}</p>
                            {thread.is_main && (
                              <Badge variant="outline" className="text-xs">
                                Main
                              </Badge>
                            )}
                          </div>
                          <p className="text-sm text-muted-foreground">
                            Updated {new Date(thread.updated_at).toLocaleDateString()}
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          <Button
                            variant="ghost"
                            size="sm"
                            className="opacity-0 group-hover:opacity-100"
                            onClick={(e) => {
                              e.stopPropagation()
                              copyLink({ user: selectedUserId, thread: thread.id })
                            }}
                          >
                            <Link2 className="h-4 w-4" />
                          </Button>
                          <ChevronRight className="h-4 w-4 text-muted-foreground" />
                        </div>
                      </button>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>

            {/* User Info Panel */}
            <Card className="h-fit">
              <CardHeader>
                <div className="flex items-start justify-between">
                  <div className="space-y-1">
                    <CardTitle className="text-xl">
                      {selectedUser?.display_name || 'Unnamed User'}
                    </CardTitle>
                    <div className="flex flex-wrap gap-1">
                      <Badge variant={selectedUser?.is_active ? 'success' : 'secondary'}>
                        {selectedUser?.is_active ? 'Active' : 'Inactive'}
                      </Badge>
                      {selectedUser?.is_admin && (
                        <Badge variant="default" className="bg-purple-600">
                          Admin
                        </Badge>
                      )}
                    </div>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                {selectedUser?.email && (
                  <div className="flex items-center gap-3 text-sm">
                    <Mail className="h-4 w-4 text-muted-foreground" />
                    <span>{selectedUser.email}</span>
                  </div>
                )}
                {selectedUser?.phone_number && (
                  <div className="flex items-center gap-3 text-sm">
                    <Phone className="h-4 w-4 text-muted-foreground" />
                    <span>{selectedUser.phone_number}</span>
                  </div>
                )}
                <div className="flex items-center gap-3 text-sm">
                  <Globe className="h-4 w-4 text-muted-foreground" />
                  <span>{selectedUser?.timezone || 'UTC'}</span>
                </div>
                <div className="flex items-center gap-3 text-sm">
                  <Calendar className="h-4 w-4 text-muted-foreground" />
                  <span>
                    Created {new Date(selectedUser?.created_at || '').toLocaleDateString()}
                  </span>
                </div>

                {/* Actions */}
                <div className="space-y-2 pt-4 border-t border-border">
                  <Button
                    variant="outline"
                    size="sm"
                    className="w-full justify-start"
                    onClick={() => setConfirmRegenerate(selectedUser!)}
                  >
                    <Key className="mr-2 h-4 w-4" />
                    Regenerate API Key
                  </Button>
                  {selectedUser?.is_active ? (
                    <Button
                      variant="outline"
                      size="sm"
                      className="w-full justify-start text-amber-500"
                      onClick={() => deactivateMutation.mutate(selectedUser.id)}
                    >
                      <Ban className="mr-2 h-4 w-4" />
                      Deactivate
                    </Button>
                  ) : (
                    <Button
                      variant="outline"
                      size="sm"
                      className="w-full justify-start text-green-500"
                      onClick={() => activateMutation.mutate(selectedUser!.id)}
                    >
                      <CheckCircle className="mr-2 h-4 w-4" />
                      Activate
                    </Button>
                  )}
                </div>
              </CardContent>
            </Card>
          </div>
        )}

        {/* Level 3: Chat View */}
        {selectedUserId && selectedThreadId && (
          <Card className="h-full overflow-hidden flex flex-col">
            {/* Chat Header */}
            <div className="flex-shrink-0 px-4 py-3 border-b border-border bg-muted/30">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => selectThread(null)}
                    className="h-8 w-8 p-0"
                  >
                    <ArrowLeft className="h-4 w-4" />
                  </Button>
                  <div>
                    <div className="flex items-center gap-2">
                      <h2 className="font-semibold">{selectedThread?.title || 'Main Thread'}</h2>
                      {selectedThread?.is_main && (
                        <Badge variant="secondary" className="text-xs">
                          Main
                        </Badge>
                      )}
                    </div>
                    <p className="text-xs text-muted-foreground">
                      {allMessages.length} messages · {threadRuns?.length || 0} runs
                    </p>
                  </div>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    copyLink({ user: selectedUserId, thread: selectedThreadId }, 'threadLink')
                  }
                >
                  {copiedId === 'threadLink' ? (
                    <Check className="h-4 w-4 mr-2 text-green-500" />
                  ) : (
                    <Link2 className="h-4 w-4 mr-2" />
                  )}
                  {copiedId === 'threadLink' ? 'Copied!' : 'Copy Link'}
                </Button>
              </div>
            </div>

            {/* Chat Messages */}
            <div
              ref={chatContainerRef}
              className="flex-1 overflow-auto p-6 bg-gradient-to-b from-background to-muted/20"
            >
              {messagesLoading ? (
                <div className="flex flex-col items-center justify-center h-full text-muted-foreground gap-3">
                  <Loader2 className="h-8 w-8 animate-spin" />
                  <p>Loading conversation...</p>
                </div>
              ) : messagesError ? (
                <div className="flex flex-col items-center justify-center h-full text-red-500 gap-3">
                  <AlertCircle className="h-12 w-12 opacity-50" />
                  <p>Failed to load messages</p>
                </div>
              ) : allMessages.length === 0 && threadMessages?.length === 0 ? (
                <div className="flex flex-col items-center justify-center h-full text-muted-foreground gap-3">
                  <MessageSquare className="h-12 w-12 opacity-20" />
                  <p>No messages in this thread yet.</p>
                </div>
              ) : (
                <div className="space-y-8 max-w-4xl mx-auto">
                  {/* Load More Button */}
                  {hasMoreMessages && (
                    <div className="flex justify-center">
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={loadOlderMessages}
                        disabled={loadingOlder}
                      >
                        {loadingOlder ? (
                          <>
                            <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                            Loading...
                          </>
                        ) : (
                          <>
                            <ChevronUp className="h-4 w-4 mr-2" />
                            Load older messages
                          </>
                        )}
                      </Button>
                    </div>
                  )}

                  {allMessages.map((message) => (
                    <div
                      key={message.id}
                      ref={(el) => {
                        if (el) messageRefs.current.set(message.id, el)
                      }}
                      className="group"
                    >
                      <ChatMessage
                        message={message}
                        run={messageRunMap.get(message.id)}
                        isHighlighted={highlightMessageId === message.id}
                        onCopyLink={() =>
                          copyLink({
                            user: selectedUserId,
                            thread: selectedThreadId,
                            message: message.id,
                          })
                        }
                      />
                    </div>
                  ))}
                </div>
              )}
            </div>
          </Card>
        )}
      </div>

      {/* Dialogs */}
      <ConfirmDialog
        open={!!confirmRegenerate}
        onOpenChange={(open) => !open && setConfirmRegenerate(null)}
        title="Regenerate API Key?"
        description={`This will invalidate the current API key for "${
          confirmRegenerate?.display_name || confirmRegenerate?.email || 'this user'
        }". Any applications using the old key will stop working immediately.`}
        confirmText="Regenerate Key"
        variant="destructive"
        onConfirm={() => confirmRegenerate && regenerateMutation.mutate(confirmRegenerate.id)}
        loading={regenerateMutation.isPending}
      />

      <ConfirmDialog
        open={!!confirmDelete}
        onOpenChange={(open) => !open && setConfirmDelete(null)}
        title="Delete User?"
        description={`This will permanently delete "${
          confirmDelete?.display_name || confirmDelete?.email || 'this user'
        }" and ALL their data including threads, messages, and runs. This action cannot be undone.`}
        confirmText="Delete User"
        variant="destructive"
        onConfirm={() => setConfirmDelete(null)}
      />

      <ConfirmDialog
        open={!!confirmPromote}
        onOpenChange={(open) => !open && setConfirmPromote(null)}
        title="Promote to Admin?"
        description={`This will give "${
          confirmPromote?.display_name || confirmPromote?.email || 'this user'
        }" full admin access.`}
        confirmText="Make Admin"
        onConfirm={() => confirmPromote && promoteMutation.mutate(confirmPromote.id)}
        loading={promoteMutation.isPending}
      />

      <ConfirmDialog
        open={!!confirmDemote}
        onOpenChange={(open) => !open && setConfirmDemote(null)}
        title="Remove Admin Access?"
        description={`This will remove admin privileges from "${
          confirmDemote?.display_name || confirmDemote?.email || 'this user'
        }".`}
        confirmText="Remove Admin"
        variant="destructive"
        onConfirm={() => confirmDemote && demoteMutation.mutate(confirmDemote.id)}
        loading={demoteMutation.isPending}
      />
    </div>
  )
}
