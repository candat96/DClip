# Kiến trúc DClip

Nguồn chuẩn cho tên module, khuôn file JSON và cấu hình. Thiết kế: `docs/01-thiet-ke.md`. Code đổi tên hay khuôn thì sửa file này trong cùng commit.

## 1. Bức tranh

```
DClip.cmd → python -m dclip app → máy chủ FastAPI (127.0.0.1:8790) + cửa sổ Chrome/Edge chế độ app
                                     │
             web/ (API + static) ────┤
                                     ▼
             jobs.py: hàng việc theo kênh + khoá Whisper chung + nút dừng
                                     │
   steps: outline → clips → edit → voice → capcut   (mỗi bước: đọc file bước trước, ghi file của mình)
                                     │
   ai.py (claude/agy) · whisper.py · voice/ (ai33, minimax) · graphics.py · timeline.py → capcut/ (ghi bản nháp)
```

## 2. Công nghệ

- Python ≥ 3.12 (máy có 3.14), `.venv` trong repo.
- Thư viện: `fastapi`, `uvicorn`, `httpx`, `PyYAML`, `Pillow`, `faster-whisper`, `av`, `python-multipart`, `msvc-runtime` (Windows). Thử nghiệm: `pytest`, `respx`.
- Ngoài Python: `ffmpeg`, `ffprobe` trên PATH; `claude`, `agy` đã đăng nhập; CapCut PC 10.
- Giao diện: HTML + JS thuần (ES module), không bước build.

## 3. Cây thư mục code

```
E:\DClip\
  DClip.cmd                 bấm đúp để mở app
  config.yaml               cấu hình (app ghi, chủ kênh sửa qua trang Cài đặt)
  .env                      khoá dịch vụ (không commit, code không in giá trị)
  NOTICE.md                 nguồn code chép từ DVideoPro / MarketDesk (file, commit gốc)
  src/dclip/
    __main__.py             `python -m dclip app|serve`
    fake.py                 chế độ giả cho `serve --fake`: AI, Whisper, giọng, mạng, CapCut giả
    errors.py               UserError, MissingKey, QuotaHit, CapCutOpen, scrub()
    config.py               Config, load_config(), save_config(), set_secret()
    store.py                read_json(), write_json_atomic(), slugify(), sha1_file()
    log.py                  nhật ký app + nhật ký từng lượt chạy
    channels.py             Channel, list/create/update/load
    videos.py               Video, VideoState, tạo video, đặt trạng thái bước
    ai.py                   ask_json(), ask_step() (tự chuyển engine khi hết hạn mức)
    prompts/                *.md: lời nhắc AI (outline, inspect, edit, rewrite)
    defaults/style.md       sổ phong cách mặc định của kênh mới
    outline.py              bước Dàn ý
    links.py                link tìm clip theo cụm từ
    factcheck.py            tải trang nguồn, tìm câu trích
    media.py                ffprobe, bảng khung hình
    whisper.py              chép lời có mốc chữ (faster-whisper), khoá dùng chung
    sources.py              oEmbed TikTok/YouTube, mã video trong tên file
    clips.py                bước Nhận clip (quét, chép lời, khung hình) + AI xem clip theo lô
    edit.py                 bước Bảng dựng: AI viết, kiểm, phụ đề clip, viết lại một đoạn
    captions.py             cụm phụ đề từ mốc chữ
    voice/                  __init__ (bước Giọng), ai33.py, minimax.py, split.py
    graphics.py             vẽ thẻ bài báo, khung trích dẫn, thẻ chương, nền chữ động (PNG)
    timeline.py             Key, Media, Clip, Timeline + build_timeline(edit, …)
    capcut/                 writer.py, khung.py, install.py (chép từ DVideoPro)
    export.py               bước CapCut: vẽ đồ hoạ, dựng dòng thời gian, ghi và đặt bản nháp
    jobs.py                 hàng việc, dừng, nhật ký lượt chạy
    steps.py                bảng bước, chạy một bước, dừng chờ duyệt
    web/__init__.py         FastAPI app, các route
    web/static/             index.html, app.js, style.css, các trang
    desktop.py              mở cửa sổ app, một cửa sổ duy nhất
  tests/                    pytest, mỗi thư mục có __init__.py
```

