#!/usr/bin/env python3
"""docu.py - turn a scene table into a narrated rough cut.

    docu.py init  <folder>              new project with an example scenes.json
    docu.py check <folder>              lint scenes.json before spending anything
    docu.py prompts <folder>            write out/prompts.md, one prompt per missing picture
    docu.py voice <folder> [--estimate] narrate; only changed sentences are paid for again
    docu.py stock <folder> [--only 3,7] search Pixabay and Wikimedia Commons, build a contact sheet
    docu.py pick  <folder> 7 b          download candidate b into media/07.* and log its licence
    docu.py status <folder>             what each scene still needs
    docu.py build <folder> [--draft]    assemble out/rough.mp4, subs.srt and credits.txt
    docu.py pace <rea-video folder> [project]   cutting rhythm of a reference video, beside your own

Needs Python 3.10+, Pillow, and ffmpeg/ffprobe on PATH. API keys are read from environment
variables only. They are never written to the project or printed.
"""
import argparse, base64, concurrent.futures as cf, hashlib, html, json, os, re, shutil, subprocess
import sys, tempfile, textwrap, urllib.error, urllib.parse, urllib.request, wave
from pathlib import Path

CONFIG = Path.home() / ".claude" / "youtube" / "docu.json"
IMG, VID = {".jpg", ".jpeg", ".png", ".webp"}, {".mp4", ".mov", ".webm", ".mkv", ".ogv", ".m4v"}
TYPES = {"ai_clip", "ai_image", "stock", "archive", "graphic"}
UA = {"User-Agent": "yt-docu/1.0"}
STOCK_HOSTS = ("pixabay.com", "wikimedia.org")
RATE, WPM = 48000, 160
VERSION = 1  # raise when the look of a rendered scene changes, so old scenes are not reused
FREE_LICENCE = re.compile(r"^(public domain|pd\b|cc0|cc[ -]by(-sa)?[ -]\d)", re.I)


class Problem(Exception):
    """A message for the user, shown without a traceback."""


# ---------- project ----------
def load(folder):
    p = Path(folder)
    f = p / "scenes.json"
    if not f.exists():
        raise Problem(f"No scenes.json in {p}. Run: docu.py init {p}")
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise Problem(f"scenes.json is not valid JSON: line {e.lineno}, {e.msg}")
    if not d.get("scenes"):
        raise Problem("scenes.json has no scenes")
    for s in ("media", "stock", "voice", "credits", "out"):
        (p / s).mkdir(exist_ok=True)
    return p, d


def media_for(p, n):
    hits = [f for f in sorted((p / "media").glob(f"{n:02d}.*")) if f.suffix.lower() in IMG | VID]
    if len(hits) > 1:
        raise Problem(f"Scene {n} has several files in media/: {', '.join(h.name for h in hits)}. Keep one.")
    return hits[0] if hits else None


def sentences(d):
    """Scenes are cut mid-sentence, but a voice sounds wrong if it is. Narrate whole sentences."""
    groups, cur = [], []
    for n, s in enumerate(d["scenes"], 1):
        cur.append(n)
        if re.search(r"[.?!…][\"'”’)]*$", s["say"].strip()):
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    return [(g, " ".join(d["scenes"][n - 1]["say"].strip() for n in g)) for g in groups]


def run(cmd):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise Problem(f"{Path(str(cmd[0])).name} failed:\n" + "\n".join(r.stderr.strip().splitlines()[-6:]))
    return r.stdout


def duration(f):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f]).strip())


# ---------- init / check / prompts / status ----------
def cmd_init(a):
    p = Path(a.folder)
    if (p / "scenes.json").exists():
        raise Problem(f"{p}/scenes.json already exists. Nothing was changed.")
    p.mkdir(parents=True, exist_ok=True)
    shutil.copy(Path(__file__).parent.parent / "assets" / "scenes.example.json", p / "scenes.json")
    load(p)
    print(f"Created {p}. Edit scenes.json, then run: docu.py check {p}")


