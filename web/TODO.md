# Admin Dashboard TODO

## Completed Features ✅

### Authentication & Onboarding
- [x] Login page with API key authentication
- [x] Onboarding flow for first admin user creation
- [x] Admin user system (`is_admin` flag)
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

### UI Components
- [x] Pagination component with URL state
- [x] Dropdown component
- [x] Dialog component
- [x] Badge, Button, Card, Input components
- [x] ChatMessage component with run details
- [x] EventTimeline component
- [x] ErrorBoundary component
- [x] CopyButton component with visual feedback

### UX Polish
- [x] Copy button feedback (checkmark + "Copied!" for 2s)
- [x] Fix infinite loading spinner on empty threads
- [x] User message text color in playground (dark mode)
- [x] Event timeline filter labels (show full labels, no duplicates)

### Performance & Code Quality
- [x] Code splitting for routes (lazy loading)
- [x] Error boundaries for critical sections
- [x] React Query with optimized staleTime settings
- [x] Constants file for centralized configuration
- [x] Disabled refetchOnWindowFocus to reduce API calls
- [x] Admin API key bypasses rate limiting

---

## Pending Features

### Playground Enhancements
- [ ] Slash commands (`/clear`, `/system`, etc.)
- [ ] File upload support
- [ ] Image upload support
- [ ] Audio upload support
- [ ] Code syntax highlighting in markdown

### Users Page
- [ ] Create new user form
- [ ] User search/filter

### Settings Page
- [ ] LLM provider configuration
- [ ] System settings
- [ ] API key management

### General
- [ ] Dark/light theme toggle
- [ ] Mobile responsive improvements
- [ ] Loading skeletons (replace spinners)
- [ ] Toast notifications

---

## Technical Debt
- [ ] Add tests (Vitest + React Testing Library)
- [ ] Storybook for component documentation
- [ ] Virtual scrolling for very large message lists
- [ ] Optimistic updates for mutations