## 4. Cấu hình

### 4.1 `config.yaml` (mặc định)

```yaml
data_dir: E:\DClip-data
port: 8790
ai:
  engine_by_step: {outline: claude, inspect: antigravity, edit: claude, rewrite: claude}
  model_by_engine: {claude: "", antigravity: ""}
  fallback_on_quota: true
  timeout_seconds: 900
  inspect_batch: 4
whisper: {model: small.en, device: auto}     # auto: thử cuda rồi cpu
capcut: {draft_root: ""}                     # "" = tự tìm từ %LOCALAPPDATA%\CapCut
```

### 4.2 `.env` (chỉ tên)

`AI33_API_KEY`, `MINIMAX_API_KEY`, `MINIMAX_GROUP_ID` (nếu cần), `NINEROUTER_API_KEY`, `YOUTUBE_API_KEY`. Trang Cài đặt ghi file này và chỉ hiện "đã có / chưa có".

## 5. Dữ liệu `<data_dir>`

```
<data_dir>\kenh\<slug-kênh>\
  channel.json
  style.md
  .da-xoa\                       thùng rác của kênh (bản nháp CapCut cũ…)
  video\<yyyymmdd>-<slug>\
    video.json  state.json  outline.json  edit.json  capcut.json
    clips\<file gốc>             chủ kênh thả vào
    clips\index.json
    clips\.work\<clip-id>\words.json, sheet.jpg
    voice\<segment-id>.mp3, voice\index.json
    graphics\<sha1-12>.png
    capcut-tam\                  bản nháp ghi tạm trước khi đặt vào CapCut
    log\<bước>-<yyyymmdd-hhmmss>.log
```

Mọi file JSON: UTF-8, `ensure_ascii=False, indent=2`, ghi nguyên tử (`*.tmp` rồi `os.replace`).

### 5.1 `channel.json`

```json
{"id": "a1b2c3d4", "name": "Receipt Watch", "slug": "receipt-watch", "created": "2026-12-18T10:00:00",
 "voice": {"provider": "ai33", "voice_id": "", "speed": 1.0},
 "brand": {"accent": "#F5C518", "font": "Segoe UI"},
 "rivals": ["@usanewofone", "@PublicSignal2212", "UCIAOTahWMr-E_m866PSbubA", "@RepossessedAmerica"],
 "target_minutes": [18, 22],
 "disclaimer": "This video is for news commentary, educational and informational purposes only…",
 "stop_after": ["outline", "edit"]}
```

`voice.provider`: `ai33` | `minimax` | `upload`.

### 5.2 `video.json`, `state.json`

```json
{"id": "20261218-walmart-price-tags", "channel": "a1b2c3d4", "topic": "Walmart digital price tags",
 "links": ["https://…"], "notes": "", "created": "2026-12-18T10:05:00"}
```

```json
{"steps": {"outline": {"status": "xong", "at": "…", "error": ""},
           "clips": {"status": "cho-ban", "at": "…", "error": "", "why": "Thả clip vào rồi bấm Nhận clip"},
           "edit": {"status": "chua-chay"}, "voice": {"status": "chua-chay"}, "capcut": {"status": "chua-chay"}}}
```

`status`: `chua-chay` | `dang-chay` | `xong` | `loi` | `cho-ban` | `can-chay-lai` | `da-dung`. Bước theo thứ tự `STEPS = ("outline", "clips", "edit", "voice", "capcut")`. Chạy lại bước i thì mọi bước sau đang `xong` thành `can-chay-lai`.

### 5.3 `outline.json`

```json
{"topic": "…", "angle": "…", "thesis": ["…", "…"],
 "hook_slots": [Slot],
 "chapters": [{"id": "c1", "title": "The price on the shelf", "point": "…", "slots": [Slot], "facts": [Fact]}]}
```

