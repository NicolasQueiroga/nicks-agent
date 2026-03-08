# Admin Dashboard — Frontend Roadmap

The admin dashboard is a React + TypeScript + Vite application for managing the API backend.
It is **not** the end-user webapp — that is Phase 13 (see main TODO.md).

---

## Completed ✅

### Authentication & Onboarding
- [x] Login page with API key authentication
- [x] Onboarding flow for first admin user creation (`is_admin` flag)
- [x] Auto-redirect to onboarding if no admin exists

### Dashboard
- [x] Overview stats (users, threads, runs counts)
- [x] Recent activity display

### Users Page
- [x] Users list with pagination
- [x] User details side panel
- [x] Activate/deactivate users
- [x] Inactive user indicators (amber badge, dimmed row)
- [x] URL-based state for shareable links (`/users?user=xxx`)
- [x] Hierarchical navigation: Users → Threads → Chat View
- [x] Promote/demote admin UI
- [x] Chat view with run details integration

### Runs Page
- [x] Table-based layout (efficient for scanning)
- [x] Status tabs with real-time counts
- [x] Time range filters (1h, 24h, 7d, 30d, all)
- [x] Jump to chat context (click row → navigate to message)
- [x] Server-side `/v1/runs/stats` endpoint for efficient aggregation
- [x] Deep linking with message highlighting

### Chat View
- [x] Smart auto-expand: Failed/cancelled runs auto-expand
- [x] Event timeline visualization
- [x] Run retry/cancel actions
- [x] Message pagination (50 per page)
- [x] Scroll to and highlight specific messages

### Playground
- [x] Chat interface for admin testing
- [x] SSE streaming with real-time token display
- [x] Send/Stop button toggle based on state
- [x] Override running generation by sending new message
- [x] Partial message saving on cancellation
- [x] Partial messages styled differently (italic, amber border, "(interrupted)")
- [x] Markdown rendering (react-markdown + remark-gfm)
- [x] Auto-resizing textarea
- [x] Qwen3 thinking trace support: live `run.thinking_step` summaries during reasoning, collapsible `ThinkingBubble` with full trace on expand after `run.thinking`
- [x] API key priority fix: `VITE_API_KEY` checked before `localStorage` (matches api client)

### UI Components
- [x] Pagination, Dropdown, Dialog
- [x] Badge, Button, Card, Input
- [x] ChatMessage with run details + thinking trace chips (`ThinkingBubble`)
- [x] EventTimeline
- [x] ErrorBoundary
- [x] CopyButton with visual feedback
- [x] ThinkingBubble: collapsible chip (summary label + expandable full trace, spinner while active)

### Performance
- [x] Code splitting with lazy loading (~307KB main bundle)
- [x] Error boundaries for critical sections
- [x] React Query with optimized staleTime settings
- [x] Admin API key bypasses rate limiting

---

## Pending

### Event Timeline (align with enriched event system)
- [ ] Display new event types: `run.started`, `llm.request`, `llm.cache_hit`
- [ ] Show `duration_ms`, `model`, `input_message_count` from `run.completed`
- [ ] Show `error_type` from `run.failed`

### Runs Page
- [ ] Dead-letter inspection panel (`GET /v1/admin/dead-letters`)
- [ ] Acknowledge/clear dead letters from UI

### Users Page
- [ ] Create new user form
- [ ] User search/filter

### Settings Page
- [ ] LLM provider configuration
- [ ] System settings display
- [ ] API key management

### Playground Enhancements
- [ ] Code syntax highlighting in markdown
- [ ] Slash commands (`/clear`, `/system`, etc.)
- [ ] File upload support

### General
- [ ] Toast notifications
- [ ] Dark/light theme toggle
- [ ] Loading skeletons (replace spinners)
- [ ] Mobile responsive improvements

---

## Technical Debt
- [ ] Tests (Vitest + React Testing Library)
- [ ] Storybook for component documentation
- [ ] Virtual scrolling for very large message lists
- [ ] Optimistic updates for mutations