def cmd_check(a):
    p, d = load(a.folder)
    bad, warn, still = [], [], 0
    for n, s in enumerate(d["scenes"], 1):
        w = len(s.get("say", "").split())
        sec = w / WPM * 60
        if not w:
            bad.append(f"scene {n}: no narration in 'say'")
        if s.get("type") not in TYPES:
            bad.append(f"scene {n}: type must be one of {', '.join(sorted(TYPES))}")
        if sec > 7:
            warn.append(f"scene {n}: about {sec:.0f}s on one picture, split it")
        if len(s.get("on_screen", "").split()) > 5:
            warn.append(f"scene {n}: on-screen text is over 5 words")
        if s.get("type") in ("stock", "archive") and not s.get("query"):
            bad.append(f"scene {n}: {s['type']} needs a 'query' to search for")
        if s.get("type") in ("ai_clip", "ai_image", "graphic") and not s.get("image"):
            bad.append(f"scene {n}: {s['type']} needs an 'image' description")
        still = still + 1 if s.get("type") in ("ai_image", "archive") else 0
        if still == 4:
            warn.append(f"scenes {n-3}-{n}: four stills in a row, put a clip or graphic between them")
    src = d.get("sources") or []
    if not src:
        bad.append("no 'sources': every number in the script needs one")
    for s in src:
        if not str(s.get("url", "")).startswith("http"):
            bad.append(f"source without a link: {s.get('fact', '?')}")
        if s.get("status") == "unverified":
            warn.append(f"unverified fact: {s.get('fact')}")
    words = sum(len(s.get("say", "").split()) for s in d["scenes"])
    print(f"{len(d['scenes'])} scenes, {words} words, about {words/WPM:.1f} min at {WPM} words/min")
    for x in bad:
        print("  FIX  ", x)
    for x in warn:
        print("  LOOK ", x)
    print("Ready for voice." if not bad else f"{len(bad)} thing(s) to fix first.")
    return 1 if bad else 0


def cmd_prompts(a):
    p, d = load(a.folder)
    style = d.get("style", "photorealistic documentary still, natural light, 35mm lens, 16:9")
    out, count = [f"# Prompts: {d.get('title','')}\n"], 0
    for n, s in enumerate(d["scenes"], 1):
        if s["type"] not in ("ai_clip", "ai_image") or media_for(p, n):
            continue
        count += 1
        ext = "mp4" if s["type"] == "ai_clip" else "png"
        out.append(f"## {n:02d} - save as media/{n:02d}.{ext}\n\n**Image**\n\n```\n{s['image']}, {style}, no text, no logo\n```\n")
        if s["type"] == "ai_clip":
            out.append(f"**Motion** (image-to-video, from the approved image)\n\n```\n{s.get('motion','slow push-in')}\n```\n")
    (p / "out" / "prompts.md").write_text("\n".join(out), encoding="utf-8")
    print(f"{count} prompts written to {p/'out'/'prompts.md'}")


def cmd_status(a):
    p, d = load(a.folder)
    missing = 0
    for n, s in enumerate(d["scenes"], 1):
        m = media_for(p, n)
        missing += not m
        print(f"{n:02d}  {s['type']:<9} {m.name if m else 'MISSING':<10} {s['say'][:70]}")
    t = p / "voice" / "timing.json"
    print(f"\npictures: {len(d['scenes'])-missing}/{len(d['scenes'])}   voice: {'done' if t.exists() else 'not made yet'}")


# ---------- voice ----------
def voice_config():
    if not CONFIG.exists():
        return {"provider": "windows"}
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8-sig")).get("voice", {"provider": "windows"})
    except json.JSONDecodeError as e:
        raise Problem(f"{CONFIG} is not valid JSON: line {e.lineno}, {e.msg}")


def key(name):
    v = os.environ.get(name)
    if not v and os.name == "nt":  # set with setx after this terminal was opened
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                v = winreg.QueryValueEx(k, name)[0]
        except OSError:
            v = None
    if not v:
        raise Problem(f"The API key {name} is not set on this machine. See references/setup.md.")
    return v


def fetch(req, cap=300_000_000):
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            b = r.read(cap + 1)
    except urllib.error.HTTPError as e:
        host = urllib.parse.urlsplit(e.url).netloc
        raise Problem(f"{host} answered {e.code}: {e.read(400).decode('utf-8','replace')}")
    except (urllib.error.URLError, TimeoutError) as e:
        raise Problem(f"Could not reach the service: {getattr(e,'reason',e)}")
    if len(b) > cap:
        raise Problem("File is larger than 300 MB, pick another one")
    return b


def post(url, headers, body):
    return fetch(urllib.request.Request(url, json.dumps(body).encode(), {**UA, "Content-Type": "application/json", **headers}))


def fill(x, text, k):
    if isinstance(x, dict):
        return {a: fill(b, text, k) for a, b in x.items()}
    if isinstance(x, list):
        return [fill(b, text, k) for b in x]
    return x.replace("${KEY}", k).replace("${TEXT}", text) if isinstance(x, str) else x