- `Slot`: `{"id": "s1", "describe": "…", "want_seconds": [15, 45], "queries": ["walmart price tag wrong register"], "stance": "complain|defend|neutral"}`. `id` duy nhất trong cả dàn ý.
- `Fact`: `{"id": "f1", "claim": "…", "source_name": "AAA Newsroom", "url": "https://…", "date": "2025-06-03", "quote": "…", "check": "chua-kiem|da-kiem|chua-khop|khong-mo-duoc", "keep": null}`. `keep`: `null` (chưa quyết) | `true` | `false`.
- Link tìm **không lưu**, tạo lúc hiện bằng `links.search_links(query)`.

### 5.4 `clips/index.json`

```json
{"clips": [{"id": "k01", "file": "clips/7312…mp4", "sha1": "…", "duration": 41.2, "width": 1080, "height": 1920,
  "has_audio": true, "status": "moi|da-chep-loi|da-xem|loi", "error": "",
  "handle": "@someone", "source_url": "", "handle_from": "ai|link|ten-file|tay",
  "summary": "…", "speaker": "…", "place": "…", "emotion": "…",
  "best_lines": [{"start": 3.1, "end": 7.9, "text": "…"}],
  "privacy": ["plate"], "fits_topic": true, "slot_guess": "s3", "skip": false}]}
```

`id` cấp theo thứ tự nhận (`k01`, `k02`…), không đổi khi nhận thêm clip. Clip trùng `sha1` với clip đã có thì bỏ qua.

### 5.5 `edit.json`

```json
{"version": 1, "segments": [Segment], "warnings": []}
```

Đoạn chung: `{"id": "g01", "kind": "clip|narration|chapter"}`. Phần mở đầu là các đoạn `clip` có `"hook": true` (không có loại `hook_montage` riêng).

- `clip`: `{"clip": "k01", "in": 12.3, "out": 41.0, "hook": false, "label": "Walmart · Texas", "fixes": [{"from": "Costos", "to": "Costco"}]}`. Phụ đề **không lưu**, tạo từ `words.json` + `fixes` lúc dựng.
- `narration`: `{"text": "…", "visual": "article|kinetic|quote|broll", "fact": "f2", "label": "OHIO", "broll": {"clip": "k05", "in": 3.0}}`. `fact` bắt buộc với `article` và `quote`; `broll` bắt buộc với `broll`.
- `chapter`: `{"number": 3, "title": "When the plug says no"}`.

### 5.6 `voice/index.json`

```json
{"items": {"g05": {"hash": "<sha1 của provider|voice_id|speed|text>", "file": "voice/g05.mp3", "duration": 3.42,
                   "words": [{"w": "Chores", "s": 0.05, "e": 0.41}]}}}
```

### 5.7 `capcut.json`

```json
{"exported_at": "…", "draft": "C:/…/com.lveditor.draft/<tên>-dclip", "notes": ["Đoạn g07: … — thêm tay trong CapCut"],
 "fingerprint": "<sha1 của edit.json + voice/index.json + clips/index.json>"}
```

## 6. Dòng thời gian (timeline.py)

Kiểu dữ liệu chép từ `desk.py` của DVideoPro: `Key`, `Media`, `Clip`, `Timeline` (đơn vị giây; `offset_x`, `offset_y` là phần của khung; `scale` 1 = vừa khung).

Track (trên xuống dưới): `chu` (nhãn @tên, nhãn bối cảnh, cụm chữ động) · `hinh` (clip, ảnh đồ hoạ) · `giong` (giọng dẫn). Phụ đề đi qua `Timeline.captions`.

| Đoạn | Track `hinh` | Âm thanh | Chữ |
|---|---|---|---|
| clip | clip gốc từ `in`, dài `out − in`, nền mờ canvas (`{"kind": "blur", "amount": 0.75}`) | tiếng gốc (volume 1) | @tên góc trên trái; `label` nếu có; phụ đề từ mốc chữ |
| narration `article`/`quote` | PNG đồ hoạ | giọng | phụ đề lời dẫn |
| narration `kinetic` | PNG nền | giọng | mỗi cụm lời dẫn một đoạn chữ, hiện từ mốc chữ đầu cụm tới hết đoạn |
| narration `broll` | clip khác từ `broll.in`, volume 0 | giọng | phụ đề lời dẫn |
| chapter | PNG thẻ chương 2,5 giây | không | không |

