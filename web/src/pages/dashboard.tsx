import { useQuery } from '@tanstack/react-query'
import { Users, MessageSquare, Activity, CheckCircle } from 'lucide-react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { api } from '@/api/client'

export function DashboardPage() {
  const { data: health } = useQuery({
    queryKey: ['health'],
    queryFn: api.health.check,
    refetchInterval: 30000, // Refresh every 30s
  })

  const { data: usersCount } = useQuery({
    queryKey: ['users', 'count'],
    queryFn: api.users.count,
  })

  const stats = [
    {
      name: 'Total Users',
      value: usersCount?.count ?? 0,
      icon: Users,
      change: '+2 this week',
    },
    {
      name: 'Active Threads',
      value: '-',
      icon: MessageSquare,
      change: 'Coming soon',
    },
    {
      name: 'Runs Today',
      value: '-',
      icon: Activity,
      change: 'Coming soon',
    },
    {
      name: 'Success Rate',
      value: '-',
      icon: CheckCircle,
      change: 'Coming soon',
    },
  ]

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold">Dashboard</h1>
        <p className="text-muted-foreground">
          Overview of your Nick's API instance
        </p>
      </div>

      {/* Health Status */}
      <Card>
        <CardHeader>
          <CardTitle className="text-lg">System Health</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="flex flex-wrap gap-4">
            <div className="flex items-center gap-2">
              <span className="text-sm text-muted-foreground">Status:</span>
              <Badge variant={health?.status === 'healthy' ? 'success' : 'destructive'}>
                {health?.status ?? 'loading'}
              </Badge>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-sm text-muted-foreground">Database:</span>
              <Badge variant={health?.database === 'connected' ? 'success' : 'destructive'}>
                {health?.database ?? 'loading'}
              </Badge>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-sm text-muted-foreground">Redis:</span>
              <Badge variant={health?.redis === 'connected' ? 'success' : 'destructive'}>
                {health?.redis ?? 'loading'}
              </Badge>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-sm text-muted-foreground">LLM:</span>
              <Badge variant={health?.llm?.status === 'ok' ? 'success' : 'secondary'}>
                {health?.llm?.provider ?? 'loading'}
              </Badge>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Stats Grid */}
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        {stats.map((stat) => (
          <Card key={stat.name}>
            <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
              <CardTitle className="text-sm font-medium">{stat.name}</CardTitle>
              <stat.icon className="h-4 w-4 text-muted-foreground" />
            </CardHeader>
            <CardContent>
              <div className="text-2xl font-bold">{stat.value}</div>
              <p className="text-xs text-muted-foreground">{stat.change}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Recent Activity */}
      <Card>
        <CardHeader>
          <CardTitle className="text-lg">Recent Activity</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-muted-foreground">
            Activity feed coming soon...
          </p>
        </CardContent>
      </Card>
    </div>
  )
}
