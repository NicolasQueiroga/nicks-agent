import { useState, useEffect } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient, keepPreviousData } from '@tanstack/react-query'
import {
  Plus,
  MoreHorizontal,
  Copy,
  Key,
  Trash2,
  Eye,
  Mail,
  Phone,
  Calendar,
  Clock,
  Globe,
  Hash,
  X,
  ExternalLink,
  Ban,
  CheckCircle,
  Shield,
  ShieldOff,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { ConfirmDialog } from '@/components/ui/dialog'
import { Dropdown, DropdownItem, DropdownSeparator } from '@/components/ui/dropdown'
import { Pagination } from '@/components/ui/pagination'
import { usePagination } from '@/hooks/usePagination'
import { api } from '@/api/client'
import type { User } from '@/types/api'

export function UsersPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [showCreateForm, setShowCreateForm] = useState(false)
  const [newUserKey, setNewUserKey] = useState<string | null>(null)
  const [confirmRegenerate, setConfirmRegenerate] = useState<User | null>(null)
  const [confirmDelete, setConfirmDelete] = useState<User | null>(null)
  const [confirmPromote, setConfirmPromote] = useState<User | null>(null)
  const [confirmDemote, setConfirmDemote] = useState<User | null>(null)
  const queryClient = useQueryClient()

  const { page, limit, offset, setPage, setLimit } = usePagination({ defaultLimit: 20 })

  // Selected user from URL
  const selectedUserId = searchParams.get('user')

  const { data: usersCount } = useQuery({
    queryKey: ['users', 'count'],
    queryFn: api.users.count,
    placeholderData: keepPreviousData,
  })

  const { data: users, isLoading } = useQuery({
    queryKey: ['users', limit, offset],
    queryFn: () => api.users.list({ limit, offset }),
    placeholderData: keepPreviousData,
  })

  // Fetch selected user details
  const { data: selectedUser } = useQuery({
    queryKey: ['user', selectedUserId],
    queryFn: () => api.users.get(selectedUserId!),
    enabled: !!selectedUserId,
  })

  // Fetch threads count for selected user
  const { data: userThreadsCount } = useQuery({
    queryKey: ['threads', 'count', selectedUserId],
    queryFn: () => api.threads.count({ user_id: selectedUserId! }),
    enabled: !!selectedUserId,
  })

  const totalPages = Math.ceil((usersCount?.count || 0) / limit)

  // Reset to page 1 if current page exceeds total pages
  useEffect(() => {
    if (totalPages > 0 && page > totalPages) {
      setPage(totalPages)
    }
  }, [totalPages, page, setPage])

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
      } else {
        next.delete('user')
      }
      return next
    })
  }

  const copyUserLink = (user: User) => {
    const url = new URL(window.location.href)
    url.searchParams.set('user', user.id)
    navigator.clipboard.writeText(url.toString())
  }

  return (
    <div className="space-y-8">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold">Users</h1>
          <p className="text-muted-foreground">
            Manage users and their API keys ({usersCount?.count || 0} total)
          </p>
        </div>
        <Button onClick={() => setShowCreateForm(true)}>
          <Plus className="mr-2 h-4 w-4" />
          Create User
        </Button>
      </div>

      {/* New API Key Display */}
      {newUserKey && (
        <Card className="border-green-500/50 bg-green-500/10">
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
        <Card>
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

      <div className="grid gap-6 lg:grid-cols-3">
        {/* Users Table */}
        <Card className={selectedUser ? 'lg:col-span-2' : 'lg:col-span-3'}>
          <CardContent className="p-0">
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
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
                  {isLoading ? (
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
                        className={`border-b border-border cursor-pointer transition-colors hover:bg-muted/50 ${
                          selectedUserId === user.id ? 'bg-muted/50' : ''
                        }`}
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
                              View Details
                            </DropdownItem>
                            <DropdownItem onClick={() => copyToClipboard(user.id)}>
                              <Copy className="mr-2 h-4 w-4" />
                              Copy ID
                            </DropdownItem>
                            <DropdownItem onClick={() => copyUserLink(user)}>
                              <ExternalLink className="mr-2 h-4 w-4" />
                              Copy Link
                            </DropdownItem>
                            <DropdownSeparator />
                            <DropdownItem onClick={() => setConfirmRegenerate(user)}>
                              <Key className="mr-2 h-4 w-4" />
                              Regenerate Key
                            </DropdownItem>
                            <DropdownSeparator />
                            <DropdownItem
                              variant="destructive"
                              onClick={() => setConfirmDelete(user)}
                            >
                              <Trash2 className="mr-2 h-4 w-4" />
                              Delete User
                            </DropdownItem>
                          </Dropdown>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>

            {/* Pagination */}
            {(totalPages > 0 || (usersCount?.count ?? 0) > 0) && (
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

        {/* User Details Panel */}
        {selectedUser && (
          <Card className="lg:col-span-1 h-fit">
            <CardHeader className="pb-4">
              <div className="flex items-start justify-between">
                <div className="space-y-1">
                  <CardTitle className="text-xl">
                    {selectedUser.display_name || 'Unnamed User'}
                  </CardTitle>
                  <div className="flex flex-wrap gap-1">
                    <Badge variant={selectedUser.is_active ? 'success' : 'secondary'}>
                      {selectedUser.is_active ? 'Active' : 'Inactive'}
                    </Badge>
                    {selectedUser.is_admin && (
                      <Badge variant="default" className="bg-purple-600">
                        Admin
                      </Badge>
                    )}
                  </div>
                </div>
                <Button variant="ghost" size="icon" onClick={() => selectUser(null)}>
                  <X className="h-4 w-4" />
                </Button>
              </div>
            </CardHeader>
            <CardContent className="space-y-6">
              {/* Contact Info */}
              <div className="space-y-3">
                <h4 className="text-sm font-medium text-muted-foreground">Contact</h4>
                <div className="space-y-2">
                  {selectedUser.email && (
                    <div className="flex items-center gap-3 text-sm">
                      <Mail className="h-4 w-4 text-muted-foreground" />
                      <span>{selectedUser.email}</span>
                    </div>
                  )}
                  {selectedUser.phone_number && (
                    <div className="flex items-center gap-3 text-sm">
                      <Phone className="h-4 w-4 text-muted-foreground" />
                      <span>{selectedUser.phone_number}</span>
                    </div>
                  )}
                  {!selectedUser.email && !selectedUser.phone_number && (
                    <p className="text-sm text-muted-foreground">No contact info</p>
                  )}
                </div>
              </div>

              {/* Identifiers */}
              <div className="space-y-3">
                <h4 className="text-sm font-medium text-muted-foreground">Identifiers</h4>
                <div className="space-y-2">
                  <div className="flex items-start gap-3 text-sm">
                    <Hash className="h-4 w-4 mt-0.5 text-muted-foreground shrink-0" />
                    <div className="min-w-0">
                      <p className="text-xs text-muted-foreground">User ID</p>
                      <p className="font-mono text-xs break-all">{selectedUser.id}</p>
                    </div>
                  </div>
                </div>
              </div>

              {/* Timestamps */}
              <div className="space-y-3">
                <h4 className="text-sm font-medium text-muted-foreground">Activity</h4>
                <div className="space-y-2">
                  <div className="flex items-center gap-3 text-sm">
                    <Calendar className="h-4 w-4 text-muted-foreground" />
                    <div>
                      <p className="text-xs text-muted-foreground">Created</p>
                      <p>{new Date(selectedUser.created_at).toLocaleString()}</p>
                    </div>
                  </div>
                  <div className="flex items-center gap-3 text-sm">
                    <Clock className="h-4 w-4 text-muted-foreground" />
                    <div>
                      <p className="text-xs text-muted-foreground">Last Updated</p>
                      <p>{new Date(selectedUser.updated_at).toLocaleString()}</p>
                    </div>
                  </div>
                  {selectedUser.last_seen_at && (
                    <div className="flex items-center gap-3 text-sm">
                      <Eye className="h-4 w-4 text-muted-foreground" />
                      <div>
                        <p className="text-xs text-muted-foreground">Last Seen</p>
                        <p>{new Date(selectedUser.last_seen_at).toLocaleString()}</p>
                      </div>
                    </div>
                  )}
                </div>
              </div>

              {/* Settings */}
              <div className="space-y-3">
                <h4 className="text-sm font-medium text-muted-foreground">Settings</h4>
                <div className="space-y-2">
                  <div className="flex items-center gap-3 text-sm">
                    <Globe className="h-4 w-4 text-muted-foreground" />
                    <div>
                      <p className="text-xs text-muted-foreground">Timezone</p>
                      <p>{selectedUser.timezone || 'UTC'}</p>
                    </div>
                  </div>
                </div>
              </div>

              {/* Stats */}
              <div className="space-y-3">
                <h4 className="text-sm font-medium text-muted-foreground">Stats</h4>
                <div className="grid grid-cols-2 gap-4">
                  <div className="rounded-lg border border-border p-3 text-center">
                    <p className="text-2xl font-bold">{userThreadsCount?.count ?? '-'}</p>
                    <p className="text-xs text-muted-foreground">Threads</p>
                  </div>
                  <Button
                    variant="outline"
                    className="h-auto flex-col py-3"
                    onClick={() => {
                      window.location.href = `/threads?user=${selectedUser.id}`
                    }}
                  >
                    <span className="text-sm">View Threads</span>
                    <ExternalLink className="h-3 w-3 mt-1" />
                  </Button>
                </div>
              </div>

              {/* Actions */}
              <div className="space-y-2 pt-2 border-t border-border">
                {selectedUser.is_active ? (
                  <Button
                    variant="outline"
                    className="w-full justify-start text-amber-500 hover:text-amber-600"
                    onClick={() => deactivateMutation.mutate(selectedUser.id)}
                    disabled={deactivateMutation.isPending}
                  >
                    <Ban className="mr-2 h-4 w-4" />
                    {deactivateMutation.isPending ? 'Deactivating...' : 'Deactivate User'}
                  </Button>
                ) : (
                  <Button
                    variant="outline"
                    className="w-full justify-start text-green-500 hover:text-green-600"
                    onClick={() => activateMutation.mutate(selectedUser.id)}
                    disabled={activateMutation.isPending}
                  >
                    <CheckCircle className="mr-2 h-4 w-4" />
                    {activateMutation.isPending ? 'Activating...' : 'Activate User'}
                  </Button>
                )}
                {selectedUser.is_admin ? (
                  <Button
                    variant="outline"
                    className="w-full justify-start text-amber-500 hover:text-amber-600"
                    onClick={() => setConfirmDemote(selectedUser)}
                  >
                    <ShieldOff className="mr-2 h-4 w-4" />
                    Remove Admin
                  </Button>
                ) : (
                  <Button
                    variant="outline"
                    className="w-full justify-start text-purple-500 hover:text-purple-600"
                    onClick={() => setConfirmPromote(selectedUser)}
                  >
                    <Shield className="mr-2 h-4 w-4" />
                    Make Admin
                  </Button>
                )}
                <Button
                  variant="outline"
                  className="w-full justify-start"
                  onClick={() => setConfirmRegenerate(selectedUser)}
                >
                  <Key className="mr-2 h-4 w-4" />
                  Regenerate API Key
                </Button>
                <Button
                  variant="outline"
                  className="w-full justify-start text-destructive hover:text-destructive"
                  onClick={() => setConfirmDelete(selectedUser)}
                >
                  <Trash2 className="mr-2 h-4 w-4" />
                  Delete User
                </Button>
              </div>
            </CardContent>
          </Card>
        )}
      </div>

      {/* Regenerate Key Confirmation */}
      <ConfirmDialog
        open={!!confirmRegenerate}
        onOpenChange={(open) => !open && setConfirmRegenerate(null)}
        title="Regenerate API Key?"
        description={`This will invalidate the current API key for "${confirmRegenerate?.display_name || confirmRegenerate?.email || 'this user'}". Any applications using the old key will stop working immediately.`}
        confirmText="Regenerate Key"
        variant="destructive"
        onConfirm={() => confirmRegenerate && regenerateMutation.mutate(confirmRegenerate.id)}
        loading={regenerateMutation.isPending}
      />

      {/* Delete User Confirmation */}
      <ConfirmDialog
        open={!!confirmDelete}
        onOpenChange={(open) => !open && setConfirmDelete(null)}
        title="Delete User?"
        description={`This will permanently delete "${confirmDelete?.display_name || confirmDelete?.email || 'this user'}" and ALL their data including threads, messages, and runs. This action cannot be undone.`}
        confirmText="Delete User"
        variant="destructive"
        onConfirm={() => {
          // TODO: Implement delete
          setConfirmDelete(null)
        }}
      />

      {/* Promote to Admin Confirmation */}
      <ConfirmDialog
        open={!!confirmPromote}
        onOpenChange={(open) => !open && setConfirmPromote(null)}
        title="Promote to Admin?"
        description={`This will give "${confirmPromote?.display_name || confirmPromote?.email || 'this user'}" full admin access. They will be able to manage all users, view all data, and modify system settings.`}
        confirmText="Make Admin"
        onConfirm={() => confirmPromote && promoteMutation.mutate(confirmPromote.id)}
        loading={promoteMutation.isPending}
      />

      {/* Demote from Admin Confirmation */}
      <ConfirmDialog
        open={!!confirmDemote}
        onOpenChange={(open) => !open && setConfirmDemote(null)}
        title="Remove Admin Access?"
        description={`This will remove admin privileges from "${confirmDemote?.display_name || confirmDemote?.email || 'this user'}". They will no longer be able to manage other users or access admin features.`}
        confirmText="Remove Admin"
        variant="destructive"
        onConfirm={() => confirmDemote && demoteMutation.mutate(confirmDemote.id)}
        loading={demoteMutation.isPending}
      />
    </div>
  )
}
