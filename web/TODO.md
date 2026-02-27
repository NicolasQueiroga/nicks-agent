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

### Threads Page
- [x] Threads list with pagination
- [x] Filter by user
- [x] Message viewer with deep linking (`/threads?user=xxx&thread=yyy&message=zzz`)
- [x] Scroll to and highlight specific messages
- [x] Inactive user indicator in user list

### Runs Page
- [x] Runs list with pagination
- [x] Filter by status (queued, running, completed, failed, cancelled)
- [x] URL-based filters (`/runs?status=failed&page=2`)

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

---

## Pending Features

### Playground Enhancements
- [ ] Slash commands (`/clear`, `/system`, etc.)
- [ ] File upload support
- [ ] Image upload support
- [ ] Audio upload support
- [ ] Code syntax highlighting in markdown

### Users Page
- [ ] Promote/demote admin UI
- [ ] Create new user form
- [ ] User search/filter

### Settings Page
- [ ] LLM provider configuration
- [ ] System settings
- [ ] API key management

### General
- [ ] Dark/light theme toggle
- [ ] Mobile responsive improvements
- [ ] Error boundary and better error handling
- [ ] Loading skeletons
- [ ] Toast notifications

---

## Technical Debt
- [ ] Code splitting for smaller bundle size (currently 517KB)
- [ ] Add tests (Vitest + React Testing Library)
- [ ] Storybook for component documentation
