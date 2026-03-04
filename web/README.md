# Admin Dashboard

React + TypeScript + Vite admin interface for Nick's Agent API.

> This is the **admin dashboard**, not the end-user webapp (that is Phase 13).

## Stack

- **React 19** + TypeScript
- **Vite** — dev server with API proxy
- **React Query** — server state management
- **React Router** — client-side routing with URL state
- **Tailwind CSS** — utility-first styling

## Development

```bash
# From the project root (recommended)
make web           # installs deps + starts dev server at http://localhost:3000

# Or manually
cd web
npm install
npm run dev
```

The Vite dev server proxies `/api` requests to `localhost:8000`. The API must be running (`make dev` or `make run`).

## Building for Production

```bash
npm run build      # output in web/dist/
npm run preview    # preview the production build
```

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `VITE_API_URL` | API base URL | `/api` (Vite proxy in dev) |
| `VITE_API_KEY` | Admin key — enables auto-auth | — |

When `VITE_API_KEY` is set, the login page is skipped. Set this in your deployment platform (Vercel, Cloudflare Pages, Netlify).

## Deployment

Deploy `web/dist/` to any static host. Set `VITE_API_URL` to your API's public URL.

```bash
# Vercel
vercel --prod

# Or build + upload dist/
npm run build
```

## Pages

| Route | Description |
|-------|-------------|
| `/login` | API key authentication |
| `/onboarding` | First admin user creation |
| `/` | Dashboard — system stats |
| `/users` | User management + hierarchical chat view |
| `/runs` | Run monitoring with filters |
| `/playground` | SSE streaming chat for testing |
| `/settings` | *(planned)* LLM config, API keys |

## See Also

- `web/TODO.md` — frontend roadmap
- Main `README.md` — full project setup
