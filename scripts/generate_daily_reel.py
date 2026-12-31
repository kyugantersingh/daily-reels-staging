"""Daily Cloud Instagram Reel Generator for Chapter ZeroBear.
Runs in GitHub Actions (no PC required) at 12:30 UTC (6:00 PM IST).
Uses the bundled ig-* / yt-* scoring & linting tools, free edge-tts neural narration,
Wikimedia Commons public-domain imagery (with cinematic procedural backdrop fallback),
ambient soundtrack synthesis, Pillow kinetic captions, and FFmpeg (-14 LUFS, 1080x1920)."""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import math
import os
import random
import re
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

W, H, FPS = 1080, 1920, 30
SR = 48000

# Curated verified fallback bank (used if GEMINI_API_KEY is unset or unavailable)
TOPIC_BANK = [
    {
        "slug": "theog-1946-first-democracy",
        "eyebrow": "UNTOLD INDIAN HISTORY  •  1946",
        "hooks": [
            "India's first democratic state wasn't declared in 1947. It happened in a tiny Himalayan town.",
            "Two years before the princely states merged, one small Himachal town voted itself free.",
            "Almost nobody knows which Indian kingdom became the very first democracy in 1946.",
        ],
        "beats": [
            "India's first democratic state wasn't declared in 1947. It happened in a tiny Himalayan town.",
            "In 1926, heavy taxes and unpaid forced labor pushed the people of Theog past their breaking point.",
            "By 1927, the Praja Mandal movement had ignited resistance in the hills near Shimla.",
            "Twenty years later, on August 16, 1946, Theog became the first princely state in India to declare popular rule.",
            "One small town proved democracy could begin long before the map was redrawn.",
        ],
        "wiki_query": "Shimla hills mountains historic",
        "caption": "India's first democratic princely state started in the hills of Theog in August 1946, a full year before independence.\n\nHistory remembers the big capitals, yet it was a small Himalayan movement built over twenty years that proved people could govern themselves first.\n\nDid you learn this in school? Tell me below.\n\n#indianhistory #himachalpradesh #theog #untoldhistory #shorts",
        "yt_title": "India's First Democracy Started in a Tiny Himalayan Town",
        "yt_thumb": "BEFORE 1947",
    },
    {
        "slug": "voyager-golden-record",
        "eyebrow": "SPACE EXPLORATION  •  1977",
        "hooks": [
            "There is a 12-inch gold disc flying 15 billion miles from Earth right now.",
            "NASA launched a playlist into interstellar space in 1977 and expected it to survive a billion years.",
            "Humanity sent one message outside our solar system. Here is what we put inside.",
        ],
        "beats": [
            "There is a 12-inch gold disc flying 15 billion miles from Earth right now.",
            "In 1977, Carl Sagan's team bolted a gold-plated copper record onto both Voyager spacecraft.",
            "It carries greetings in 55 languages, thunder, a heartbeat, and music from Bach to Indian classical vocalist Kesarbai Kerkar.",
            "Even the cover is engraved with playback instructions etched in simple physics.",
            "Long after our oceans change, that tiny gold disc will still be carrying our voices into the dark.",
        ],
        "wiki_query": "Voyager Golden Record NASA",
        "caption": "Two 12-inch gold-plated copper discs are drifting beyond our solar system right now, carrying greetings in 55 languages and Indian classical music by Kesarbai Kerkar.\n\nLaunched in 1977, NASA's Voyager Golden Record was designed to outlive almost everything on Earth.\n\nWhich single song would you add to the next one? Comment below.\n\n#voyager #spacehistory #nasa #sciencefacts #astronomy",
        "yt_title": "The Gold Record Flying 15 Billion Miles From Earth",
        "yt_thumb": "STILL FLYING",
    },
    {
        "slug": "ramanujan-1729-taxicab",
        "eyebrow": "MATHEMATICS  •  1918",
        "hooks": [
            "In 1918, a dying mathematician heard a boring taxi number and turned it into a legend.",
            "GH Hardy called taxi number 1729 dull. Ramanujan solved it in less than two seconds.",
            "Why do mathematicians still obsess over the number 1729?",
        ],
        "beats": [
            "In 1918, a dying mathematician heard a boring taxi number and turned it into a legend.",
            "Visiting Srinivasa Ramanujan in a London clinic, G.H. Hardy mentioned he arrived in cab number 1729 and called it dull.",
            "Ramanujan replied instantly that 1729 is actually a remarkable number.",
            "It is the smallest positive integer that can be written as the sum of two cubes in two different ways.",
            "One cubed plus twelve cubed, or nine cubed plus ten cubed. Genius never takes a day off.",
        ],
        "wiki_query": "Srinivasa Ramanujan portrait",
        "caption": "Cab number 1729 sounded ordinary to G.H. Hardy. Srinivasa Ramanujan saw two completely different pairs of cubes in an instant: 1^3 + 12^3 and 9^3 + 10^3.\n\nIt remains the most famous taxicab number in mathematics.\n\nSave this for your next trivia night.\n\n#ramanujan #mathematics #indianhistory #genius #sciencefacts",
        "yt_title": "Why Mathematicians Still Obsess Over 1729",
        "yt_thumb": "CAB 1729",
    },
    {
        "slug": "jantar-mantar-samrat-yantra",
        "eyebrow": "ANCIENT ASTRONOMY  •  1734",
        "hooks": [
            "India built a stone sundial in 1734 accurate to two seconds without a single gear.",
            "Before atomic clocks, Jaipur told time using a 27-meter shadow moving across marble.",
            "This 300-year-old marble monument still reads solar time more cleanly than most wristwatches.",
        ],
        "beats": [
            "India built a stone sundial in 1734 accurate to two seconds without a single gear.",
            "Maharaja Sawai Jai Singh II commissioned the Samrat Yantra inside Jaipur's Jantar Mantar.",
            "Rising 27 meters high, its curved marble quadrants catch a shadow moving at roughly four meters every hour.",
            "Even today, you can literally watch the seconds crawl across carved stone.",
            "Pure geometry, sunlight, and patience engineered to outlast three centuries.",
        ],
        "wiki_query": "Samrat Yantra Jantar Mantar Jaipur",
        "caption": "Built in 1734 with stone, marble, and sunlight alone, Jaipur's Samrat Yantra measures local solar time to within about two seconds.\n\nAt 27 meters tall, it remains the world's largest stone sundial.\n\nHave you ever visited Jantar Mantar? Drop a comment.\n\n#jantarmantar #jaipur #astronomy #indianarchitecture #historyfacts",
        "yt_title": "India's 1734 Stone Sundial Accurate to 2 Seconds",
        "yt_thumb": "NO GEARS",
    },
    {
        "slug": "apollo-11-memory-size",
        "eyebrow": "COMPUTING HISTORY  •  1969",
        "hooks": [
            "Your phone charger holds more logic than the computer that landed humans on the Moon.",
            "Apollo 11 navigated 384,000 kilometers to the Moon with 72 kilobytes of memory.",
            "In 1969, astronauts landed on the Moon with less memory than a single blurry meme.",
        ],
        "beats": [
            "Apollo 11 navigated 384,000 kilometers to the Moon with 72 kilobytes of memory.",
            "The Apollo Guidance Computer had roughly 4 kilobytes of erasable RAM and 72 kilobytes of fixed rope memory.",
            "Workers literally wove copper wires through magnetic rings by hand to store the flight code.",
            "Margaret Hamilton's team designed it to shed low-priority tasks mid-landing instead of crashing.",
            "Big results rarely wait for bigger tools. They wait for clearer engineering.",
        ],
        "wiki_query": "Apollo Guidance Computer MIT",
        "caption": "The Apollo Guidance Computer helped land humans on the Moon with around 4 KB of erasable RAM and 72 KB of fixed magnetic rope memory.\n\nEvery line of flight software mattered when there was no room for bloat.\n\nWhat's the smallest tool that gave you the biggest result?\n\n#apollo11 #computerscience #nasa #spacehistory #engineering",
        "yt_title": "Landing on the Moon With 72 KB of Memory",
        "yt_thumb": "72 KB ONLY",
    },
    {
        "slug": "library-of-ashurbanipal",
        "eyebrow": "ANCIENT HISTORY  •  668 BCE",
        "hooks": [
            "The world's oldest surviving books survived a fire that was meant to destroy them.",
            "Most ancient libraries burned to ash. This one was baked into permanence.",
            "When Nineveh burned in 612 BCE, the fire accidentally saved 30,000 stories.",
        ],
        "beats": [
            "The world's oldest surviving books survived a fire that was meant to destroy them.",
            "King Ashurbanipal gathered tens of thousands of clay tablets inside his library at Nineveh.",
            "When invaders burned the palace in 612 BCE, the parchment vanished forever.",
            "Yet the flames baked the wet clay tablets hard like ceramic bricks, preserving epics like Gilgamesh for 2,600 years.",
            "Sometimes the fire meant to erase a story is the exact thing that makes it permanent.",
        ],
        "wiki_query": "Cuneiform tablet British Museum",
        "caption": "When Nineveh burned in 612 BCE, the flames destroyed wood and papyrus — yet baked King Ashurbanipal's clay tablets hard like stone.\n\nThat single accident preserved around 30,000 fragments, including the Epic of Gilgamesh.\n\nFollow for one untold story every evening.\n\n#ancienthistory #archaeology #books #historyfacts #storytelling",
        "yt_title": "The Fire That Accidentally Saved 30,000 Books",
        "yt_thumb": "2,600 YEARS",
    },
    {
        "slug": "isro-first-rocket-bicycle",
        "eyebrow": "SPACE HISTORY  •  1963",
        "hooks": [
            "India's space program moved its first rocket nose cone on the back of a bicycle.",
            "Before Mars and the Moon, India's scientists built rockets inside a coastal church.",
            "Every world-class mission starts looking much smaller than the movies admit.",
        ],
        "beats": [
            "India's space program moved its first rocket nose cone on the back of a bicycle.",
            "In 1963, scientists in Thumba, Kerala assembled India's first sounding rocket near St. Mary Magdalene Church.",
            "Equipment rolled across the sand by bicycle and bullock cart because there was no heavy launch infrastructure yet.",
            "Six decades later, that same program landed Chandrayaan-3 near the Moon's south pole.",
            "You do not need a perfect studio to launch something historic.",
        ],
        "wiki_query": "Thumba Equatorial Rocket Launching Station",
        "caption": "In November 1963, parts of India's first sounding rocket were wheeled to the Thumba launch pad by bicycle.\n\nSixty years later, ISRO reached the Moon's south pole with Chandrayaan-3. Humility plus persistence scales further than hype.\n\nTag someone building something from scratch.\n\n#isro #indianhistory #spaceexploration #chandrayaan3 #motivation",
        "yt_title": "From a Bicycle to the Moon's South Pole",
        "yt_thumb": "INDIA 1963",
    },
    {
        "slug": "kalka-shimla-102-tunnels",
        "eyebrow": "ENGINEERING  •  1903",
        "hooks": [
            "A mountain railway in Himachal was built with 102 tunnels and zero modern tunnel drills.",
            "In 1903, engineers carved 96 kilometers up the Himalayas into 864 bridges.",
            "This narrow-gauge train climbs 1,400 meters up the Shimla hills at walking speed.",
        ],
        "beats": [
            "A mountain railway in Himachal was built with 102 tunnels and zero modern tunnel drills.",
            "Opened in 1903, the Kalka-Shimla line winds 96 kilometers from the plains into the deodar forests of Solan and Shimla.",
            "Originally built with 107 tunnels, 102 remain active alongside more than 800 graceful stone-arch bridges.",
            "In 2008, UNESCO listed the entire route as a World Heritage engineering marvel.",
            "Proof that moving slower through hard terrain lets you build things that last forever.",
        ],
        "wiki_query": "Kalka Shimla Railway bridge",
        "caption": "Opened in 1903, the Kalka-Shimla Railway climbs from Kalka through Solan up to Shimla across 102 surviving tunnels and over 800 bridges.\n\nUNESCO recognized it in 2008 as a World Heritage mountain railway.\n\nHave you ever ridden the toy train? Comment your favorite station.\n\n#himachalpradesh #solan #shimla #engineering #kalkashimla",
        "yt_title": "102 Tunnels Carved Into the Himalayas in 1903",
        "yt_thumb": "102 TUNNELS",
    },
]


