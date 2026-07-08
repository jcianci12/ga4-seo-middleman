# GA4 SEO Middleman

Python script that connects Google Analytics 4 to AI-powered SEO workflows.

**Problem:** Clicking through GA4 dashboards across multiple properties wastes time. AI assistants have no access to your traffic data.

**Solution:** A single Python script that:
- Authenticates via OAuth (one-time browser sign-in)
- Auto-discovers all your GA4 properties via Admin API
- Queries the Data API for organic traffic, landing pages, engagement metrics
- Outputs structured text that any AI can read and act on

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Download OAuth client_secrets.json from Google Cloud Console
#    (APIs & Services → Credentials → Create OAuth Client ID → Desktop app)

# 3. Authenticate (opens browser once, saves refresh token)
python ga4_seo.py auth

# 4. Discover your GA4 properties
python ga4_seo.py discover
python ga4_seo.py save-discovered

# 5. Daily SEO check
python ga4_seo.py report
python ga4_seo.py pages
```

## Commands

| Command | Description |
|---|---|
| `auth` | OAuth flow (opens browser, saves token) |
| `token` | Show token info |
| `discover` | List all GA4 properties via Admin API |
| `save-discovered` | Discover + save all properties to local cache |
| `report [days]` | Organic traffic report for all saved properties |
| `pages [days]` | Top organic landing pages per property |
| `query [days]` | Search Console query data (if linked) |
| `add <id> <label>` | Manually add a property |
| `list` | Show cached properties |

## Requirements

- Python 3.9+
- Google Cloud project with Analytics Data API + Analytics Admin API enabled
- OAuth 2.0 Desktop client ID (`client_secrets.json`)

## OAuth Setup

1. Go to [Google Cloud Console](https://console.cloud.google.com/apis/credentials)
2. Create project → enable "Google Analytics Data API" and "Google Analytics Admin API"
3. Credentials → Create OAuth Client ID → Application type: "Desktop app"
4. Download JSON → save as `client_secrets.json` next to the script

## How AI Uses It

```
You: "Check my analytics"
AI:  [runs python ga4_seo.py report]
     [reads output]
     "3 properties have traffic. Gridfinity +18 sessions but zero Google.
      Wrote todo items to project files."
You: "Fix the gridfinity issue"
AI:  [opens Search Console, requests indexing]
```

The AI never touches GA4 directly. It reads the script's structured text output and takes action.

## Files

| File | Purpose |
|---|---|
| `ga4_seo.py` | Main script (self-contained) |
| `client_secrets.json` | OAuth credentials (gitignored) |
| `ga4_token.json` | Cached OAuth tokens (gitignored, auto-refreshed) |
| `ga4_properties.json` | Saved property ID → label mapping (gitignored) |

## License

MIT
