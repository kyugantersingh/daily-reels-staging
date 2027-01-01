"""Daily Cloud Instagram Reel Generator for Chapter ZeroBear.
Zero local/hardcoded topics! Uses the authentic ig-viral / yt-viral outlier research workflow:
  1. Queries public YouTube Shorts listings (no login, no Instagram scraping) via yt-dlp.
  2. Computes each channel's median views and ranks outliers via tools/ig-viral/swipe.py
     and tools/yt-viral/swipe.py.
  3. Reads the winning outlier's hook formula (and optionally first-3s transcript), picks an
     unused topic not in topic_log.json, and fact-checks via Wikipedia REST API.
  4. Drafts an ORIGINAL 30-42s English script (via GEMINI_API_KEY if set, else built strictly
     from live Wikipedia facts + winning hook formula — never copying the source creator's script).
  5. Validates with tools/ig-reel/hookscore.py, beats.py, ig-human/humanize.py, detect.py,
     ig-caption/caption.py, and yt-package/title.py.
  6. Renders a 1080x1920 30fps H.264/AAC Reel (-14 LUFS) with free edge-tts narration,
     Wikimedia archival imagery, ambient soundtrack, and kinetic safe-zone captions."""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import math
import os
import random
import re
import statistics
import subprocess
import sys
import urllib.parse
import urllib.request
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
OUT = ROOT / "out"
OUT.mkdir(parents=True, exist_ok=True)
LOG_PATH = ROOT / "topic_log.json"
CHANNELS_PATH = ROOT / "research_channels.json"

W, H, FPS = 1080, 1920, 30
SR = 48000
HEADERS = {"User-Agent": "DailyReelStudio/1.0 (Educational Reel Research; contact: github.com/kyugantersingh/daily-reels-staging)"}


def load_log() -> list[dict]:
    if LOG_PATH.exists():
        try:
            return json.loads(LOG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


def run_tool(rel_path: str, args: list[str]) -> tuple[int, str]:
    p = TOOLS / rel_path
    if not p.exists():
        return -1, ""
    r = subprocess.run([sys.executable, str(p), *args], capture_output=True, text=True, timeout=30)
    return r.returncode, (r.stdout + ("\n" + r.stderr if r.stderr else "")).strip()


def fetch_wikimedia_trending_outliers(used_ids: set[str]) -> list[dict]:
    """Live public fallback using Wikimedia REST API Top Viewed English Wikipedia articles
    (zero hardcoded topics, never blocked on cloud runner IPs)."""
    results: list[dict] = []
    bad_prefixes = ("Main_Page", "Special:", "Wikipedia:", "File:", "Portal:", "Help:", "Category:", "Deaths_in_", "List_of_")
    for days_ago in (2, 3, 4):
        d = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days_ago)
        url = f"https://wikimedia.org/api/rest_v1/metrics/pageviews/top/en.wikipedia/all-access/{d:%Y/%m/%d}"
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=15) as r:
                data = json.loads(r.read().decode("utf-8"))
            arts = data.get("items", [{}])[0].get("articles", [])
            views_all = [int(a.get("views", 0)) for a in arts if a.get("views")]
            med = int(statistics.median(views_all[:80])) if views_all else 50000
            for a in arts[:80]:
                raw = str(a.get("article", ""))
                if not raw or raw.startswith(".") or raw.startswith(bad_prefixes) or "(" in raw and "film" in raw.lower():
                    continue
                if any(tok in raw.lower() for tok in ("porn", "xxx", "sex", "deaths_in", "episode", "season")):
                    continue
                title = raw.replace("_", " ").strip()
                if len(title) < 4 or title.lower() in used_ids or raw in used_ids:
                    continue
                views = int(a.get("views", 0))
                if views < 20000:
                    continue
                results.append({
                    "id": f"wiki:{raw}",
                    "channel": "en.wikipedia.org/top",
                    "title": title,
                    "views": views,
                    "median": med,
                    "outlier": round(views / max(1, med), 2),
                    "url": f"https://en.wikipedia.org/wiki/{raw}",
                    "duration": 0,
                })
            if results:
                break
        except Exception as ex:
            print(f"[wiki-top] day-{days_ago} err: {ex}", file=sys.stderr)
    return results