def load_log() -> list[dict]:
    if LOG_PATH.exists():
        try:
            return json.loads(LOG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


def pick_topic_with_gemini(used_slugs: set[str]) -> dict | None:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    prompt = f"""Pick ONE astonishing, 100% factually verifiable real-world story for a 35-42 second English Instagram Reel (history, science, space, Indian heritage, cinema, or engineering).
Do NOT repeat any of these slugs: {sorted(used_slugs)}.
Return ONLY valid JSON matching this schema (no markdown fences):
{{
  "slug": "short-kebab-slug",
  "eyebrow": "CATEGORY  •  YEAR",
  "hooks": ["hook 1 (max 15 words, specific & punchy)", "hook 2", "hook 3"],
  "beats": ["spoken beat 1 (matches best hook)", "beat 2", "beat 3", "beat 4", "closing punchy beat 5"],
  "wiki_query": "2-4 words for Wikimedia Commons archival photo",
  "caption": "Strong first line under 120 chars, blank line, 2 concise sentences, one question CTA, blank line, 5 lowercase hashtags max",
  "yt_title": "Under 55 chars curiosity title",
  "yt_thumb": "2-3 WORD THUMB"
}}"""
    models = ["gemini-2.5-flash", "gemini-2.0-flash"]
    for model in models:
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
            if obj.get("slug") and obj.get("beats") and obj.get("hooks") and obj["slug"] not in used_slugs:
                obj["source"] = model
                return obj
        except Exception as e:
            print(f"[gemini:{model}] fallback: {e}", file=sys.stderr)
    return None


def pick_topic(log: list[dict]) -> dict:
    used = {entry.get("slug", "") for entry in log}
    gem = pick_topic_with_gemini(used)
    if gem:
        return gem
    available = [t for t in TOPIC_BANK if t["slug"] not in used]
    chosen = dict(available[0] if available else random.choice(TOPIC_BANK))
    chosen["source"] = "curated_bank"
    return chosen


def run_tool(rel_path: str, args: list[str]) -> tuple[int, str]:
    p = TOOLS / rel_path
    if not p.exists():
        return -1, ""
    r = subprocess.run([sys.executable, str(p), *args], capture_output=True, text=True, timeout=20)
    return r.returncode, (r.stdout + ("\n" + r.stderr if r.stderr else "")).strip()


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
                    if h.lower().startswith(frag[:24]):
                        best_hook = h
                        break
    topic["beats"][0] = best_hook
    scores["best_hook_score"] = best_num

    # Clean script & caption with humanize.py
    script_raw = "\n\n".join(topic["beats"])
    s_raw = OUT / "script_raw.txt"
    s_clean = OUT / "script_clean.txt"
    s_raw.write_text(script_raw, encoding="utf-8")
    run_tool("ig-human/humanize.py", [str(s_raw), "--out", str(s_clean)])
    if s_clean.exists() and s_clean.read_text(encoding="utf-8").strip():
        cleaned_lines = [ln.strip() for ln in s_clean.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if len(cleaned_lines) >= 3:
            topic["beats"] = cleaned_lines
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


def fetch_wikimedia_image(query: str, dest: Path) -> bool:
    try:
        headers = {"User-Agent": "DailyReelStudio/1.0 (Educational History Reels)"}
        params = urllib.parse.urlencode({
            "action": "query", "format": "json", "list": "search",
            "srsearch": f"{query} filetype:bitmap", "srnamespace": "6", "srlimit": "6",
        })
        req = urllib.request.Request(f"https://commons.wikimedia.org/w/api.php?{params}", headers=headers)
        with urllib.request.urlopen(req, timeout=15) as r:
            res = json.loads(r.read().decode("utf-8"))
        for it in res.get("query", {}).get("search", []):
            ip = urllib.parse.urlencode({
                "action": "query", "format": "json", "titles": it["title"],
                "prop": "imageinfo", "iiprop": "url|size|mime", "iiurlwidth": "1200",
            })
            ireq = urllib.request.Request(f"https://commons.wikimedia.org/w/api.php?{ip}", headers=headers)
            with urllib.request.urlopen(ireq, timeout=15) as ir:
                page = next(iter(json.loads(ir.read().decode("utf-8")).get("query", {}).get("pages", {}).values()), {})
            ii = (page.get("imageinfo") or [{}])[0]
            if ii.get("mime") in ("image/jpeg", "image/png") and ii.get("width", 0) >= 500:
                dl = urllib.request.Request(ii.get("thumburl") or ii.get("url"), headers=headers)
                with urllib.request.urlopen(dl, timeout=20) as dr:
                    dest.write_bytes(dr.read())
                return True
    except Exception as e:
        print(f"[wikimedia] fallback to procedural backdrop: {e}", file=sys.stderr)
    return False


def find_font(bold: bool = True, serif: bool = False) -> str:
    candidates = []
    if serif and bold:
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
            "C:/Windows/Fonts/georgiab.ttf",
            "C:/Windows/Fonts/palab.ttf",
        ]
    elif bold:
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
        ]
    else:
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "C:/Windows/Fonts/georgia.ttf",
            "C:/Windows/Fonts/arial.ttf",
        ]
    for c in candidates:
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
    """Warm cinematic low-passed D-minor ambient drone pad (subtle, -24 dB under VO)."""
    n = int(SR * (duration_s + 1.0))
    t = np.arange(n, dtype=np.float32) / SR
    freqs = [73.42, 110.00, 146.83, 174.61, 220.00]
    sig = np.zeros(n, dtype=np.float32)
    for idx, f in enumerate(freqs):
        lfo = 0.72 + 0.28 * np.sin(2 * math.pi * (0.07 + idx * 0.019) * t + idx)
        sig += (0.22 / (idx + 1) ** 0.55) * lfo * np.sin(2 * math.pi * f * t)
    # Soft fade in & out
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


