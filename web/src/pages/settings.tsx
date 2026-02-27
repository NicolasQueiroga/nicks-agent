import { useQuery } from '@tanstack/react-query'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { api } from '@/api/client'

export function SettingsPage() {
  const { data: health } = useQuery({
    queryKey: ['health'],
    queryFn: api.health.check,
  })

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold">Settings</h1>
        <p className="text-muted-foreground">
          System configuration and information
        </p>
      </div>

      {/* System Info */}
      <Card>
        <CardHeader>
          <CardTitle>System Information</CardTitle>
          <CardDescription>
            Current configuration and status
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 md:grid-cols-2">
            <div>
              <p className="text-sm text-muted-foreground">Environment</p>
              <Badge variant="outline">{health?.environment ?? '-'}</Badge>
            </div>
            <div>
              <p className="text-sm text-muted-foreground">Status</p>
              <Badge variant={health?.status === 'healthy' ? 'success' : 'destructive'}>
                {health?.status ?? '-'}
              </Badge>
            </div>
            <div>
              <p className="text-sm text-muted-foreground">Database</p>
              <Badge variant={health?.database === 'connected' ? 'success' : 'destructive'}>
                {health?.database ?? '-'}
              </Badge>
            </div>
            <div>
              <p className="text-sm text-muted-foreground">Redis</p>
              <Badge variant={health?.redis === 'connected' ? 'success' : 'destructive'}>
                {health?.redis ?? '-'}
              </Badge>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* LLM Config */}
      <Card>
        <CardHeader>
          <CardTitle>LLM Configuration</CardTitle>
          <CardDescription>
            Language model provider settings
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 md:grid-cols-2">
            <div>
              <p className="text-sm text-muted-foreground">Active Provider</p>
              <p className="font-medium">{health?.llm?.provider ?? '-'}</p>
            </div>
            <div>
              <p className="text-sm text-muted-foreground">Configured Provider</p>
              <p className="font-medium">{health?.llm?.configured ?? '-'}</p>
            </div>
            <div>
              <p className="text-sm text-muted-foreground">Status</p>
              <Badge variant={health?.llm?.status === 'ok' ? 'success' : 'secondary'}>
                {health?.llm?.status ?? '-'}
              </Badge>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* API Info */}
      <Card>
        <CardHeader>
          <CardTitle>API Information</CardTitle>
          <CardDescription>
            Endpoints and documentation
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-2">
            <div className="flex items-center justify-between rounded-lg border border-border p-3">
              <div>
                <p className="font-medium">API Documentation</p>
                <p className="text-sm text-muted-foreground">OpenAPI / Swagger UI</p>
              </div>
              <a
                href="/api/docs"
                target="_blank"
                rel="noopener noreferrer"
                className="text-sm text-primary hover:underline"
              >
                /docs
              </a>
            </div>
            <div className="flex items-center justify-between rounded-lg border border-border p-3">
              <div>
                <p className="font-medium">Health Check</p>
                <p className="text-sm text-muted-foreground">System status endpoint</p>
              </div>
              <a
                href="/api/health"
                target="_blank"
                rel="noopener noreferrer"
                className="text-sm text-primary hover:underline"
              >
                /health
              </a>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Coming Soon */}
      <Card>
        <CardHeader>
          <CardTitle>Coming Soon</CardTitle>
          <CardDescription>
            Features in development
          </CardDescription>
        </CardHeader>
        <CardContent>
          <ul className="list-disc list-inside space-y-1 text-sm text-muted-foreground">
            <li>Rate limiting configuration</li>
            <li>Cache management</li>
            <li>Webhook settings</li>
            <li>Backup & export</li>
          </ul>
        </CardContent>
      </Card>
    </div>
  )
}
