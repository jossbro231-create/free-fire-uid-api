# FREE FIRE UID CHECKER API

A Flask API with ordered automatic provider failover.

## Main endpoints

- `GET /` - API status
- `GET /health` - health check
- `GET /api/provider-status` - provider configuration status (never returns API keys)
- `GET /api/info?uid=123456789&region=BD` - player profile
- `GET /api/profile?uid=123456789&region=BD` - profile alias
- `GET /api/stats?uid=123456789&region=BD` - stats/profile alias

## Primary provider: GamesKinbo

Set this secret in Render > Service > Environment:

- `GAMESKINBO_API_KEY` = your GamesKinbo API key

Never commit API keys to GitHub or place them in frontend JavaScript.

## Add fallback providers

Fallbacks are tried in the order listed in `FALLBACK_PROVIDERS_JSON`, after GamesKinbo. Add each provider's secret as its own Render environment variable. The JSON contains only the environment-variable NAME, never the secret value.

Example shape (replace every example value with details from that provider's official API documentation):

```json
[
  {
    "name": "My second provider",
    "enabled": true,
    "base_url": "https://api.example.com",
    "path": "/documented/player/lookup",
    "uid_param": "uid",
    "region_param": "region",
    "key_env": "SECOND_PROVIDER_API_KEY",
    "auth_header": "x-api-key",
    "auth_prefix": ""
  },
  {
    "name": "My third provider",
    "enabled": true,
    "base_url": "https://another.example.com",
    "path": "/documented/profile",
    "uid_param": "player_id",
    "region_param": "server",
    "key_env": "THIRD_PROVIDER_API_KEY",
    "auth_header": "Authorization",
    "auth_prefix": "Bearer "
  }
]
```

The provider endpoint, parameter names, and authentication header must match its real documentation. Do not copy the example URLs. The generic adapter supports GET endpoints with query parameters and JSON responses. Providers requiring POST bodies, signatures, or custom response parsing need a dedicated adapter before they can be added.

## Failover behavior

The service tries the next configured provider for authorization errors, rate limits, server errors, network failures, and provider route failures. A response clearly identifying an invalid or missing player UID is not treated as an API outage. A successful response includes `provider_used` and any `failed_providers` attempts.

Failover cannot make a provider's quota larger, and it cannot guarantee continuous service if all providers are unavailable or if their plans/terms prohibit automated fallback.

## Deploy

Render builds with `pip install -r requirements.txt` and starts with `gunicorn app:app`.
