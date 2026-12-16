# Adeet AI — Advanced Capabilities Deployment Readiness

**Git Branch:** `feat/advanced-capabilities` (branched cleanly from `main` at `6818ec9`)  
**Status:** Ready for deployment **ONLY after explicit user approval** and **after Netlify build credits are available**. Do NOT deploy while Netlify credits are exhausted.

## 1. Added & Updated Serverless Components
- **Functions (`website/netlify/functions/`)**:
  - `instagram-studio.js` -> `/api/studio/instagram/*` (My Instagram Personal vs Adeet AI Instagram Brand separation, AI content/caption/hashtag/Reel script prep, Content Calendar, Approval Center gate, two-step Meta Container Publish, Insights, Media & Comments)
  - `smart-home.js` -> `/api/smart-home/*` (Encrypted Home Assistant Long-Lived Token vault, public HTTPS/Nabu Casa SSRF guard, device discovery, rooms, fan IR/RF/smart compatibility check, smart & relay light control with post-command state verification, action history)
  - `automation.js` -> `/api/automation/*` & `/api/approvals/*` (Scheduled/conditional automations, Night Mode presets, device unavailability notifications, approval-by-default gate, audit history)
  - `command.js` -> `/api/command` (Unified Voice & Chat Tool Registry across all modes & providers)
  - Updated: `health.js`, `chat.mjs`, `chat-stream.mjs`, `integrations.js` (preserves `oauth_common.js` & zero owner API key fallback)
- **Libraries (`website/netlify/lib/`)**:
  - `advanced_store.js` (AES-256-GCM per-user Blobs store + rate limiter + secret redactor)
  - `smart_home_common.js`
  - `command_tools.js`
  - Updated: `oauth_common.js` (`instagram_personal` + `instagram` Brand + capability matrix)
- **Web Frontend**:
  - `studio.html`, `js/adeet_advanced_suite.js`, `index.html` footer link, `netlify.toml` redirects & `noindex` headers on `/studio`.

## 2. Required Netlify Environment Variables (Names Only)
Preserve all existing secrets (`ADEET_OAUTH_VAULT_KEY`, `ADEET_SESSION_SECRET`, Google/YouTube/Reddit OAuth keys).

| Variable Name | Purpose |
|---|---|
| `ADEET_OAUTH_VAULT_KEY` | AES-256-GCM server encryption key for OAuth tokens, BYOK AI keys, and Home Assistant tokens (already required). |
| `ADEET_INSTAGRAM_CLIENT_ID` or `META_APP_ID` | Official Meta App ID for Adeet AI Instagram (Brand Business/Creator Graph API). |
| `ADEET_INSTAGRAM_CLIENT_SECRET` or `META_APP_SECRET` | Official Meta App Secret for Adeet AI Instagram. |
| `ADEET_INSTAGRAM_PERSONAL_CLIENT_ID` or `META_IG_APP_ID` | Optional separate Meta Instagram Login App ID for My Instagram (Personal); falls back to `META_APP_ID` if omitted. |
| `ADEET_INSTAGRAM_PERSONAL_CLIENT_SECRET` or `META_IG_APP_SECRET` | Optional separate secret for My Instagram (Personal); falls back to `META_APP_SECRET` if omitted. |
| `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENAI_API_KEY` | Optional provider keys (per-user encrypted BYOK keys via `/api/keys` remain supported with zero owner fallback). |

## 3. Operational Limitations & External Requirements
1. **Instagram Personal vs Professional**: Meta APIs prohibit auto-publishing, scheduled auto-publishing, Business Insights, and live API comment replies on Personal Instagram accounts. Personal accounts support AI drafts, captions, hashtags, Reel scripts, and comment reply drafts for manual posting.
2. **Instagram Brand Publishing**: Requires a Business/Creator Instagram account linked to a Facebook Page, Meta App Review permissions (`instagram_content_publish`, `instagram_manage_insights`, `instagram_manage_comments`), and a **publicly reachable HTTPS `media_url`**.
3. **Home Assistant Cloud Access**: Public Netlify Functions and mobile outside home Wi-Fi require an HTTPS Home Assistant endpoint (e.g., Home Assistant Cloud / Nabu Casa) because public cloud serverless functions cannot reach local RFC1918 LAN IPs (`192.168.x.x` / `homeassistant.local`). Local Windows Desktop communicates directly on home LAN.
4. **Remote-Controlled Fans & Normal Lights**:
   - Standard IR-remote ceiling fans require an IR bridge (e.g., Broadlink RM4 / SmartIR) integrated in Home Assistant; RF fans require a compatible 433/315 MHz RF bridge (e.g., Bond Bridge / Sonoff RF); manufacturer-proprietary encrypted remotes require a supported smart fan switch/module.
   - Normal (non-smart) household lights require certified smart switches/relays wired into mains power by a licensed electrician.