def discover_outliers(used_ids: set[str]) -> list[dict]:
    """Run the ig-viral / yt-viral public Shorts outlier search via yt-dlp,
    filling missing flat-playlist view counts via a single batched yt-dlp metadata call
    (and falling back to live Wikimedia Top Viewed articles if YouTube blocks cloud IPs)."""
    channels = json.loads(CHANNELS_PATH.read_text(encoding="utf-8"))
    collected_json: list[dict] = []
    tsv_rows: list[str] = ["account\tfollowers\tmedian\tviews\thook"]

    for handle in channels:
        url = f"https://www.youtube.com/{handle}/shorts"
        try:
            r = subprocess.run(
                [
                    sys.executable, "-m", "yt_dlp",
                    "--flat-playlist", "--playlist-end", "12", "-J",
                    "--no-warnings", url,
                ],
                capture_output=True, text=True, timeout=45,
            )
            if r.returncode != 0 or not r.stdout.strip():
                print(f"[ig-viral] skip {handle}: rc={r.returncode}", file=sys.stderr)
                continue
            data = json.loads(r.stdout)
            entries = [e for e in (data.get("entries") or []) if e and e.get("title") and e.get("id")]
            if len(entries) < 4:
                print(f"[ig-viral] skip {handle}: fewer than 4 shorts", file=sys.stderr)
                continue

            # If flat-playlist returned view_count=None (standard on /shorts), fetch real views for first 8
            need_views = [e for e in entries[:8] if not e.get("view_count")]
            fetched_views: dict[str, int] = {}
            if need_views:
                urls = [f"https://www.youtube.com/watch?v={e['id']}" for e in need_views]
                vr = subprocess.run(
                    [
                        sys.executable, "-m", "yt_dlp",
                        "--skip-download", "--ignore-errors", "--no-warnings",
                        "--print", "%(id)s\t%(view_count)s", *urls,
                    ],
                    capture_output=True, text=True, timeout=60,
                )
                for line in vr.stdout.splitlines():
                    parts = line.strip().split("\t")
                    if len(parts) >= 2 and parts[1].isdigit():
                        fetched_views[parts[0]] = int(parts[1])

            hydrated = []
            for e in entries:
                vid_id = e.get("id", "")
                title = str(e.get("title", "")).replace("\t", " ").replace("\n", " ").strip()
                clean_title = re.sub(r"\s*#\S+", "", title).strip()
                views = int(e.get("view_count") or fetched_views.get(vid_id) or 0)
                if clean_title and views > 0:
                    hydrated.append((vid_id, clean_title, views, e.get("duration") or 0))
            if len(hydrated) < 4:
                print(f"[ig-viral] {handle}: only {len(hydrated)} shorts had view counts", file=sys.stderr)
                continue
            median_views = int(statistics.median([h[2] for h in hydrated]))
            for vid_id, clean_title, views, dur in hydrated:
                collected_json.append({
                    "id": vid_id,
                    "channel": handle,
                    "title": clean_title,
                    "views": views,
                    "median": median_views,
                    "outlier": round(views / max(1, median_views), 2),
                    "url": f"https://www.youtube.com/watch?v={vid_id}",
                    "duration": dur,
                })
                tsv_rows.append(f"{handle}\t\t{median_views}\t{views}\t{clean_title}")
        except Exception as ex:
            print(f"[ig-viral] error on {handle}: {ex}", file=sys.stderr)

    # Live cloud fallback if YouTube blocked datacenter IPs (ZERO hardcoded local topics!)
    if not collected_json:
        print("[ig-viral] YouTube Shorts returned no view counts on this runner; switching to live Wikimedia Top Viewed articles.", file=sys.stderr)
        wiki_trending = fetch_wikimedia_trending_outliers(used_ids)
        for item in wiki_trending:
            collected_json.append(item)
            tsv_rows.append(f"{item['channel']}\t\t{item['median']}\t{item['views']}\t{item['title']}")

    if not collected_json:
        raise RuntimeError("Neither live YouTube Shorts nor Wikimedia Top Viewed articles could be retrieved; refusing to use local topics.")

    # Save raw research files & run the authentic ig-viral + yt-viral swipe.py tools!
    tsv_path = OUT / "captured.tsv"
    json_path = OUT / "collected.json"
    swipe_md = OUT / "swipe.md"
    tsv_path.write_text("\n".join(tsv_rows), encoding="utf-8")
    json_path.write_text(json.dumps(collected_json, indent=2), encoding="utf-8")

    rc_ig, ig_swipe = run_tool("ig-viral/swipe.py", [str(tsv_path), "--out", str(swipe_md), "--json"])
    if not swipe_md.exists():
        swipe_md.write_text("# Swipe file\n\n" + "\n".join(f"- {x['outlier']}x {x['channel']}: {x['title']}" for x in collected_json[:20]), encoding="utf-8")
    run_tool("yt-viral/swipe.py", [str(json_path), "--min", "1.5"])

    formula_by_hook: dict[str, tuple[str, int | None]] = {}
    if rc_ig == 0 and ig_swipe:
        try:
            parsed = json.loads(ig_swipe)
            for row in parsed.get("reels", []):
                formula_by_hook[row.get("hook", "")] = (row.get("formula", "unclassified"), row.get("formula_id"))
        except Exception:
            pass

    for item in collected_json:
        fname, fid = formula_by_hook.get(item["title"], ("unclassified", None))
        item["formula"] = fname
        item["formula_id"] = fid

    fresh = [x for x in collected_json if x.get("id") not in used_ids and x["title"].lower() not in used_ids]
    fresh.sort(key=lambda x: -x["outlier"])
    return fresh


