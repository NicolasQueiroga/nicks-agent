import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { MessageSquare, ChevronRight } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { api } from '@/api/client'
import type { Message } from '@/types/api'

export function ThreadsPage() {
  const [selectedThread, setSelectedThread] = useState<string | null>(null)
  const [searchQuery, setSearchQuery] = useState('')

  const { data: users } = useQuery({
    queryKey: ['users'],
    queryFn: api.users.list,
  })

  const { data: messages } = useQuery({
    queryKey: ['messages', selectedThread],
    queryFn: () => (selectedThread ? api.messages.list(selectedThread) : null),
    enabled: !!selectedThread,
  })

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold">Threads</h1>
        <p className="text-muted-foreground">
          Browse and search conversation threads
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        {/* Thread List */}
        <div className="lg:col-span-1 space-y-4">
          <Input
            placeholder="Search threads..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
          
          <div className="space-y-2">
            {users?.map((user) => (
              <Card
                key={user.id}
                className={`cursor-pointer transition-colors hover:bg-secondary/50 ${
                  selectedThread === user.id ? 'ring-1 ring-primary' : ''
                }`}
                onClick={() => setSelectedThread(user.id)}
              >
                <CardContent className="p-4">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-3">
                      <div className="flex h-10 w-10 items-center justify-center rounded-full bg-secondary">
                        <MessageSquare className="h-5 w-5" />
                      </div>
                      <div>
                        <p className="font-medium">
                          {user.display_name || 'User'}
                        </p>
                        <p className="text-sm text-muted-foreground">
                          {user.email || user.phone_number || user.id.slice(0, 8)}
                        </p>
                      </div>
                    </div>
                    <ChevronRight className="h-5 w-5 text-muted-foreground" />
                  </div>
                </CardContent>
              </Card>
            ))}

            {(!users || users.length === 0) && (
              <p className="text-center text-muted-foreground py-8">
                No threads found
              </p>
            )}
          </div>
        </div>

        {/* Messages View */}
        <Card className="lg:col-span-2">
          <CardContent className="p-6">
            {selectedThread ? (
              <div className="space-y-4">
                <div className="border-b border-border pb-4">
                  <h2 className="font-semibold">Conversation</h2>
                  <p className="text-sm text-muted-foreground">
                    Thread ID: {selectedThread}
                  </p>
                </div>

                <div className="space-y-4 max-h-[500px] overflow-y-auto">
                  {messages?.map((message: Message) => (
                    <div
                      key={message.id}
                      className={`flex ${
                        message.role === 'user' ? 'justify-end' : 'justify-start'
                      }`}
                    >
                      <div
                        className={`max-w-[80%] rounded-lg px-4 py-2 ${
                          message.role === 'user'
                            ? 'bg-primary text-primary-foreground'
                            : 'bg-secondary'
                        }`}
                      >
                        <div className="flex items-center gap-2 mb-1">
                          <Badge variant="outline" className="text-xs">
                            {message.role}
                          </Badge>
                          <span className="text-xs opacity-70">
                            {new Date(message.created_at).toLocaleTimeString()}
                          </span>
                        </div>
                        <p className="text-sm whitespace-pre-wrap">
                          {message.content}
                        </p>
                      </div>
                    </div>
                  ))}

                  {(!messages || messages.length === 0) && (
                    <p className="text-center text-muted-foreground py-8">
                      No messages in this thread
                    </p>
                  )}
                </div>
              </div>
            ) : (
              <div className="flex h-[400px] items-center justify-center text-muted-foreground">
                Select a thread to view messages
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
