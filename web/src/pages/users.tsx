import { useState, useEffect, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient, keepPreviousData } from '@tanstack/react-query'
import {
  Plus,
  MoreHorizontal,
  Copy,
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
import type { User, Thread, Run } from '@/types/api'

export function UsersPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [showCreateForm, setShowCreateForm] = useState(false)
  const [newUserKey, setNewUserKey] = useState<string | null>(null)
  const [confirmRegenerate, setConfirmRegenerate] = useState<User | null>(null)
  const [confirmDelete, setConfirmDelete] = useState<User | null>(null)
  const [confirmPromote, setConfirmPromote] = useState<User | null>(null)
  const [confirmDemote, setConfirmDemote] = useState<User | null>(null)
  const [highlightMessageId, setHighlightMessageId] = useState<string | null>(null)
  const messageRefs = useRef<Map<string, HTMLDivElement>>(new Map())
  const queryClient = useQueryClient()

  const { page, limit, offset, setPage, setLimit } = usePagination({ defaultLimit: 20 })

  // URL state
  const selectedUserId = searchParams.get('user')
  const selectedThreadId = searchParams.get('thread')
  const highlightMessage = searchParams.get('message')

  // Fetch users
  const { data: usersCount } = useQuery({
    queryKey: ['users', 'count'],
    queryFn: api.users.count,
    placeholderData: keepPreviousData,
  })

  const { data: users, isLoading: usersLoading } = useQuery({
    queryKey: ['users', limit, offset],
    queryFn: () => api.users.list({ limit, offset }),
    placeholderData: keepPreviousData,
  })

  // Fetch selected user
  const { data: selectedUser } = useQuery({
    queryKey: ['user', selectedUserId],
    queryFn: () => api.users.get(selectedUserId!),
    enabled: !!selectedUserId,
  })

  // Fetch threads for selected user
  const { data: userThreads, isLoading: threadsLoading } = useQuery({
    queryKey: ['threads', 'user', selectedUserId],
    queryFn: () => api.threads.list({ user_id: selectedUserId!, limit: 50 }),
    enabled: !!selectedUserId,
  })

  // Fetch messages for selected thread
  const { data: threadMessages, isLoading: messagesLoading } = useQuery({
    queryKey: ['messages', selectedThreadId],
    queryFn: () => api.messages.list(selectedThreadId!, 100, 0),
    enabled: !!selectedThreadId,
  })

  // Fetch runs for selected thread (to map to messages)
  const { data: threadRuns } = useQuery({
    queryKey: ['runs', 'thread', selectedThreadId],
    queryFn: () => api.runs.list({ thread_id: selectedThreadId!, limit: 100 }),
    enabled: !!selectedThreadId,
  })

  // Map assistant messages to their runs
  // Method 1: Assistant message has run_id in its metadata
  // Method 2: Run has trigger_message_id pointing to the preceding user message
  const messageRunMap = new Map<string, Run>()
  if (threadRuns && threadMessages) {
    // Create a map of run_id -> run for quick lookup
    const runById = new Map(threadRuns.map((run) => [run.id, run]))
    
    // First pass: Check if assistant messages have run_id in metadata
    threadMessages.forEach((msg) => {
      if (msg.role === 'assistant' && msg.metadata?.run_id) {
        const run = runById.get(msg.metadata.run_id as string)
        if (run) {
          messageRunMap.set(msg.id, run)
        }
      }
    })
    
    // Second pass: For runs with trigger_message_id, find the following assistant message
    threadRuns.forEach((run) => {
      const triggerId = run.metadata?.trigger_message_id as string | undefined
      if (triggerId) {
        const triggerIndex = threadMessages.findIndex((m) => m.id === triggerId)
        if (triggerIndex !== -1) {
          // Find the next assistant message after the trigger
          for (let i = triggerIndex + 1; i < threadMessages.length; i++) {
            const nextMsg = threadMessages[i]
            if (nextMsg.role === 'assistant' && !messageRunMap.has(nextMsg.id)) {
              messageRunMap.set(nextMsg.id, run)
              break
            }
          }
        }
      }
    })
  }

  const totalPages = Math.ceil((usersCount?.count || 0) / limit)

  // Handle URL-based message highlighting
  useEffect(() => {
    if (highlightMessage && threadMessages) {
      setHighlightMessageId(highlightMessage)
      const timer = setTimeout(() => {
        setHighlightMessageId(null)
        // Remove from URL
        setSearchParams((prev) => {
          const next = new URLSearchParams(prev)
          next.delete('message')
          return next
        })
      }, 2000)
      return () => clearTimeout(timer)
    }
  }, [highlightMessage, threadMessages, setSearchParams])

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

  const copyToClipboard = (text: string) => {
    navigator.clipboard.writeText(text)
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
  }

  const copyLink = (params: Record<string, string>) => {
    const url = new URL(window.location.href)
    Object.entries(params).forEach(([key, value]) => {
      url.searchParams.set(key, value)
    })
    navigator.clipboard.writeText(url.toString())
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
              ? `${threadMessages?.length || 0} messages`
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
                <Button variant="outline" size="sm" onClick={() => copyToClipboard(newUserKey)}>
                  <Copy className="mr-2 h-4 w-4" />
                  Copy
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
                        Loading users...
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
                            <DropdownItem onClick={() => copyToClipboard(user.id)}>
                              <Copy className="mr-2 h-4 w-4" />
                              Copy ID
                            </DropdownItem>
                            <DropdownItem onClick={() => copyLink({ user: user.id })}>
                              <Link2 className="mr-2 h-4 w-4" />
                              Copy Link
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
                    Loading threads...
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
                            <p className="font-medium">
                              {thread.title || 'Main Thread'}
                            </p>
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
                  <span>Created {new Date(selectedUser?.created_at || '').toLocaleDateString()}</span>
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
                      <h2 className="font-semibold">
                        {selectedThread?.title || 'Main Thread'}
                      </h2>
                      {selectedThread?.is_main && (
                        <Badge variant="secondary" className="text-xs">
                          Main
                        </Badge>
                      )}
                    </div>
                    <p className="text-xs text-muted-foreground">
                      {threadMessages?.length || 0} messages · 
                      {threadRuns?.length || 0} runs
                    </p>
                  </div>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    copyLink({ user: selectedUserId, thread: selectedThreadId })
                  }
                >
                  <Link2 className="h-4 w-4 mr-2" />
                  Copy Link
                </Button>
              </div>
            </div>

            {/* Chat Messages */}
            <div className="flex-1 overflow-auto p-6 bg-gradient-to-b from-background to-muted/20">
              {messagesLoading ? (
                <div className="flex flex-col items-center justify-center h-full text-muted-foreground gap-3">
                  <Loader2 className="h-8 w-8 animate-spin" />
                  <p>Loading conversation...</p>
                </div>
              ) : threadMessages?.length === 0 ? (
                <div className="flex flex-col items-center justify-center h-full text-muted-foreground gap-3">
                  <MessageSquare className="h-12 w-12 opacity-20" />
                  <p>No messages in this thread yet.</p>
                </div>
              ) : (
                <div className="space-y-8 max-w-4xl mx-auto">
                  {threadMessages?.map((message) => (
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
