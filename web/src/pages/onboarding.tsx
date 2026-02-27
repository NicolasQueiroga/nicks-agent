import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { Rocket, Copy, Check, AlertCircle } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card'
import { api } from '@/api/client'

export function OnboardingPage() {
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [newApiKey, setNewApiKey] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)

  const setupMutation = useMutation({
    mutationFn: () =>
      api.onboarding.setup({
        email,
        display_name: displayName || undefined,
      }),
    onSuccess: (data) => {
      setNewApiKey(data.api_key)
      // Store the new admin's API key
      localStorage.setItem('apiKey', data.api_key)
    },
  })

  const copyApiKey = () => {
    if (newApiKey) {
      navigator.clipboard.writeText(newApiKey)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    }
  }

  const handleContinue = () => {
    navigate('/')
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (email) {
      setupMutation.mutate()
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-background p-4">
      <Card className="w-full max-w-md">
        <CardHeader className="text-center">
          <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-primary/10">
            <Rocket className="h-6 w-6 text-primary" />
          </div>
          <CardTitle className="text-2xl">Welcome to Nick's API</CardTitle>
          <CardDescription>
            {newApiKey
              ? 'Your admin account has been created!'
              : "Let's set up your admin account to get started."}
          </CardDescription>
        </CardHeader>

        <CardContent>
          {!newApiKey ? (
            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="space-y-2">
                <label htmlFor="email" className="text-sm font-medium">
                  Email <span className="text-destructive">*</span>
                </label>
                <Input
                  id="email"
                  type="email"
                  placeholder="admin@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                />
              </div>

              <div className="space-y-2">
                <label htmlFor="displayName" className="text-sm font-medium">
                  Display Name
                </label>
                <Input
                  id="displayName"
                  placeholder="Admin"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                />
              </div>

              {setupMutation.error && (
                <div className="flex items-center gap-2 rounded-md bg-destructive/10 p-3 text-sm text-destructive">
                  <AlertCircle className="h-4 w-4" />
                  <span>
                    {(setupMutation.error as Error).message || 'Failed to create admin account'}
                  </span>
                </div>
              )}

              <Button type="submit" className="w-full" disabled={!email || setupMutation.isPending}>
                {setupMutation.isPending ? 'Creating...' : 'Create Admin Account'}
              </Button>
            </form>
          ) : (
            <div className="space-y-4">
              <div className="rounded-md bg-green-500/10 p-4">
                <p className="mb-2 text-sm font-medium text-green-600">
                  Save your API key now - it won't be shown again!
                </p>
                <div className="flex items-center gap-2">
                  <code className="flex-1 overflow-x-auto rounded bg-background p-2 text-xs">
                    {newApiKey}
                  </code>
                  <Button variant="outline" size="icon" onClick={copyApiKey}>
                    {copied ? (
                      <Check className="h-4 w-4 text-green-500" />
                    ) : (
                      <Copy className="h-4 w-4" />
                    )}
                  </Button>
                </div>
              </div>

              <div className="rounded-md bg-muted p-4 text-sm">
                <p className="font-medium">What's next?</p>
                <ul className="mt-2 list-inside list-disc space-y-1 text-muted-foreground">
                  <li>Your API key has been saved automatically</li>
                  <li>You can create users and test the chat in Playground</li>
                  <li>Configure LLM providers in Settings</li>
                </ul>
              </div>

              <Button className="w-full" onClick={handleContinue}>
                Continue to Dashboard
              </Button>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
