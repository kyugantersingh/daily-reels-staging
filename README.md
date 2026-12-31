# Daily Instagram Reel Studio (`Chapter ZeroBear`)

Automated **24/7 cloud Reel pipeline** running on **GitHub Actions** every day at **6:00 PM IST (`12:30 UTC`)** — works even when your PC is completely powered off.

## How it works
1. Picks a fresh, non-repeating English Reel topic (via `GEMINI_API_KEY` secret, with a curated verified fallback bank).
2. Runs the bundled `ig-reel`, `ig-human`, `ig-caption`, and `yt-package` scoring & linting tools.
3. Generates neural English narration with free `edge-tts`, fetches public-domain Wikimedia imagery when available, synthesizes a subtle ambient soundtrack, and renders a `1080×1920`, 30 fps H.264/AAC MP4 normalized to `-14 LUFS`.
4. Uploads `reel.mp4` as a public GitHub Release asset (`reel-YYYY-MM-DD`).
5. Triggers Zapier's Catch Hook (`ZAPIER_WEBHOOK_URL` secret) → publishes to Instagram Business account **Chapter ZeroBear**.

## Required GitHub Secrets
- `ZAPIER_WEBHOOK_URL` — Zapier Catch Hook URL for `Daily Reel Publisher — Chapter ZeroBear`
- `GEMINI_API_KEY` *(optional)* — enables unlimited fresh Gemini-generated topics (falls back to the built-in bank if unset)