Độ dài đoạn narration = độ dài giọng + 0,25 giây. Các đoạn nối liền, không khoảng lặng.

## 7. Giao diện chuẩn giữa các module

```python
# store.py
def read_json(path: Path, default: Any = None) -> Any
def write_json_atomic(path: Path, data: Any) -> None
def slugify(text: str, limit: int = 48) -> str
def sha1_file(path: Path) -> str

# config.py
@dataclass
class Config:
    root: Path
    raw: dict
    env: dict[str, str]
    def data_dir(self) -> Path
    def secret(self, name: str) -> str          # thiếu → MissingKey (câu tiếng Việt nói cách lấy khoá)
    def has_secret(self, name: str) -> bool
    def engine_for(self, step: str) -> str      # "claude" | "antigravity"
def load_config(root: Path) -> Config
def save_config(cfg: Config, patch: dict) -> Config   # gộp sâu rồi ghi config.yaml
def set_secret(root: Path, name: str, value: str) -> None

# channels.py
@dataclass
class Channel: id, name, slug, folder: Path, voice: dict, brand: dict, rivals: list[str], target_minutes: list[int], disclaimer: str, stop_after: list[str]
def list_channels(cfg: Config) -> list[Channel]
def create_channel(cfg: Config, name: str) -> Channel
def load_channel(cfg: Config, channel_id: str) -> Channel
def save_channel(ch: Channel) -> None

# videos.py
STEPS = ("outline", "clips", "edit", "voice", "capcut")
@dataclass
class Video: id, channel: Channel, folder: Path, topic: str, links: list[str], notes: str
def create_video(ch: Channel, topic: str, links: list[str], notes: str, *, today: date) -> Video
def list_videos(ch: Channel) -> list[Video]
def load_video(ch: Channel, video_id: str) -> Video
def read_state(v: Video) -> dict
def set_step(v: Video, step: str, status: str, *, error: str = "", why: str = "") -> dict   # chạy lại → bước sau thành can-chay-lai

# ai.py
def ask_json(prompt: str, *, system: str, schema: dict, engine: str, model: str = "", tools: Sequence[str] = (),
             images: Sequence[tuple[str, Path]] = (), timeout: float = 900, run: Runner | None = None) -> dict
def ask_step(cfg: Config, step: str, *, log: Callable[[str], None], ask: AskFn | None = None, **kwargs) -> dict

# whisper.py
@dataclass
class Word: w: str; s: float; e: float
def transcribe(path: Path, cfg: Config) -> list[Word]          # giữ WHISPER_LOCK suốt lượt

# các bước (mỗi bước nhận Video, Config, log, và hàm bên ngoài thay được để test)
def run_outline(v: Video, cfg: Config, *, log, ask=None, http=None) -> dict              # outline.py
def run_clips(v: Video, cfg: Config, *, log, ask=None, transcribe=None, probe=None, http=None) -> dict   # clips.py
def run_edit(v: Video, cfg: Config, *, log, ask=None) -> dict                            # edit.py
def rewrite_segment(v: Video, cfg: Config, segment_id: str, note: str, *, log, ask=None) -> dict
def run_voice(v: Video, cfg: Config, *, log, client=None, transcribe=None) -> dict       # voice/__init__.py
def run_capcut(v: Video, cfg: Config, *, log, home=None, running=None) -> dict           # export.py
```

## 8. Lời nhắc AI (`prompts/`)

Mỗi file có phần `## system` và `## task`, giá trị chèn bằng `{{tên}}`. AI luôn nhận kèm `style.md` của kênh. Khuôn trả về (JSON schema) đặt cạnh code của bước, không nằm trong file `.md`.

## 9. Kiểm thử

- `tests/conftest.py`: chặn mạng (httpx `respx` mặc định không khớp → lỗi), giấu `claude`, `agy` khỏi PATH trong lúc test, mọi dữ liệu trong `tmp_path`.
- Dấu `slow`: faster-whisper thật. Dấu `live`: AI thật, API giọng thật, CapCut thật. Mặc định bỏ cả hai (`-m "not slow and not live"`).
- Lệnh chạy: `.venv\Scripts\python -m pytest -q`.