def speak(cfg, text, dst):
    """Write narration for one sentence to dst (any format ffmpeg reads)."""
    pr = cfg.get("provider", "windows")
    if pr == "elevenlabs":
        vid = urllib.parse.quote(cfg["voice_id"], safe="")
        dst.write_bytes(post(f"{cfg.get('base_url','https://api.elevenlabs.io')}/v1/text-to-speech/{vid}?output_format=mp3_44100_128",
                             {"xi-api-key": key(cfg.get("key_env", "ELEVENLABS_API_KEY"))},
                             {"text": text, "model_id": cfg.get("model", "eleven_multilingual_v2")}))
    elif pr == "openai":
        dst.write_bytes(post(f"{cfg.get('base_url','https://api.openai.com')}/v1/audio/speech",
                             {"Authorization": "Bearer " + key(cfg.get("key_env", "OPENAI_API_KEY"))},
                             {"model": cfg.get("model", "gpt-4o-mini-tts"), "voice": cfg["voice_id"], "input": text, "response_format": "mp3"}))
    elif pr == "http":
        k = key(cfg["key_env"]) if cfg.get("key_env") else ""
        raw = post(fill(cfg["url"], text, k), fill(cfg.get("headers", {}), text, k), fill(cfg["body"], text, k))
        path = cfg.get("json_path")
        if path:  # e.g. "data.audio": base64 audio, or a link to it
            v = json.loads(raw)
            for part in path.split("."):
                v = v[int(part)] if isinstance(v, list) else v[part]
            raw = fetch(urllib.request.Request(v, headers=UA)) if v.startswith("http") else base64.b64decode(v)
        dst.write_bytes(raw)
    elif pr == "windows":
        with tempfile.TemporaryDirectory() as t:
            src, ps = Path(t, "t.txt"), Path(t, "s.ps1")
            src.write_text(text, encoding="utf-8")
            ps.write_text("param($i,$o,$v)\nAdd-Type -AssemblyName System.Speech\n$s=New-Object System.Speech.Synthesis.SpeechSynthesizer\n"
                          "if($v){$s.SelectVoice($v)}\n$s.SetOutputToWaveFile($o)\n$s.Speak([IO.File]::ReadAllText($i))\n$s.Dispose()\n", encoding="utf-8")
            run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps, src, dst, cfg.get("voice_id", "")])
    else:
        raise Problem(f"Unknown voice provider '{pr}'. Use elevenlabs, openai, http, files or windows.")


def cmd_voice(a):
    p, d = load(a.folder)
    cfg, groups = voice_config(), sentences(d)
    if a.provider:
        cfg = {"provider": a.provider}
    pr = cfg.get("provider", "windows")
    if a.list:
        for i, (_, t) in enumerate(groups, 1):
            print(f"{i:02d}  {t}")
        return
    tag = json.dumps({k: v for k, v in cfg.items() if k != "key_env"}, sort_keys=True)
    jobs = []
    for i, (g, t) in enumerate(groups, 1):
        if pr == "files":
            hit = [f for f in (p / "voice").glob(f"{i:02d}.*") if f.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg", ".flac")]
            if not hit:
                raise Problem(f"Missing voice/{i:02d}.mp3 for: {t}")
            jobs.append((g, t, hit[0]))
        else:
            jobs.append((g, t, p / "voice" / f"cache-{hashlib.sha1((tag+t).encode()).hexdigest()[:16]}.audio"))
    todo = [j for j in jobs if not j[2].exists()]
    chars = sum(len(t) for _, t, _ in todo)
    print(f"provider {pr}: {len(todo)} of {len(jobs)} sentences to make, {chars} characters")
    if a.estimate:
        return
    for _, t, f in todo:
        part = f.with_suffix(".part")
        speak(cfg, t, part)
        part.replace(f)  # a failed call never leaves a half-written sentence in the cache
    gap, clock, scenes = float(d.get("gap", 0.22)), 0.0, []
    with wave.open(str(p / "voice" / "narration.wav"), "wb") as out:
        out.setnchannels(1); out.setsampwidth(2); out.setframerate(RATE)
        for g, t, f in jobs:
            pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-af",
                                  "silenceremove=start_periods=1:start_threshold=-50dB,areverse,silenceremove=start_periods=1:start_threshold=-50dB,areverse",
                                  "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"], capture_output=True)
            if pcm.returncode or not pcm.stdout:
                raise Problem(f"The voice service returned something that is not audio for: {t}\nDelete {f} and try again.")
            out.writeframes(pcm.stdout)
            out.writeframes(b"\0\0" * int(gap * RATE))
            span = len(pcm.stdout) / 2 / RATE + int(gap * RATE) / RATE
            size = [len(d["scenes"][n - 1]["say"]) for n in g]
            for n, c in zip(g, size):
                scenes.append({"scene": n, "start": clock, "end": clock + span * c / sum(size)})
                clock = scenes[-1]["end"]
    texts = [s["say"] for s in d["scenes"]]
    (p / "voice" / "timing.json").write_text(json.dumps({"provider": pr, "texts": texts, "scenes": scenes}, indent=1), encoding="utf-8")
    print(f"narration: {clock:.1f}s, {sum(len(t.split()) for t in texts)/clock*60:.0f} words/min")