def fetch_wikipedia_facts(query: str) -> dict | None:
    """Fetch verified factual summary & optional image from Wikipedia API."""
    clean_q = re.sub(r"[^A-Za-z0-9\s\-']", " ", query)
    clean_q = re.sub(r"\b(shorts|viral|why|how|the|this|that|what|did|does|you|never|always|really|actually)\b", " ", clean_q, flags=re.I)
    clean_q = re.sub(r"\s+", " ", clean_q).strip()
    if len(clean_q) < 4:
        clean_q = query
    try:
        params = urllib.parse.urlencode({"action": "opensearch", "search": clean_q, "limit": "3", "format": "json"})
        req = urllib.request.Request(f"https://en.wikipedia.org/w/api.php?{params}", headers=HEADERS)
        with urllib.request.urlopen(req, timeout=15) as r:
            os_res = json.loads(r.read().decode("utf-8"))
        titles = os_res[1] if len(os_res) > 1 else []
        for title in titles:
            enc = urllib.parse.quote(title.replace(" ", "_"))
            sreq = urllib.request.Request(f"https://en.wikipedia.org/api/rest_v1/page/summary/{enc}", headers=HEADERS)
            with urllib.request.urlopen(sreq, timeout=15) as sr:
                s = json.loads(sr.read().decode("utf-8"))
            if s.get("type") == "disambiguation":
                continue
            extract = (s.get("extract") or "").strip()
            if len(extract) >= 120:
                return {
                    "title": s.get("title", title),
                    "extract": extract,
                    "url": s.get("content_urls", {}).get("desktop", {}).get("page", ""),
                    "thumbnail": s.get("originalimage", {}).get("source") or s.get("thumbnail", {}).get("source"),
                }
    except Exception as e:
        print(f"[wikipedia] lookup skipped for '{clean_q}': {e}", file=sys.stderr)
    return None


def split_sentences(text: str) -> list[str]:
    sents = re.split(r"(?<=[.!?])\s+", text.strip())
    return [s.strip() for s in sents if 18 <= len(s.strip()) <= 200]


def craft_original_script_with_gemini(outlier: dict, wiki: dict) -> dict | None:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    prompt = f"""You are running the ig-reel + ig-viral workflow for an English Instagram Reels account (Chapter ZeroBear).
We discovered this OUTLIER YouTube Short via ig-viral (NEVER copy its wording — borrow only its topic & hook formula!):
- Channel: {outlier['channel']} ({outlier['outlier']}x its median of {outlier['median']:,} views)
- Outlier title/topic: "{outlier['title']}"
- Classified hook formula: {outlier.get('formula')}

Verified factual reference (use ONLY facts supported here; never invent numbers):
- Wikipedia: {wiki['title']}
- Facts: {wiki['extract'][:1400]}

Return ONLY valid JSON (no markdown fences):
{{
  "eyebrow": "CATEGORY  •  SHORT TAG",
  "hooks": ["original hook 1 (max 15 words, specific)", "original hook 2", "original hook 3"],
  "beats": ["hook beat matching best hook", "original fact beat 2", "original fact beat 3", "original fact beat 4", "closing punchy insight + subtle loop back to hook"],
  "caption": "Strong hook line under 120 chars, blank line, 2 crisp sentences grounded in the verified facts, one question CTA, blank line, 5 lowercase hashtags max",
  "yt_title": "Under 55 chars curiosity title",
  "yt_thumb": "2-3 WORD THUMB"
}}"""
    for model in ("gemini-3.8-flash", "gemini-3.5-flash-lite"):
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            body = json.dumps({
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"},
            }).encode("utf-8")
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.loads(r.read().decode("utf-8"))
            txt = data["candidates"][0]["content"]["parts"][0]["text"].strip()
            txt = re.sub(r"^```(?:json)?|```$", "", txt, flags=re.M).strip()
            obj = json.loads(txt)
            if obj.get("hooks") and obj.get("beats") and obj.get("caption"):
                obj["writer"] = model
                return obj
        except Exception as e:
            print(f"[gemini:{model}] fallback: {e}", file=sys.stderr)
    return None


