# Private Resources

Development and operational resources for Nick's Agent API.

## Structure

```
priv/
├── postman/           # API testing
│   ├── nicks-api.postman_collection.json
│   └── nicks-api.postman_environment.json
├── grafana/           # (future) Dashboards
└── scripts/           # (future) Operational scripts
```

## Postman

### Import

1. Open Postman
2. Click **Import**
3. Drag both files from `priv/postman/`

### Setup

1. Select **Nick's API - Local** environment (top-right dropdown)
2. Set `adminKey` to your admin API key (from `API_KEY` in `.env`)
3. Run **Create User** to get a `userKey`

### Request Folders

| Folder | Description |
|--------|-------------|
| **Health** | Health check (no auth) |
| **Onboarding** | Create first admin user |
| **Users (Admin)** | Create, list, get, delete, promote/demote users |
| **Users (Self)** | Get profile, regenerate own key |
| **Messages (Simple API)** | Send/get messages using main thread |
| **Threads** | Manage sub-threads |
| **Messages (Thread API)** | Send/get messages in specific threads |
| **Runs** | Get status, cancel, retry, stream events, get details |
| **Admin** | Dead-letter inspection and management |

### Features

- Auto-saves IDs to variables (userId, threadId, runId)
- Idempotency-Key header with auto-generated GUID
- Streaming examples with curl commands

### Streaming Note

Postman doesn't render SSE well. Use curl:

```bash
# Send message and stream response
curl -N \
  -H "X-API-Key: napi_your_key" \
  -H "Content-Type: application/json" \
  -H "Accept: text/event-stream" \
  -d '{"content":"Tell me a story"}' \
  http://localhost:8000/v1/messages

# Stream run events
curl -N \
  -H "X-API-Key: napi_your_key" \
  http://localhost:8000/v1/runs/{run_id}/events
```

## API Quick Reference

### Simple API (Recommended)

```bash
# Send message (uses main thread automatically)
POST /v1/messages
X-API-Key: napi_xxx
{"content": "Hello!"}

# Get history
GET /v1/messages
```

### Admin Operations

```bash
# Create user
POST /v1/users
X-API-Key: admin_key
{"phone_number": "+5511999999999", "display_name": "Test"}

# List users
GET /v1/users
```

### Run Management

```bash
# Get run status
GET /v1/runs/{run_id}

# Cancel run
POST /v1/runs/{run_id}/cancel

# Stream events
GET /v1/runs/{run_id}/events
Accept: text/event-stream
```
