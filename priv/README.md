# Private Resources

This folder contains development and operational resources that are not part of the application code.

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
2. Click **Import** button
3. Drag both files from `priv/postman/`:
   - `nicks-api.postman_collection.json` - All API requests
   - `nicks-api.postman_environment.json` - Environment variables

### Setup

1. Select the **Nick's API - Local** environment (top-right dropdown)
2. Click the eye icon and set your `adminKey` (from `NICKS_API_KEY` env var)
3. Run **Create User** to get a `userKey` (auto-saved to environment)

### Quick Start Flow

1. **Health Check** - Verify server is running
2. **Create User** - Get your user API key
3. **Send Message** - Chat with the assistant
4. **Get Message History** - View conversation

### Streaming Note

Postman doesn't render SSE well. For streaming, use curl:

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

## Adding to .gitignore

The `priv/` folder is included in git, but you may want to add sensitive files:

```gitignore
# If you save actual keys in environment file
priv/postman/*environment*.json
```
