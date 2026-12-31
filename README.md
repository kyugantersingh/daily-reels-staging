# Daily Instagram Reel Studio (`Chapter ZeroBear`)

Automated **24/7 cloud Reel pipeline** running on **GitHub Actions** every day at **6:00 PM IST (`12:30 UTC`)** — works even when your PC is completely powered off. **Zero local hardcoded topics.**

## How it works
1. **Live Outlier Research (`ig-viral` + `yt-viral`)**: Reads `research_channels.json` and pulls public YouTube Shorts listings via `yt-dlp` (no login, no Instagram scraping), ranks each video by **outlier multiple** (`views / channel_median`) using `tools/ig-viral/swipe.py` and `tools/yt-viral/swipe.py`, skips topics in `topic_log.json`, and saves `swipe.md` with the Release.
2. **Fact Check & Original Script**: Looks up verified facts on Wikipedia and writes an **original** English Reel script grounded in those facts and the winning hook formula (via `GEMINI_API_KEY` if set, or deterministic fact composer otherwise).
3. **Skill Checks**: Runs `tools/ig-reel/hookscore.py`, `beats.py`, `ig-human/humanize.py`, `detect.py`, `ig-caption/caption.py`, and `yt-package/title.py`.
4. **Render & Publish**: Generates free neural narration (`edge-tts`), blends Wikipedia/Wikimedia imagery with a dark chiaroscuro backdrop and subtle ambient soundtrack, renders `1080×1920`, 30 fps H.264/AAC MP4 normalized to `-14 LUFS`, uploads it as a public GitHub Release asset, and triggers Zapier (`ZAPIER_WEBHOOK_URL`) → publishes to **Chapter ZeroBear**.

## GitHub Secrets
- `ZAPIER_WEBHOOK_URL` — Zapier Catch Hook URL for `Daily Reel Publisher — Chapter ZeroBear`
- `GEMINI_API_KEY` *(optional)* — upgrades script rewriting to Gemini Flash