# ---------- stock ----------
def pixabay(q, k):
    out = []
    for kind in ("videos/", ""):
        u = f"https://pixabay.com/api/{kind}?" + urllib.parse.urlencode({"key": k, "q": q[:100], "per_page": 4, "safesearch": "true", **({} if kind else {"orientation": "horizontal"})})
        for h in json.loads(fetch(urllib.request.Request(u, headers=UA))).get("hits", []):
            if kind:
                v = max((x for x in h["videos"].values() if x.get("url") and x["width"] <= 2560), key=lambda x: x["width"], default=None)
                if not v:
                    continue
                out.append({"kind": "video", "url": v["url"], "preview": v.get("thumbnail"), "size": f"{v['width']}x{v['height']}"})
            else:
                out.append({"kind": "photo", "url": h["largeImageURL"], "preview": h["webformatURL"], "size": f"{h['imageWidth']}x{h['imageHeight']}"})
            out[-1].update(source="Pixabay", page=h["pageURL"], author=h.get("user", ""), licence="Pixabay Content License")
    return out


def commons(q, width=500, title=None):
    a = {"action": "query", "format": "json", "prop": "imageinfo", "iiprop": "url|extmetadata|mime|size", "iiurlwidth": width}
    a.update({"titles": title} if title else {"generator": "search", "gsrnamespace": 6, "gsrlimit": 12, "gsrsearch": q})
    r = json.loads(fetch(urllib.request.Request("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(a), headers=UA)))
    out = []
    for g in sorted(r.get("query", {}).get("pages", {}).values(), key=lambda g: g.get("index", 0)):
        i = (g.get("imageinfo") or [{}])[0]
        mime, m = i.get("mime", ""), i.get("extmetadata", {})
        plain = lambda x: html.unescape(re.sub(r"<[^>]+>", "", m.get(x, {}).get("value", ""))).strip()
        lic = plain("LicenseShortName")
        if mime not in ("image/jpeg", "image/png", "image/webp", "video/webm", "application/ogg", "video/ogg") or not FREE_LICENCE.match(lic):
            continue
        if i.get("width", 0) < 800:
            continue
        out.append({"kind": "photo" if mime.startswith("image") else "video", "url": i["url"], "big": i.get("thumburl"), "preview": i.get("thumburl"),
                    "size": f"{i['width']}x{i['height']}", "width": i["width"], "title": g["title"], "source": "Wikimedia Commons",
                    "page": i.get("descriptionurl", ""), "author": " ".join(plain("Artist").split())[:80], "licence": lic})
    return out


def font(px):
    from PIL import ImageFont
    for f in ("bahnschrift.ttf", "segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"):
        try:
            return ImageFont.truetype(f, px)
        except OSError:
            pass
    return ImageFont.load_default(px)


def cmd_stock(a):
    from PIL import Image, ImageDraw
    import io
    p, d = load(a.folder)
    only = {int(x) for x in a.only.split(",")} if a.only else None
    try:
        pk = key("PIXABAY_API_KEY")
    except Problem:
        pk = None
        print("PIXABAY_API_KEY is not set: searching Wikimedia Commons only")
    rows = []
    for n, s in enumerate(d["scenes"], 1):
        if (only and n not in only) or (not only and (s["type"] not in ("stock", "archive") or media_for(p, n))) or not s.get("query"):
            continue
        # archive means the real thing, which a generic stock library cannot promise
        found = commons(s["query"])[:6] if s["type"] == "archive" or not pk else pixabay(s["query"], pk)[:5] + commons(s["query"])[:3]
        for l, c in zip("abcdefgh", found):
            c["id"] = l
        (p / "stock" / f"{n:02d}.json").write_text(json.dumps(found, indent=1, ensure_ascii=False), encoding="utf-8")
        rows.append((n, s, found))
        print(f"\nscene {n}: {s['query']}" + ("" if found else "   nothing usable, try simpler words"))
        for c in found:
            print(f"  {c['id']}  {c['kind']:<5} {c['size']:<10} {c['licence']:<24} {c['page']}")
    if not any(f for *_, f in rows):
        return
    W, H = 300, 200
    sheet = Image.new("RGB", (W * max(len(f) for *_, f in rows), (H + 26) * len(rows)), "#111")
    dr = ImageDraw.Draw(sheet)
    for y, (n, s, found) in enumerate(rows):
        dr.text((6, y * (H + 26) + 4), f"{n:02d}  {s['query']}", font=font(16), fill="white")
        for x, c in enumerate(found):
            try:
                im = Image.open(io.BytesIO(fetch(urllib.request.Request(c["preview"], headers=UA), 20_000_000))).convert("RGB")
            except (Problem, OSError, TypeError, ValueError):
                continue
            im.thumbnail((W - 6, H - 4))
            sheet.paste(im, (x * W, y * (H + 26) + 26))
            dr.text((x * W + 6, y * (H + 26) + 30), c["id"], font=font(30), fill="yellow", stroke_width=3, stroke_fill="black")
    sheet.save(p / "stock" / "sheet.jpg", quality=88)
    print(f"\nLook at {p/'stock'/'sheet.jpg'}, then: docu.py pick {p} <scene> <letter>")


def cmd_pick(a):
    p, d = load(a.folder)
    f = p / "stock" / f"{a.scene:02d}.json"
    c = next((c for c in json.loads(f.read_text(encoding="utf-8")) if c["id"] == a.letter), None) if f.exists() else None
    if not c:
        raise Problem(f"Scene {a.scene} has no candidate '{a.letter}'. Run stock first.")
    old = media_for(p, a.scene)
    if old:
        raise Problem(f"media/{old.name} already exists. Move it away first if you want to replace it.")
    url = c["url"]
    if c["source"] == "Wikimedia Commons" and c["kind"] == "photo" and c["width"] > 3840:
        url = commons("", 3840, c["title"])[0]["big"]  # originals can be hundreds of megapixels
    host = urllib.parse.urlsplit(url).hostname or ""
    if not any(host == h or host.endswith("." + h) for h in STOCK_HOSTS):
        raise Problem(f"Refusing to download from an unexpected host: {host}")
    ext = Path(urllib.parse.urlsplit(url).path).suffix.lower()
    if ext not in IMG | VID:
        raise Problem(f"Unsupported file type {ext}")
    dst = p / "media" / f"{a.scene:02d}{ext}"
    dst.write_bytes(fetch(urllib.request.Request(url, headers=UA)))
    # one file per scene, so two picks at the same time cannot lose each other's licence
    (p / "credits" / f"{a.scene:02d}.json").write_text(json.dumps(
        {k: c[k] for k in ("source", "page", "author", "licence")} | {"file": dst.name}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"media/{dst.name}  {dst.stat().st_size/1e6:.1f} MB  {c['licence']}")


# ---------- build ----------
def canvas(src, W, H, dst):
    """Fill the frame, or sit a tall picture on a blurred copy of itself instead of cropping it."""
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    if im.width / im.height >= 1.3:
        im = ImageOps.fit(im, (W, H), Image.LANCZOS)
    else:
        bg = ImageOps.fit(im, (W // 8, H // 8)).filter(ImageFilter.GaussianBlur(10)).resize((W, H))
        bg = ImageEnhance.Brightness(bg).enhance(0.45)
        fg = ImageOps.contain(im, (int(W * .86), int(H * .86)), Image.LANCZOS)
        bg.paste(fg, ((W - fg.width) // 2, (H - fg.height) // 2))
        im = bg
    im.save(dst, quality=93)


def card(n, s, W, H, dst):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (W, H), "#16202c")
    dr = ImageDraw.Draw(im)
    dr.text((W * .06, H * .10), f"SCENE {n:02d}  -  {s['type'].replace('_',' ').upper()}  -  MISSING", font=font(H // 22), fill="#ffb000")
    dr.multiline_text((W * .06, H * .24), "\n".join(textwrap.wrap(s.get("image") or s.get("query") or "", 62)[:7]), font=font(H // 24), fill="white", spacing=H // 60)
    im.save(dst)


def caption(text, W, H, dst):
    """Lower-left label over a soft shadow, so it reads on a bright sky without a box."""
    from PIL import Image, ImageDraw, ImageFilter
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    f, at = font(H // 12), (int(W * .055), int(H * .79))
    ImageDraw.Draw(im).text(at, text, font=f, fill=(0, 0, 0, 255), stroke_width=H // 120)
    im = im.filter(ImageFilter.GaussianBlur(H // 110))
    ImageDraw.Draw(im).text(at, text, font=f, fill="white")
    im.save(dst)


ENTER = {"cut", "fade", "wipe"}
FADE, WIPE = 0.25, 0.7  # seconds: each side of a dip to black; length of a wipe


def enters(d, n):
    """How scene n comes in. n past the end counts as a cut."""
    e = d["scenes"][n - 1].get("enter", "cut") if 1 < n <= len(d["scenes"]) else "cut"
    if e not in ENTER:
        raise Problem(f"Scene {n}: enter must be one of {', '.join(sorted(ENTER))}")
    return e


def render(p, d, n, keep, W, H, fps, tmp):
    """Render keep frames, plus a tail the next scene wipes over when it enters with a wipe."""
    tail = round(WIPE * fps) if enters(d, n + 1) == "wipe" else 0
    frames = keep + tail
    src = media_for(p, n)
    look = {k: d["scenes"][n - 1].get(k) for k in ("type", "image", "query", "on_screen", "move", "start")}
    mark = json.dumps([look, enters(d, n), enters(d, n + 1), keep, W, H, fps, src and [src.name, src.stat().st_size, src.stat().st_mtime_ns], n % 4, VERSION], sort_keys=True)
    note = tmp / f"{n:03d}.txt"
    if note.exists() and note.read_text(encoding="utf-8") == mark:
        return False  # nothing about this scene changed since the last build
    note.unlink(missing_ok=True)
    s, out, inp, m = d["scenes"][n - 1], tmp / f"{n:03d}.mp4", [], media_for(p, n)
    if m and m.suffix.lower() in VID:
        need, start = frames / fps, float(s.get("start", 0))
        have = duration(m) - start
        if have <= 0.2:
            raise Problem(f"Scene {n}: 'start' is past the end of {m.name}")
        slow = min(1.5, max(1.0, need / have))  # stretch a short clip a little, then hold its last frame
        inp = ["-ss", start, "-i", m]
        vf = (f"setpts=(PTS-STARTPTS)*{slow:.4f},fps={fps},scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,"
              f"crop={W}:{H},tpad=stop_mode=clone:stop_duration={need:.3f}")
    else:
        still = tmp / f"{n:03d}.jpg"
        z = {"in": "1+0.08*on/{N}", "out": "1.08-0.08*on/{N}", "left": "1.08", "right": "1.08", "none": "1"}
        move = s.get("move", ["in", "out", "right", "left"][n % 4]) if m else "none"
        if move not in z:
            raise Problem(f"Scene {n}: move must be one of {', '.join(z)}")
        canvas(m, W * 2, H * 2, still) if m else card(n, s, W * 2, H * 2, still)  # 2x so the slow zoom does not shake
        x = {"left": "(iw-iw/zoom)*(1-on/{N})", "right": "(iw-iw/zoom)*on/{N}"}.get(move, "(iw-iw/zoom)/2")
        inp = ["-i", still]
        vf = f"zoompan=z='{z[move]}':x='{x}':y='(ih-ih/zoom)/2':d={frames}:s={W}x{H}:fps={fps}".replace("{N}", str(max(1, frames - 1)))
    graph = f"[0:v]{vf},setsar=1[v]"
    if s.get("on_screen") and (m or s["type"] == "graphic"):
        png = tmp / f"{n:03d}.png"
        caption(s["on_screen"], W, H, png)
        inp += ["-loop", "1", "-framerate", fps, "-t", frames / fps, "-i", png]
        late = min(0.45, frames / fps * 0.2)  # the eye takes in the picture first, then the label
        graph += f";[1:v]format=rgba,fade=in:st={late:.3f}:d=0.25:alpha=1[c];[v][c]overlay=0:0:eof_action=repeat[w]"
    else:
        graph += ";[v]null[w]"
    k = min(round(FADE * fps), keep // 3)
    fx = [f"fade=in:0:{k}"] if enters(d, n) == "fade" else []
    fx += [f"fade=out:{keep-k}:{k}"] if enters(d, n + 1) == "fade" else []
    enc = ["-r", fps, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-video_track_timescale", "90000"]
    graph += f";[w]{','.join(fx + ['format=yuv420p'])}" + ("[o]" if not tail else
             f",split[x][y];[x]trim=end_frame={keep}[o];[y]trim=start_frame={keep},setpts=PTS-STARTPTS[t]")
    run(["ffmpeg", "-v", "error", "-y", *inp, "-filter_complex", graph, "-map", "[o]", "-frames:v", keep, *enc, out]
        + (["-map", "[t]", "-frames:v", tail, *enc, tmp / f"{n:03d}t.mp4"] if tail else []))
    for x in (".jpg", ".png"):
        (tmp / f"{n:03d}{x}").unlink(missing_ok=True)
    note.write_text(mark, encoding="utf-8")
    return True


def wipe(d, n, keep, fps, tmp):
    """Lay scene n over the tail of the scene before it, left to right."""
    if enters(d, n) != "wipe":
        return tmp / f"{n:03d}.mp4"
    out, sec = tmp / f"{n:03d}w.mp4", min(WIPE, keep / fps * 0.6)
    run(["ffmpeg", "-v", "error", "-y", "-i", tmp / f"{n-1:03d}t.mp4", "-i", tmp / f"{n:03d}.mp4", "-filter_complex",
         f"[0:v]settb=1/90000,trim=duration={sec:.4f}[a];[1:v]settb=1/90000[b];[a][b]xfade=transition=wiperight:duration={sec:.4f}:offset=0,format=yuv420p[o]",
         "-map", "[o]", "-frames:v", keep, "-r", fps, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-video_track_timescale", "90000", out])
    return out


def stamp(t):
    ms = round(t * 1000)
    return f"{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d},{ms%1000:03d}"


def level(gain):
    return f"volume={gain:.2f}dB,alimiter=limit=0.80:attack=3:release=60:level=disabled"


def loudness(wav, gain):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(wav), "-af", level(gain) + ",ebur128", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    return float(m[-1]) if m and float(m[-1]) > -69 else -14.0  # silence: leave it alone


def cmd_build(a):
    p, d = load(a.folder)
    tf = p / "voice" / "timing.json"
    if not tf.exists():
        raise Problem(f"No narration yet. Run: docu.py voice {p}")
    t = json.loads(tf.read_text(encoding="utf-8"))
    if t["texts"] != [s["say"] for s in d["scenes"]]:
        raise Problem(f"The script changed after the voice was made. Run: docu.py voice {p}")
    W, H = (1280, 720) if a.draft else d.get("size", [1920, 1080])
    fps, sc = int(d.get("fps", 30)), t["scenes"]
    edge = [round(x["start"] * fps) for x in sc] + [round(sc[-1]["end"] * fps)]  # shared edges, so rounding never adds up
    srt = "\n".join(f"{i}\n{stamp(x['start'])} --> {stamp(x['end'])}\n{s['say']}\n" for i, (x, s) in enumerate(zip(sc, d["scenes"]), 1))
    (p / "out" / "subs.srt").write_text(srt, encoding="utf-8")
    music = next((f for f in sorted((p / "media").glob("music.*"))), None)
    out = p / "out" / ("draft.mp4" if a.draft else "rough.mp4")
    tmp = p / "work" / f"{H}p"  # finished scenes are kept here; the folder is safe to delete
    tmp.mkdir(parents=True, exist_ok=True)
    with cf.ThreadPoolExecutor(3) as ex:
        size = [max(1, b - a) for a, b in zip(edge, edge[1:])]
        made = list(ex.map(lambda i: render(p, d, i + 1, size[i], W, H, fps, tmp), range(len(sc))))
        clips = list(ex.map(lambda i: wipe(d, i + 1, size[i], fps, tmp), range(len(sc))))
    (tmp / "list.txt").write_text("".join(f"file '{c.name}'\n" for c in clips), encoding="utf-8")
    mix = p / "voice" / "narration.wav"
    if music:
        mix = tmp / "mix.wav"
        run(["ffmpeg", "-v", "error", "-y", "-i", p / "voice" / "narration.wav", "-stream_loop", "-1", "-i", music, "-filter_complex",
             f"[0:a]asplit[a][k];[1:a]volume={float(d.get('music_volume', 0.25))}[m];[m][k]sidechaincompress=threshold=0.03:ratio=6:release=400[q];"
             "[a][q]amix=inputs=2:duration=first:normalize=0[o]", "-map", "[o]", "-ar", RATE, "-c:a", "pcm_f32le", mix])
    # YouTube turns loud videos down but never quiet ones up, so reach -14 LUFS with plain gain and a peak limiter
    gain = 0.0
    for _ in range(6):  # the limiter eats part of each step, so close in on it
        off = -14 - loudness(mix, gain)
        if abs(off) < 0.3:
            break
        gain = max(-30.0, min(30.0, gain + off * 1.3))
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-i", tmp / "list.txt", "-i", mix, "-filter_complex", f"[1:a]{level(gain)}[o]",
         "-map", "0:v", "-map", "[o]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", RATE, "-t", edge[-1] / fps, "-movflags", "+faststart", out])
    cr = [json.loads(f.read_text(encoding="utf-8")) for f in sorted((p / "credits").glob("*.json"))]
    cr = [c for c in cr if (p / "media" / c["file"]).exists()]
    lines = ["Sources:"] + [f"- {s['url']}" for s in {s["url"]: s for s in d.get("sources", [])}.values()]
    if cr:
        lines += ["", "Images and footage:"] + [f"- {c['author'] or 'Unknown'}, {c['licence']}, {c['page']}" for c in cr]
    (p / "out" / "credits.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    miss = [n for n in range(1, len(sc) + 1) if not media_for(p, n)]
    print(f"scenes rendered: {sum(made)}, reused: {len(made)-sum(made)}")
    print(f"{out}  {duration(out):.1f}s  {W}x{H}  {out.stat().st_size/1e6:.0f} MB")
    print(f"placeholder cards for scenes: {', '.join(map(str, miss))}" if miss else "every scene has a picture")
    if not music:
        print("no music: put a licensed track at media/music.mp3 to mix it under the voice")


# ---------- pace ----------
def cmd_pace(a):
    """Read the cuts rea-video found. Only rhythm is taken from a reference, never its pictures or words."""
    f = Path(a.folder) / "survey" / "timeline.json"
    if not f.exists():
        raise Problem(f"No {f}. Run rea-video survey on the reference first, see references/analyse.md")
    t = json.loads(f.read_text(encoding="utf-8"))
    dur, cuts = float(t["source"]["duration"]), t["cuts"]
    at = [0.0] + [c["t"] for c in cuts] + [dur]
    how = ["start"] + [c["kind"] for c in cuts]
    size = [b - c for c, b in zip(at, at[1:])]
    print("shot  start   length  enters")
    for i, (x, y, k) in enumerate(zip(at, size, how), 1):
        print(f"{i:>3}  {x:6.1f}  {y:6.1f}s  {k}")

    def line(name, size, how):
        mix = ", ".join(f"{k} {how.count(k)}" for k in sorted(set(how)))
        print(f"{name:<10} {len(size)} shots, average {sum(size)/len(size):.1f}s, from {min(size):.1f}s to {max(size):.1f}s, enters: {mix}")
    print()
    line("reference", size, how[1:])
    if a.project:
        p, d = load(a.project)
        tf = p / "voice" / "timing.json"
        if not tf.exists():
            raise Problem("Your project has no narration yet, so it has no timing to compare")
        sc = json.loads(tf.read_text(encoding="utf-8"))["scenes"]
        line("yours", [x["end"] - x["start"] for x in sc], [enters(d, n) for n in range(2, len(d["scenes"]) + 1)])


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("init", "check", "prompts", "voice", "stock", "pick", "status", "build", "pace"):
        s = sub.add_parser(name)
        s.add_argument("folder")
        if name == "voice":
            s.add_argument("--estimate", action="store_true", help="count characters, call nothing")
            s.add_argument("--list", action="store_true", help="print the numbered sentences")
            s.add_argument("--provider", choices=["windows", "files"], help="use a free provider for this run")
        if name == "stock":
            s.add_argument("--only")
        if name == "pick":
            s.add_argument("scene", type=int)
            s.add_argument("letter")
        if name == "pace":
            s.add_argument("project", nargs="?")
        if name == "build":
            s.add_argument("--draft", action="store_true", help="720p, faster")
    a = ap.parse_args()
    try:
        return globals()["cmd_" + a.cmd](a) or 0
    except Problem as e:
        print(f"STOP: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