def craft_original_script_from_facts(outlier: dict, wiki: dict) -> dict:
    """Deterministic fallback writer grounded 100% in the LIVE discovered outlier + Wikipedia facts."""
    sents = split_sentences(wiki["extract"])
    core = sents[:4] if len(sents) >= 4 else (sents + [f"The story of {wiki['title']} continues to surprise researchers today."])[:4]
    title_clean = wiki["title"]
    hooks = [
        f"Most people overlook one fact about {title_clean}.",
        f"Here is why {title_clean} keeps showing up in viral stories right now.",
        f"Stop and look closer at what {title_clean} actually did.",
    ]
    beats = [hooks[0], *core[:3], f"Next time you hear about {title_clean}, remember how deep the real story goes."]
    tag_word = re.sub(r"[^a-z0-9]", "", title_clean.lower())[:18] or "science"
    caption = (
        f"Here is what makes {title_clean} one of the most fascinating stories worth knowing today.\n\n"
        f"{core[0]} {core[1] if len(core) > 1 else ''}\n\n"
        f"Did you already know this? Tell me in the comments.\n\n"
        f"#{tag_word} #historyfacts #sciencefacts #explained #reels"
    )
    return {
        "eyebrow": f"IG-VIRAL OUTLIER  •  {outlier['outlier']:.1f}X",
        "hooks": hooks,
        "beats": beats,
        "caption": caption,
        "yt_title": f"The Surprising Truth About {title_clean}"[:58],
        "yt_thumb": "REAL STORY",
        "writer": "wikipedia_fact_composer",
    }


def run_skill_checks(topic: dict) -> dict:
    scores = {}
    hooks_file = OUT / "hooks.txt"
    hooks_file.write_text("\n".join(topic["hooks"]), encoding="utf-8")
    _, hook_out = run_tool("ig-reel/hookscore.py", [str(hooks_file)])
    scores["hookscore"] = hook_out[:1200]
    best_hook = topic["hooks"][0]
    best_num = -1.0
    for line in hook_out.splitlines():
        m = re.search(r"(\d+\.\d+)\s+(?:STRONG|OK|WEAK)\s+(.+)$", line)
        if m:
            val = float(m.group(1))
            if val > best_num:
                best_num = val
                frag = m.group(2).rstrip(".").strip().lower()
                for h in topic["hooks"]:
                    if h.lower().startswith(frag[:20]):
                        best_hook = h
                        break
    topic["beats"][0] = best_hook
    scores["best_hook_score"] = best_num

    # Clean script & caption with real ig-human tools
    s_raw = OUT / "script_raw.txt"
    s_clean = OUT / "script_clean.txt"
    s_raw.write_text("\n\n".join(topic["beats"]), encoding="utf-8")
    run_tool("ig-human/humanize.py", [str(s_raw), "--out", str(s_clean)])
    if s_clean.exists() and s_clean.read_text(encoding="utf-8").strip():
        cleaned = [ln.strip() for ln in s_clean.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if len(cleaned) >= 3:
            topic["beats"] = cleaned
    _, detect_out = run_tool("ig-human/detect.py", [str(s_clean if s_clean.exists() else s_raw)])
    scores["detect_script"] = detect_out[:800]

    _, beats_out = run_tool("ig-reel/beats.py", [str(s_clean if s_clean.exists() else s_raw), "--target", "35"])
    scores["beats"] = beats_out[:1000]

    c_raw = OUT / "caption_raw.txt"
    c_clean = OUT / "caption_clean.txt"
    c_raw.write_text(topic["caption"], encoding="utf-8")
    run_tool("ig-human/humanize.py", [str(c_raw), "--out", str(c_clean)])
    if c_clean.exists() and c_clean.read_text(encoding="utf-8").strip():
        topic["caption"] = c_clean.read_text(encoding="utf-8").strip()
    _, cap_out = run_tool("ig-caption/caption.py", [str(c_clean if c_clean.exists() else c_raw)])
    scores["caption_lint"] = cap_out[:1000]

    _, yt_out = run_tool("yt-package/title.py", ["--title", topic.get("yt_title", ""), "--thumb", topic.get("yt_thumb", "")])
    scores["yt_title_lint"] = yt_out[:600]
    return scores


def download_image(url: str | None, dest: Path) -> bool:
    if not url:
        return False
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=20) as r:
            data = r.read()
        if len(data) < 5000:
            return False
        dest.write_bytes(data)
        Image.open(dest).verify()
        return True
    except Exception:
        return False