def build_backdrop(wiki_img: Path | None, seed: int) -> Image.Image:
    """Create a rich dark chiaroscuro 1080x1920 vertical canvas with vintage archival blend."""
    rng = random.Random(seed)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    nx = (xx - W / 2) / (W / 2)
    ny = (yy - H * 0.42) / (H / 2)
    r = np.sqrt(nx * nx + ny * ny)
    bg = np.zeros((H, W, 3), dtype=np.float32)
    # Midnight obsidian -> warm amber spotlight center
    spot = np.exp(-(r ** 2) / 0.65)
    bg[..., 0] = 10 + 46 * spot
    bg[..., 1] = 8 + 30 * spot
    bg[..., 2] = 12 + 16 * spot
    canvas = Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8), "RGB")

    if wiki_img and wiki_img.exists():
        photo = Image.open(wiki_img).convert("RGB")
        # Cover-crop to 1080x1920
        pw, ph = photo.size
        target_ratio = W / H
        if pw / ph > target_ratio:
            nw = int(ph * target_ratio)
            photo = photo.crop(((pw - nw) // 2, 0, (pw + nw) // 2, ph))
        else:
            nh = int(pw / target_ratio)
            photo = photo.crop((0, (ph - nh) // 2, pw, (ph + nh) // 2))
        photo = photo.resize((W, H), Image.Resampling.LANCZOS)
        # Warm antique documentary grade
        photo = ImageEnhance.Color(photo).enhance(0.55)
        photo = ImageEnhance.Contrast(photo).enhance(1.18)
        photo = ImageEnhance.Brightness(photo).enhance(0.46)
        canvas = Image.blend(canvas, photo, 0.72)

    # Dark vignette + soft golden bokeh particles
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
    """Render one crisp 1080x1920 vertical cinema frame card (safe zones respected)."""
    im = base_bg.copy().convert("RGBA")
    # Subtle Ken Burns crop variation per beat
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

    # Outer cinema brass frame
    pad = 58
    d.rectangle([pad, 150, W - pad, H - 230], outline=(232, 193, 112, 95), width=2)
    # Center translucent readability panel
    d.rounded_rectangle([84, 620, W - 84, 1320], radius=34, fill=(10, 8, 10, 162), outline=(232, 193, 112, 90), width=2)

    f_eye = load_pil_font(28, bold=True, serif=False)
    f_num = load_pil_font(34, bold=True, serif=True)
    f_main = load_pil_font(58 if idx == 0 else 50, bold=True, serif=True)
    f_foot = load_pil_font(24, bold=False, serif=False)

    # Top eyebrow
    eb = eyebrow.upper()
    eb_w = d.textbbox((0, 0), eb, font=f_eye)[2]
    d.text(((W - eb_w) // 2, 224), eb, font=f_eye, fill=gold_soft)
    # Hairline gold rule under eyebrow
    d.line([(W // 2 - 140, 274), (W // 2 + 140, 274)], fill=(232, 193, 112, 165), width=2)

    # Beat counter badge
    tag = f"{idx + 1:02d} / {total:02d}"
    tw = d.textbbox((0, 0), tag, font=f_num)[2]
    d.text(((W - tw) // 2, 668), tag, font=f_num, fill=gold)

    # Main kinetic text block centered cleanly inside 9:16 safe area
    lines = wrap_text(d, beat_text, f_main, W - 230)
    line_h = 74 if idx == 0 else 66
    block_h = len(lines) * line_h
    y = 970 - block_h // 2
    for ln in lines:
        lw = d.textbbox((0, 0), ln, font=f_main)[2]
        # Crisp shadow
        d.text(((W - lw) // 2 + 3, y + 4), ln, font=f_main, fill=(0, 0, 0, 210))
        d.text(((W - lw) // 2, y), ln, font=f_main, fill=ivory)
        y += line_h

    # Subtle bottom brand mark & progress bar
    brand = "CHAPTER ZEROBEAR"
    bw = d.textbbox((0, 0), brand, font=f_foot)[2]
    d.text(((W - bw) // 2, H - 305), brand, font=f_foot, fill=gold_soft)
    bar_x0, bar_x1, bar_y = 140, W - 140, H - 260
    d.rectangle([bar_x0, bar_y, bar_x1, bar_y + 6], fill=(232, 193, 112, 70))
    fill_x = bar_x0 + int((bar_x1 - bar_x0) * ((idx + 1) / total))
    d.rectangle([bar_x0, bar_y, fill_x, bar_y + 6], fill=gold)

    merged = Image.alpha_composite(im, overlay).convert("RGB")
    merged.save(dest_png, quality=95)


def build_video(topic: dict) -> Path:
    beats = topic["beats"]
    vo_files, durs = [], []
    for i, text in enumerate(beats):
        mp3 = OUT / f"beat_{i:02d}.mp3"
        asyncio.run(synth_voice_edge(text, mp3))
        d = probe_duration(mp3) + 0.32
        vo_files.append(mp3)
        durs.append(d)

    wiki_img = OUT / "wiki_bg.jpg"
    has_img = fetch_wikimedia_image(topic.get("wiki_query", topic["slug"].replace("-", " ")), wiki_img)
    base_bg = build_backdrop(wiki_img if has_img else None, seed=hash(topic["slug"]) & 0xFFFF)

    # Render each beat segment clip (Ken Burns subtle zoom + crossfade-ready clean cut)
    seg_mp4s = []
    for i, (text, dur, mp3) in enumerate(zip(beats, durs, vo_files)):
        png = OUT / f"card_{i:02d}.png"
        render_beat_card(base_bg, topic["eyebrow"], text, i, len(beats), png)
        seg = OUT / f"seg_{i:02d}.mp4"
        frames = max(15, int(math.ceil(dur * FPS)))
        zoom_expr = f"min(zoom+0.0008,1.06)"
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-loop", "1", "-t", f"{dur:.3f}", "-i", str(png),
            "-i", str(mp3),
            "-filter_complex",
            f"[0:v]zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS},format=yuv420p[v];"
            f"[1:a]apad=pad_dur=0.35,aresample={SR}[a]",
            "-map", "[v]", "-map", "[a]",
            "-t", f"{dur:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-c:a", "aac", "-b:a", "160k", "-ac", "1",
            str(seg),
        ]
        subprocess.run(cmd, check=True)
        seg_mp4s.append(seg)

    # Concat segments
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
        "-i", str(vo_video),
        "-i", str(amb_wav),
        "-filter_complex",
        "[0:a]volume=1.0[vo];[1:a]volume=0.32[bg];[vo][bg]amix=inputs=2:duration=first:normalize=0,"
        "loudnorm=I=-14:TP=-1.5:LRA=11[aout]",
        "-map", "0:v", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-c:a", "aac", "-b:a", "160k", "-ar", str(SR),
        "-shortest",
        str(final_mp4),
    ], check=True)
    return final_mp4


def main():
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d")
    log = load_log()
    topic = pick_topic(log)
    scores = run_skill_checks(topic)
    final_mp4 = build_video(topic)
    dur = probe_duration(final_mp4)
    size_bytes = final_mp4.stat().st_size

    (OUT / "caption.txt").write_text(topic["caption"], encoding="utf-8")
    (OUT / "script.md").write_text(
        f"# {topic['slug']}\n\n**Eyebrow:** {topic['eyebrow']}\n**Source:** {topic.get('source')}\n\n"
        + "\n\n".join(f"{i+1}. {b}" for i, b in enumerate(topic["beats"])),
        encoding="utf-8",
    )
    meta = {
        "date": today,
        "slug": topic["slug"],
        "eyebrow": topic["eyebrow"],
        "source": topic.get("source"),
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
        "source": topic.get("source"),
        "duration_s": round(dur, 2),
        "best_hook_score": scores.get("best_hook_score"),
    })
    LOG_PATH.write_text(json.dumps(log[-365:], indent=2), encoding="utf-8")
    print(f"REEL_READY: {final_mp4} | slug={topic['slug']} | dur={dur:.2f}s | bytes={size_bytes:,} | hook={scores.get('best_hook_score')}")


if __name__ == "__main__":
    main()