def fetch_wikimedia_image(query: str, dest: Path) -> bool:
    try:
        params = urllib.parse.urlencode({
            "action": "query", "format": "json", "list": "search",
            "srsearch": f"{query} filetype:bitmap", "srnamespace": "6", "srlimit": "6",
        })
        req = urllib.request.Request(f"https://commons.wikimedia.org/w/api.php?{params}", headers=HEADERS)
        with urllib.request.urlopen(req, timeout=15) as r:
            res = json.loads(r.read().decode("utf-8"))
        for it in res.get("query", {}).get("search", []):
            ip = urllib.parse.urlencode({
                "action": "query", "format": "json", "titles": it["title"],
                "prop": "imageinfo", "iiprop": "url|size|mime", "iiurlwidth": "1200",
            })
            ireq = urllib.request.Request(f"https://commons.wikimedia.org/w/api.php?{ip}", headers=HEADERS)
            with urllib.request.urlopen(ireq, timeout=15) as ir:
                page = next(iter(json.loads(ir.read().decode("utf-8")).get("query", {}).get("pages", {}).values()), {})
            ii = (page.get("imageinfo") or [{}])[0]
            if ii.get("mime") in ("image/jpeg", "image/png") and ii.get("width", 0) >= 500:
                if download_image(ii.get("thumburl") or ii.get("url"), dest):
                    return True
    except Exception as e:
        print(f"[wikimedia] fallback: {e}", file=sys.stderr)
    return False


def find_font(bold: bool = True, serif: bool = False) -> str:
    if serif and bold:
        cands = ["/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf", "C:/Windows/Fonts/georgiab.ttf"]
    elif bold:
        cands = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", "C:/Windows/Fonts/segoeuib.ttf"]
    else:
        cands = ["/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/georgia.ttf"]
    for c in cands:
        if Path(c).exists():
            return c
    return ""


def load_pil_font(size: int, bold: bool = True, serif: bool = False):
    p = find_font(bold=bold, serif=serif)
    return ImageFont.truetype(p, size) if p else ImageFont.load_default()


async def synth_voice_edge(text: str, out_mp3: Path, voice: str = "en-US-AndrewMultilingualNeural"):
    import edge_tts
    comm = edge_tts.Communicate(text, voice, rate="+4%")
    await comm.save(str(out_mp3))


def probe_duration(path: Path) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nk=1:nw=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(r.stdout.strip())


def make_ambient_bed(duration_s: float, dest_wav: Path):
    n = int(SR * (duration_s + 1.0))
    t = np.arange(n, dtype=np.float32) / SR
    freqs = [73.42, 110.00, 146.83, 174.61, 220.00]
    sig = np.zeros(n, dtype=np.float32)
    for idx, f in enumerate(freqs):
        lfo = 0.72 + 0.28 * np.sin(2 * math.pi * (0.07 + idx * 0.019) * t + idx)
        sig += (0.22 / (idx + 1) ** 0.55) * lfo * np.sin(2 * math.pi * f * t)
    fade = min(int(SR * 1.4), n // 4)
    env = np.ones(n, dtype=np.float32)
    env[:fade] = np.linspace(0.0, 1.0, fade)
    env[-fade:] = np.linspace(1.0, 0.0, fade)
    sig = np.clip(sig * env * 0.14, -0.9, 0.9)
    pcm = (sig * 32767.0).astype(np.int16)
    with wave.open(str(dest_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


def build_backdrop(bg_img: Path | None, seed: int) -> Image.Image:
    rng = random.Random(seed)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nx = (xx - W / 2) / (W / 2)
    ny = (yy - H * 0.42) / (H / 2)
    r = np.sqrt(nx * nx + ny * ny)
    bg = np.zeros((H, W, 3), dtype=np.float32)
    spot = np.exp(-(r ** 2) / 0.65)
    bg[..., 0] = 10 + 46 * spot
    bg[..., 1] = 8 + 30 * spot
    bg[..., 2] = 12 + 16 * spot
    canvas = Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8), "RGB")

    if bg_img and bg_img.exists():
        photo = Image.open(bg_img).convert("RGB")
        pw, ph = photo.size
        target_ratio = W / H
        if pw / ph > target_ratio:
            nw = int(ph * target_ratio)
            photo = photo.crop(((pw - nw) // 2, 0, (pw + nw) // 2, ph))
        else:
            nh = int(pw / target_ratio)
            photo = photo.crop((0, (ph - nh) // 2, pw, (ph + nh) // 2))
        photo = photo.resize((W, H), Image.Resampling.LANCZOS)
        photo = ImageEnhance.Color(photo).enhance(0.55)
        photo = ImageEnhance.Contrast(photo).enhance(1.18)
        photo = ImageEnhance.Brightness(photo).enhance(0.46)
        canvas = Image.blend(canvas, photo, 0.72)

    arr = np.array(canvas, dtype=np.float32)
    vig = np.clip(1.0 - 0.62 * (r ** 1.55), 0.22, 1.0)
    arr *= vig[..., None]
    canvas = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB").convert("RGBA")

    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for _ in range(55):
        cx = rng.randint(40, W - 40)
        cy = rng.randint(80, H - 80)
        rad = rng.randint(3, 24)
        a = rng.randint(18, 72)
        d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=(238, 194, 112, a))
    ov = ov.filter(ImageFilter.GaussianBlur(6))
    return Image.alpha_composite(canvas, ov).convert("RGB")


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    words = text.split()
    lines, cur = [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if draw.textbbox((0, 0), test, font=font)[2] <= max_w:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def render_beat_card(base_bg: Image.Image, eyebrow: str, beat_text: str, idx: int, total: int, dest_png: Path):
    im = base_bg.copy().convert("RGBA")
    scale = 1.0 + 0.035 * idx
    cw, ch = int(W / scale), int(H / scale)
    ox = (W - cw) // 2
    oy = int((H - ch) * (0.45 + 0.02 * (idx % 3)))
    im = im.crop((ox, oy, ox + cw, oy + ch)).resize((W, H), Image.Resampling.LANCZOS)

    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    gold = (232, 193, 112, 255)
    gold_soft = (218, 190, 134, 210)
    ivory = (250, 243, 228, 255)

    d.rectangle([58, 150, W - 58, H - 230], outline=(232, 193, 112, 95), width=2)
    d.rounded_rectangle([84, 610, W - 84, 1330], radius=34, fill=(10, 8, 10, 166), outline=(232, 193, 112, 92), width=2)

    f_eye = load_pil_font(27, bold=True, serif=False)
    f_num = load_pil_font(34, bold=True, serif=True)
    f_main = load_pil_font(54 if idx == 0 else 46, bold=True, serif=True)
    f_foot = load_pil_font(24, bold=False, serif=False)

    eb = eyebrow.upper()[:42]
    eb_w = d.textbbox((0, 0), eb, font=f_eye)[2]
    d.text(((W - eb_w) // 2, 224), eb, font=f_eye, fill=gold_soft)
    d.line([(W // 2 - 140, 274), (W // 2 + 140, 274)], fill=(232, 193, 112, 165), width=2)

    tag = f"{idx + 1:02d} / {total:02d}"
    tw = d.textbbox((0, 0), tag, font=f_num)[2]
    d.text(((W - tw) // 2, 660), tag, font=f_num, fill=gold)

    lines = wrap_text(d, beat_text, f_main, W - 230)
    line_h = 68 if idx == 0 else 60
    y = 975 - (len(lines) * line_h) // 2
    for ln in lines:
        lw = d.textbbox((0, 0), ln, font=f_main)[2]
        d.text(((W - lw) // 2 + 3, y + 4), ln, font=f_main, fill=(0, 0, 0, 210))
        d.text(((W - lw) // 2, y), ln, font=f_main, fill=ivory)
        y += line_h

    brand = "CHAPTER ZEROBEAR"
    bw = d.textbbox((0, 0), brand, font=f_foot)[2]
    d.text(((W - bw) // 2, H - 305), brand, font=f_foot, fill=gold_soft)
    bar_x0, bar_x1, bar_y = 140, W - 140, H - 260
    d.rectangle([bar_x0, bar_y, bar_x1, bar_y + 6], fill=(232, 193, 112, 70))
    fill_x = bar_x0 + int((bar_x1 - bar_x0) * ((idx + 1) / total))
    d.rectangle([bar_x0, bar_y, fill_x, bar_y + 6], fill=gold)

    Image.alpha_composite(im, overlay).convert("RGB").save(dest_png, quality=95)


def build_video(topic: dict, bg_img: Path | None) -> Path:
    beats = topic["beats"]
    vo_files, durs = [], []
    for i, text in enumerate(beats):
        mp3 = OUT / f"beat_{i:02d}.mp3"
        asyncio.run(synth_voice_edge(text, mp3))
        d = probe_duration(mp3) + 0.32
        vo_files.append(mp3)
        durs.append(d)

    base_bg = build_backdrop(bg_img, seed=hash(topic["slug"]) & 0xFFFF)

    seg_mp4s = []
    for i, (text, dur, mp3) in enumerate(zip(beats, durs, vo_files)):
        png = OUT / f"card_{i:02d}.png"
        render_beat_card(base_bg, topic["eyebrow"], text, i, len(beats), png)
        seg = OUT / f"seg_{i:02d}.mp4"
        frames = max(15, int(math.ceil(dur * FPS)))
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-loop", "1", "-t", f"{dur:.3f}", "-i", str(png),
            "-i", str(mp3),
            "-filter_complex",
            f"[0:v]zoompan=z='min(zoom+0.0008,1.06)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS},format=yuv420p[v];"
            f"[1:a]apad=pad_dur=0.35,aresample={SR}[a]",
            "-map", "[v]", "-map", "[a]",
            "-t", f"{dur:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-c:a", "aac", "-b:a", "160k", "-ac", "1",
            str(seg),
        ]
        subprocess.run(cmd, check=True)
        seg_mp4s.append(seg)

    concat_txt = OUT / "concat.txt"
    concat_txt.write_text("\n".join(f"file '{p.as_posix()}'" for p in seg_mp4s), encoding="utf-8")
    vo_video = OUT / "combined_vo.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", str(concat_txt),
        "-c", "copy", str(vo_video),
    ], check=True)

    total_dur = probe_duration(vo_video)
    amb_wav = OUT / "ambient.wav"
    make_ambient_bed(total_dur, amb_wav)

    final_mp4 = OUT / "reel.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(vo_video), "-i", str(amb_wav),
        "-filter_complex",
        "[0:a]volume=1.0[vo];[1:a]volume=0.30[bg];[vo][bg]amix=inputs=2:duration=first:normalize=0,"
        "loudnorm=I=-14:TP=-1.5:LRA=11[aout]",
        "-map", "0:v", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-c:a", "aac", "-b:a", "160k", "-ar", str(SR),
        "-shortest",
        str(final_mp4),
    ], check=True)
    return final_mp4


def load_pinned_topic() -> dict | None:
    p = ROOT / "pinned_topic.json"
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("title"):
            return data
    except Exception:
        pass
    return None


def clear_pinned_topic():
    p = ROOT / "pinned_topic.json"
    p.write_text("{}\n", encoding="utf-8")


def main():
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d")
    log = load_log()
    used_ids = {e.get("outlier_id", "") for e in log} | {e.get("slug", "") for e in log} | {e.get("wiki_title", "").lower() for e in log if e.get("wiki_title")}

    # 1. Use one-shot pinned live outlier topic (from our ig-viral YouTube Shorts scan) if queued,
    #    otherwise run live automatic ig-viral / yt-viral discovery!
    pinned = load_pinned_topic()
    chosen_outlier, wiki = None, None
    if pinned:
        chosen_outlier = pinned
        w = fetch_wikipedia_facts(pinned.get("wiki_query") or pinned["title"])
        if pinned.get("secondary_wiki") and w:
            w2 = fetch_wikipedia_facts(pinned["secondary_wiki"])
            if w2:
                w["extract"] = w["extract"] + " " + w2["extract"]
        if w:
            wiki = w
        clear_pinned_topic()
        # Ensure swipe.md exists for the release step
        (OUT / "swipe.md").write_text(
            f"# Swipe file (pinned live YouTube Shorts outlier)\n\n"
            f"## {pinned.get('outlier', 1.0):.2f}x  {pinned.get('formula', 'unclassified')}  ({pinned.get('channel', '')})\n"
            f"- views: {int(pinned.get('views', 0)):,}  baseline: {int(pinned.get('median', 0)):,}\n"
            f"- hook: \"{pinned['title']}\"\n",
            encoding="utf-8",
        )
    else:
        outliers = discover_outliers(used_ids)
        for cand in outliers[:15]:
            w = fetch_wikipedia_facts(cand["title"])
            if w and w["title"].lower() not in used_ids:
                chosen_outlier, wiki = cand, w
                break
    if not chosen_outlier or not wiki:
        raise RuntimeError("Could not match any live ig-viral outlier to a verified Wikipedia topic today.")

    # 2. Write completely ORIGINAL script grounded in verified facts + winning outlier hook formula
    topic = craft_original_script_with_gemini(chosen_outlier, wiki) or craft_original_script_from_facts(chosen_outlier, wiki)
    topic["slug"] = re.sub(r"[^a-z0-9]+", "-", wiki["title"].lower()).strip("-")[:48]

    # 3. Validate with real ig-reel, ig-human, ig-caption, yt-package tools
    scores = run_skill_checks(topic)

    # 4. Fetch matching background imagery (Wikipedia original image -> Wikimedia Commons fallback)
    bg_img = OUT / "bg_photo.jpg"
    has_bg = download_image(wiki.get("thumbnail"), bg_img)
    if not has_bg:
        has_bg = fetch_wikimedia_image(wiki["title"], bg_img)

    # 5. Render 1080x1920 Reel
    final_mp4 = build_video(topic, bg_img if has_bg else None)
    dur = probe_duration(final_mp4)
    size_bytes = final_mp4.stat().st_size

    (OUT / "caption.txt").write_text(topic["caption"], encoding="utf-8")
    (OUT / "script.md").write_text(
        f"# {wiki['title']}\n\n"
        f"- **Outlier inspiration (ig-viral):** {chosen_outlier['channel']} — {chosen_outlier['outlier']}x median ({chosen_outlier['views']:,} views)\n"
        f"- **Formula:** {chosen_outlier.get('formula')}\n"
        f"- **Fact source:** {wiki.get('url')}\n"
        f"- **Writer:** {topic.get('writer')}\n\n"
        + "\n\n".join(f"{i+1}. {b}" for i, b in enumerate(topic["beats"])),
        encoding="utf-8",
    )
    meta = {
        "date": today,
        "slug": topic["slug"],
        "wiki_title": wiki["title"],
        "wiki_url": wiki.get("url"),
        "outlier_id": chosen_outlier.get("id"),
        "outlier_channel": chosen_outlier["channel"],
        "outlier_multiple": chosen_outlier["outlier"],
        "outlier_views": chosen_outlier["views"],
        "outlier_median": chosen_outlier["median"],
        "outlier_formula": chosen_outlier.get("formula"),
        "writer": topic.get("writer"),
        "duration_s": round(dur, 2),
        "size_bytes": size_bytes,
        "best_hook_score": scores.get("best_hook_score"),
        "yt_title": topic.get("yt_title"),
        "scores": scores,
    }
    (OUT / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    log.append({
        "date": today,
        "slug": topic["slug"],
        "wiki_title": wiki["title"],
        "outlier_id": chosen_outlier.get("id"),
        "outlier_channel": chosen_outlier["channel"],
        "outlier_multiple": chosen_outlier["outlier"],
        "duration_s": round(dur, 2),
        "best_hook_score": scores.get("best_hook_score"),
    })
    LOG_PATH.write_text(json.dumps(log[-365:], indent=2), encoding="utf-8")
    print(f"REEL_READY: {final_mp4} | topic={wiki['title']} | outlier={chosen_outlier['outlier']}x ({chosen_outlier['channel']}) | dur={dur:.2f}s | bytes={size_bytes:,}")


if __name__ == "__main__":
    main()
