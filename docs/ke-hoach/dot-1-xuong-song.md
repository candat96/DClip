# Đợt 1: Xương sống DClip — Kế hoạch làm

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Từ một chủ đề gõ tay, chủ kênh dùng giao diện DClip đi hết Dàn ý → Nhận clip → Bảng dựng → Giọng → bản nháp CapCut thật.

**Architecture:** App Python chạy máy chủ FastAPI cục bộ, giao diện HTML/JS thuần trong cửa sổ app. Mỗi bước của một video đọc file JSON của bước trước và ghi file của mình trong thư mục video. AI gọi qua CLI `claude`/`agy`. Bộ ghi bản nháp CapCut chép từ DVideoPro.

**Tech Stack:** Python 3.14, FastAPI, uvicorn, httpx, Pillow, faster-whisper, PyYAML, pytest + respx; ffmpeg/ffprobe; CapCut PC 10.

**Spec:** `docs/01-thiet-ke.md` (thiết kế), `docs/02-kien-truc.md` (tên, khuôn JSON, giao diện module — **nguồn chuẩn**), `docs/tham-khao/phan-tich-4-kenh.md` (phong cách).

## Global Constraints

- Python ≥ 3.12, `from __future__ import annotations`, gõ kiểu đầy đủ, dataclass cho dữ liệu đi qua nhiều module.
- Mở file luôn `encoding="utf-8"`; JSON `ensure_ascii=False, indent=2`, ghi nguyên tử bằng `store.write_json_atomic`.
- `subprocess`: `encoding="utf-8", errors="replace"`, có `timeout`, `creationflags=CREATE_NO_WINDOW`, không `shell=True`.
- Hàm có I/O ngoài nhận bản giả qua tham số (`ask`, `http`, `run`, `transcribe`, `probe`, `client`, `running`). Test không gọi mạng, AI hay API giọng thật.
- Mọi câu cho chủ kênh (lỗi, nhật ký, giao diện) bằng **tiếng Việt**, nói cách sửa. Nội dung video bằng tiếng Anh.
- Không in, ghi log hay trả về giá trị khoá trong `.env`. Code không mở `.env` của D:\Tools hay MarketDesk.
- Không sửa gì ở `D:\Tools` hay `E:\tool-news-fed`. File chép sang ghi vào `NOTICE.md` (file nguồn + `git -C <repo> rev-parse HEAD`).
- Chỉ ghi bản nháp CapCut khi CapCut đã đóng. Không điều khiển CapCut.
- Đường dẫn có dấu tiếng Việt và khoảng trắng phải chạy được.
- Mỗi tính năng của đợt chỉ tính là xong khi **dùng được từ giao diện**.
- Lệnh test: `.venv\Scripts\python -m pytest -q` (mặc định bỏ dấu `slow`, `live`).

**Để đợt sau (không làm ở đợt 1):** gói xuất bản (tiêu đề, mô tả, `.srt`, thumbnail), nhạc nền, chuẩn hoá âm lượng tiếng gốc của clip, giọng 9Router, sổ chi phí ký tự giọng theo tháng (đợt 2); gợi ý chủ đề, đếm lượt AI (đợt 3); bộ cài (đợt 4).

## Review Focus

1. **Đường dẫn có dấu và khoảng trắng** (`E:\Dữ liệu DClip\kênh mẫu`, clip tên `video của tôi (1).mp4`): ffprobe, Whisper, bảng khung hình và bản nháp CapCut đều phải chạy. Test ở Task 5 và Task 10.
2. **Clip lạ:** clip không có tiếng, clip dưới 2 giây, clip điện thoại xoay 90° (siêu dữ liệu rotate nên rộng/cao bị đảo), `.webm`. Nhận clip không được hỏng cả lô vì một clip. Test ở Task 5.
3. **AI trả bảng dựng sai:** mã clip không có, `out` vượt độ dài clip, `in ≥ out`, dùng số liệu bị bỏ (`keep: false`), `article` thiếu `fact`. App phải sửa được thì sửa (kẹp giây), không được thì bỏ đoạn đó và ghi `warnings`, không sập. Test ở Task 7.
4. **Chủ kênh thêm clip hay sửa bảng dựng sau khi đã làm giọng/xuất:** bước sau thành `can-chay-lai`, giọng chỉ đọc lại đoạn đổi chữ. Test ở Task 3 và Task 8.
5. **CapCut đang mở / không có CapCut / xuất lại:** từ chối với câu hướng dẫn, không ghi dở; xuất lại cất bản cũ vào `.da-xoa`. Test ở Task 10.

---

### Task 1: Khung project, cấu hình, lưu trữ

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `NOTICE.md`, `README.md`, `config.yaml`
- Create: `src/dclip/__init__.py` (`__version__ = "0.1.0"`), `src/dclip/errors.py`, `src/dclip/config.py`, `src/dclip/store.py`, `src/dclip/log.py`
- Test: `tests/__init__.py`, `tests/conftest.py`, `tests/test_config.py`, `tests/test_store.py`

**Interfaces:**
- Produces: `store.read_json/write_json_atomic/slugify/sha1_file`, `config.Config/load_config/save_config/set_secret`, `errors.UserError/MissingKey/QuotaHit/CapCutOpen/scrub(text, cfg)`, `log.get_logger(name)`, `log.RunLog(path)` (ghi dòng có giờ, `.lines()` trả 500 dòng cuối) — đúng như `02-kien-truc.md` mục 7.

- [ ] **Step 1:** Tạo `.venv` (`py -3 -m venv .venv`), `pyproject.toml` với phụ thuộc ở kiến trúc mục 2, `[project.scripts] dclip = "dclip.__main__:main"`, pytest `addopts = "-m 'not slow and not live'"`, markers `slow`, `live`. `.gitignore`: `.venv/ .env __pycache__/ .pytest_cache/ *.egg-info/`. Cài: `.venv\Scripts\python -m pip install -e ".[dev]"`.
- [ ] **Step 2: Viết test hỏng**
  - `test_load_config_defaults`: thư mục trống → `cfg.data_dir() == Path("E:/DClip-data")`, `cfg.engine_for("inspect") == "antigravity"`, `cfg.raw["whisper"]["model"] == "small.en"`.
  - `test_save_config_merges_deep`: `save_config(cfg, {"ai": {"inspect_batch": 6}})` → giữ `engine_by_step`, đổi `inspect_batch`, file `config.yaml` đọc lại khớp.
  - `test_secret_missing_raises_vietnamese`: `cfg.secret("AI33_API_KEY")` khi chưa có → `MissingKey`, câu chứa "ai33.pro".
  - `test_set_secret_keeps_other_lines`: `.env` có 2 khoá, `set_secret` khoá thứ 3 → cả 3 còn; đặt lại khoá cũ thì thay đúng dòng.
  - `test_scrub_hides_secret`: `scrub("lỗi key=abc123", cfg)` với khoá `abc123` → không còn `abc123`.
  - `test_write_json_atomic_unicode_path(tmp_path)`: ghi vào `tmp_path/"Dữ liệu có dấu"/"a b.json"` dict có tiếng Việt → đọc lại bằng `read_json` khớp, không còn file `.tmp`.
  - `test_slugify`: `slugify("Walmart's NEW Price Tags — 2027!") == "walmarts-new-price-tags-2027"`; tiếng Việt bỏ dấu: `slugify("Kênh Mẫu") == "kenh-mau"`.
  - `conftest.py`: fixture tự dùng cho mọi test: giấu `claude`, `agy` (đặt `PATH` chỉ còn thư mục hệ thống + ffmpeg), `respx` chặn mọi request chưa khai báo, `monkeypatch.setenv("LOCALAPPDATA", tmp)`.
- [ ] **Step 3:** Chạy `.venv\Scripts\python -m pytest -q tests/test_config.py tests/test_store.py` → FAIL vì chưa có module.
- [ ] **Step 4:** Viết `errors.py`, `store.py`, `config.py`, `log.py`. Mặc định cấu hình đúng kiến trúc mục 4.1, gộp với `config.yaml` nếu có. `MissingKey` có câu theo từng khoá (ai33.pro, MiniMax, 9Router, YouTube Data API).
- [ ] **Step 5:** Chạy lại → PASS. `NOTICE.md` có mục trống cho các file sẽ chép.
- [ ] **Step 6:** Commit `chore: khung project DClip, cấu hình và lưu trữ`.

### Task 2: Kênh

**Files:**
- Create: `src/dclip/channels.py`, `src/dclip/defaults/style.md`
- Test: `tests/test_channels.py`

**Interfaces:**
- Consumes: `Config.data_dir()`, `store.*`.
- Produces: `Channel`, `list_channels`, `create_channel`, `load_channel`, `save_channel` (kiến trúc 5.1, 7).

- [ ] **Step 1: Viết test hỏng**
  - `test_create_channel_writes_defaults`: `create_channel(cfg, "Receipt Watch")` → thư mục `<data>/kenh/receipt-watch/`, `channel.json` có `rivals` đúng 4 kênh mẫu, `stop_after == ["outline", "edit"]`, `target_minutes == [18, 22]`, `brand.accent == "#F5C518"`, có `style.md` giống `defaults/style.md`.
  - `test_create_channel_same_name_gets_suffix`: tạo 2 lần "Receipt Watch" → slug thứ hai `receipt-watch-2`.
  - `test_list_channels_skips_broken_json`: một thư mục kênh có `channel.json` hỏng → `list_channels` vẫn trả kênh còn lại.
  - `test_save_channel_roundtrip`.
- [ ] **Step 2:** Chạy → FAIL.
- [ ] **Step 3:** Viết `channels.py`. `defaults/style.md` viết bằng tiếng Anh cho AI đọc, rút từ `docs/tham-khao/phan-tich-4-kenh.md` mục 2–4 và thiết kế 6.6–6.7: cấu trúc, luật giọng dẫn, tỉ lệ clip/lời bình 65–75%, luật số liệu, câu mẫu (tự viết), điều cấm (không chép câu kênh khác, không xin sub).
- [ ] **Step 4:** Chạy → PASS. Commit `feat: kênh và sổ phong cách mặc định`.

### Task 3: Video và trạng thái bước

**Files:**
- Create: `src/dclip/videos.py`
- Test: `tests/test_videos.py`

**Interfaces:**
- Consumes: `Channel`.
- Produces: `STEPS`, `Video`, `create_video`, `list_videos`, `load_video`, `read_state`, `set_step` (kiến trúc 5.2, 7).

- [ ] **Step 1: Viết test hỏng**
  - `test_create_video_folder_and_files`: `create_video(ch, "Walmart digital price tags", [], "", today=date(2026,12,18))` → id `20261218-walmart-digital-price-tags`, có `video.json`, `clips/`, `state.json` với 5 bước `chua-chay`.
  - `test_set_step_rerun_marks_later_steps`: outline, clips, edit đều `xong` → `set_step(v, "clips", "dang-chay")` → edit `can-chay-lai`, outline giữ `xong`.
  - `test_set_step_unknown_step_raises`.
  - `test_list_videos_newest_first`.
- [ ] **Step 2:** Chạy → FAIL. **Step 3:** Viết `videos.py`. **Step 4:** Chạy → PASS.
- [ ] **Step 5:** Commit `feat: video và trạng thái các bước`.

### Task 4: AI, lời nhắc, bước Dàn ý (link tìm, kiểm số liệu)

**Files:**
- Create: `src/dclip/ai.py` (chép `E:\tool-news-fed\src\marketdesk\ai.py`: giữ `clean_env`, `_parse_json_loose`, `_exec`, `_ask_claude`, `_ask_antigravity`, `ask_json`, phát hiện hết hạn mức; bỏ `run_agent`; `ask_with_fallback` đổi thành `ask_step`)
- Create: `src/dclip/prompts/outline.md`, `src/dclip/prompts/__init__.py` (`load(name) -> tuple[str, str]` trả system, task; `fill(text, **values)`)
- Create: `src/dclip/links.py`, `src/dclip/factcheck.py`, `src/dclip/outline.py`
- Test: `tests/test_ai.py`, `tests/test_links.py`, `tests/test_factcheck.py`, `tests/test_outline.py`

**Interfaces:**
- Consumes: `Config.engine_for`, `Video`, `Channel.folder/"style.md"`.
- Produces:
  - `ai.ask_json(...)`, `ai.ask_step(cfg, step, *, log, ask=None, **kwargs) -> dict`.
  - `links.search_links(query: str) -> list[dict]` mỗi mục `{"platform": "TikTok", "url": "…"}`, đúng 5 nền tảng và mẫu URL ở thiết kế 6.4.
  - `factcheck.check_fact(fact: dict, *, http: httpx.Client) -> str` trả `da-kiem|chua-khop|khong-mo-duoc`.
  - `outline.OUTLINE_SCHEMA`, `outline.run_outline(v, cfg, *, log, ask=None, http=None) -> dict`.

- [ ] **Step 1: Viết test hỏng**
  - `test_ask_step_falls_back_on_quota`: `ask` giả ném `QuotaHit` khi `engine == "claude"` và trả `{"ok": 1}` cho `antigravity` → `ask_step(cfg, "outline", …)` trả `{"ok": 1}`, `log` nhận câu chứa "hết hạn mức".
  - `test_ask_step_no_fallback_when_disabled`: `fallback_on_quota: false` → ném `QuotaHit`.
  - `test_parse_json_loose_fenced`: chuỗi có ```json … ``` → dict.
  - `test_search_links_encodes_query`: `search_links("walmart price tag")` → 5 mục, TikTok `https://www.tiktok.com/search/video?q=walmart%20price%20tag`, YouTube có `sp=EgIYAQ%253D%253D`.
  - `test_check_fact_found` (respx: trang HTML có câu trích nằm trong `<p>` có `&nbsp;` và dấu nháy cong) → `da-kiem`.
  - `test_check_fact_partial_words_in_order`: trang có 85% từ của câu trích liền nhau (khác vài từ) → `da-kiem`; chỉ 40% → `chua-khop`.
  - `test_check_fact_http_error` (404, timeout) → `khong-mo-duoc`.
  - `test_run_outline_writes_file_and_checks_facts`: `ask` giả trả dàn ý 2 chương, mỗi chương 1 fact; respx cho 1 trang khớp, 1 trang 404 → `outline.json` có `check` `da-kiem` và `khong-mo-duoc`, mọi `keep` là `null`; `state` bước outline `xong`; lời nhắc gửi AI chứa nội dung `style.md` và chủ đề.
  - `test_run_outline_rejects_duplicate_slot_ids`: AI trả hai slot cùng id → app đặt lại id `s1…sn` duy nhất.
- [ ] **Step 2:** Chạy → FAIL.
- [ ] **Step 3:** Viết code.
  - `OUTLINE_SCHEMA` theo kiến trúc 5.3, AI không trả `check`, `keep`. `run_outline` gọi `ask_step(cfg, "outline", tools=("WebSearch", "WebFetch"), …)`.
  - Lời nhắc `outline.md` yêu cầu: 2–4 slot mở đầu, 5–8 chương, 2–4 slot mỗi chương, ít nhất một slot `defend`, 3–6 cụm từ khoá tiếng Anh mỗi slot (cách nói của người quay clip, không phải tiêu đề báo), 1–2 fact mỗi chương lấy từ trang đã thật sự mở được, `quote` chép nguyên văn từ trang.
  - `check_fact`: tải bằng `http.get` (timeout 20 giây, User-Agent trình duyệt), bỏ thẻ HTML, chuẩn hoá khoảng trắng, nháy, gạch ngang, chữ thường; khớp chuỗi con hoặc ≥ 80% từ của câu trích xuất hiện theo thứ tự trong cửa sổ dài gấp 1,5 lần câu.
- [ ] **Step 4:** Chạy → PASS. Ghi `ai.py` vào `NOTICE.md`.
- [ ] **Step 5:** Commit `feat: gọi AI, bước Dàn ý, link tìm clip và kiểm số liệu`.

### Task 5: Nhận clip (ffprobe, Whisper, bảng khung hình, nguồn)

**Files:**
- Create: `src/dclip/media.py`, `src/dclip/whisper.py` (chép `marketdesk\voice\words.py`: `_ensure_msvc_runtime`, `decode_audio`, `_load`; thêm thiết bị `auto`), `src/dclip/sources.py`, `src/dclip/clips.py` (phần quét)
- Test: `tests/test_media.py`, `tests/test_sources.py`, `tests/test_clips_scan.py`, `tests/fixtures/` (clip mẫu tạo bằng ffmpeg trong fixture phiên, không commit file lớn)

**Interfaces:**
- Produces:
  - `media.Probe` dataclass `(duration: float, width: int, height: int, has_audio: bool)`; `media.probe(path) -> Probe` (rộng/cao đã tính góc xoay).
  - `media.contact_sheet(path, out: Path, *, every: float = 2.0, most: int = 24) -> list[float]` trả các mốc giây đã lấy; ảnh có nhãn `MM:SS` từng khung, cạnh dài ≤ 2048.
  - `whisper.Word`, `whisper.WHISPER_LOCK: threading.Lock`, `whisper.transcribe(path, cfg) -> list[Word]`.
  - `sources.handle_from_url(url, *, http) -> tuple[str, str]` (`@tên`, cách lấy `link`); `sources.id_from_filename(name) -> str | None` (dãy 17–20 chữ số).
  - `clips.scan_clips(v, cfg, *, log, probe=media.probe, transcribe=whisper.transcribe, sheet=media.contact_sheet) -> dict` cập nhật `clips/index.json`.

- [ ] **Step 1: Viết test hỏng**
  - Fixture phiên tạo bằng ffmpeg `lavfi`: `doc.mp4` (720×1280, 3 giây, có tiếng sine), `ngang khong tieng.mp4` (1280×720, không tiếng), `xoay.mp4` (1280×720 gắn `rotate=90` → probe ra 720×1280), `ngan.webm` (1 giây), trong thư mục `Clip của tôi`.
  - `test_probe_reads_rotation`, `test_probe_no_audio`.
  - `test_contact_sheet_labels_and_count`: clip 3 giây, `every=1` → 3 mốc `[0.0, 1.0, 2.0]`, file ảnh tồn tại.
  - `test_scan_clips_assigns_ids_and_skips_duplicates`: 4 file + 1 bản sao trùng sha1 → 4 mục `k01…k04`, nhật ký báo bỏ qua bản trùng; `transcribe` giả được gọi đúng cho clip có tiếng; clip không tiếng `words.json` rỗng, `status` `da-chep-loi`.
  - `test_scan_clips_one_bad_file_does_not_break_batch`: một file `.mp4` hỏng (byte rác) → mục đó `status: loi`, `error` tiếng Việt, các clip khác vẫn xong.
  - `test_scan_clips_keeps_ids_on_rescan`: quét, thêm 1 file, quét lại → clip cũ giữ id, clip mới `k05`.
  - `test_handle_from_tiktok_oembed` (respx `https://www.tiktok.com/oembed?url=…` trả `author_unique_id`) → `("@abc", "link")`; YouTube oEmbed trả `author_url` `https://www.youtube.com/@abc` → `@abc`; Instagram reel → `("", "")`.
  - `test_id_from_filename`: `"snaptik_7312345678901234567_hd.mp4"` → `"7312345678901234567"`; `"video.mp4"` → `None`.
  - `test_transcribe_real_short_clip` đánh dấu `slow`: clip có giọng thật (tạo bằng TTS của Windows qua PowerShell `System.Speech` trong fixture) → có ít nhất 3 từ.
- [ ] **Step 2:** Chạy → FAIL.
- [ ] **Step 3:** Viết code. `whisper.transcribe`: `device: auto` thử `cuda` (`compute_type="float16"`), lỗi thì `cpu` (`int8`) và ghi nhật ký một lần; giữ mô hình đã nạp; `word_timestamps=True`, `vad_filter=True`. Clip có mã video trong tên file thì gợi ý `source_url` `https://www.tiktok.com/@/video/<id>` với `handle_from` để trống (chưa xác nhận).
- [ ] **Step 4:** Chạy → PASS (và `-m slow` chạy riêng một lần, ghi kết quả vào commit).
- [ ] **Step 5:** Commit `feat: nhận clip: thông số, chép lời, bảng khung hình, nguồn clip`.

### Task 6: AI xem clip theo lô

**Files:**
- Modify: `src/dclip/clips.py` (thêm `inspect_clips`, `run_clips`)
- Create: `src/dclip/prompts/inspect.md`
- Test: `tests/test_clips_inspect.py`

**Interfaces:**
- Consumes: `clips/index.json`, `words.json`, `sheet.jpg`, `outline.json`, `ai.ask_step`.
- Produces: `clips.INSPECT_SCHEMA`; `clips.inspect_clips(v, cfg, *, log, ask=None) -> dict`; `clips.run_clips(...)` = `scan_clips` rồi `inspect_clips`, đặt bước `clips` `xong` (hoặc `loi` nếu không clip nào dùng được).

- [ ] **Step 1: Viết test hỏng**
  - `test_inspect_batches_by_config`: 5 clip `da-chep-loi`, `inspect_batch: 4` → `ask` giả được gọi 2 lần, lần đầu có 4 ảnh, lần sau 1 ảnh; mỗi clip được điền `summary`, `best_lines`, `handle`, `slot_guess`; `status` thành `da-xem`.
  - `test_inspect_cache_by_sha1`: chạy lại khi không có clip mới → `ask` không được gọi.
  - `test_inspect_keeps_manual_handle`: clip có `handle_from: "tay"` → AI trả @tên khác cũng không ghi đè.
  - `test_inspect_drops_unknown_ids_and_clamps_times`: AI trả mã clip lạ và `best_lines` có `end` > độ dài → bỏ mã lạ, kẹp `end`.
  - `test_inspect_quota_on_both_engines_sets_waiting`: `ask` giả ném `QuotaHit` cả hai → bước `clips` `cho-ban`, `why` chứa "hết hạn mức".
- [ ] **Step 2:** Chạy → FAIL.
- [ ] **Step 3:** Viết code. Mỗi lô gửi: dàn ý rút gọn (id + mô tả slot), mỗi clip: id, độ dài, lời chép có mốc giây (cắt còn 2.500 ký tự), ảnh bảng khung hình. `INSPECT_SCHEMA` theo các trường AI điền ở kiến trúc 5.4. Lời nhắc dặn đọc @tên in trên hình, chỉ trả `@tên` khi đọc rõ.
- [ ] **Step 4:** Chạy → PASS. Commit `feat: AI xem clip theo lô`.

### Task 7: Bảng dựng (AI viết, kiểm, phụ đề, viết lại một đoạn)

**Files:**
- Create: `src/dclip/edit.py`, `src/dclip/captions.py`, `src/dclip/prompts/edit.md`, `src/dclip/prompts/rewrite.md`
- Test: `tests/test_edit.py`, `tests/test_captions.py`

**Interfaces:**
- Consumes: `outline.json`, `clips/index.json`, `words.json`, `style.md`, `Channel.target_minutes`.
- Produces:
  - `edit.EDIT_SCHEMA`; `edit.run_edit(v, cfg, *, log, ask=None) -> dict`; `edit.rewrite_segment(v, cfg, segment_id, note, *, log, ask=None) -> dict`.
  - `edit.validate(edit: dict, clips: dict, outline: dict) -> tuple[dict, list[str]]` (bảng đã sửa, cảnh báo tiếng Việt).
  - `edit.stats(edit, clips, voice_index) -> dict` gồm `total_s`, `clip_share`, `missing_handles`, `unchecked_facts` (thời lượng lời bình ước 2,6 từ/giây khi chưa có giọng).
  - `captions.Cue(start: float, end: float, text: str)`; `captions.clip_cues(words, t_in, t_out, fixes) -> list[Cue]` (giờ tính từ đầu đoạn); `captions.text_cues(words) -> list[Cue]`.

- [ ] **Step 1: Viết test hỏng**
  - `test_validate_clamps_and_drops`: đoạn clip `out` 50 với clip dài 41,2 → `out` 41,2 + cảnh báo; `in ≥ out` → bỏ đoạn; mã clip `k99` → bỏ; `article` có `fact` mà `keep: false` → đổi `visual` sang `kinetic`, bỏ `fact`, cảnh báo; `quote` thiếu `fact` → `kinetic`.
  - `test_validate_skipped_clip_dropped`: clip `skip: true` trong bảng dựng → bỏ đoạn.
  - `test_stats_ratio`: 3 đoạn clip tổng 70 giây + lời bình 78 từ → `clip_share` ≈ 0,70.
  - `test_clip_cues_group_and_clean`: mốc chữ "um so I went to uh Walmart and the price was wrong" trong [0, 6] → bỏ "um", "uh"; mỗi cụm ≤ 7 từ và ≤ 2,5 giây; `fixes` `Walmert→Walmart` được áp; giờ tính lại từ `t_in`.
  - `test_run_edit_writes_valid_file`: `ask` giả trả bảng dựng 6 đoạn (2 hook, 1 chapter, 2 narration, 1 clip lỗi) → `edit.json` có 5 đoạn, `warnings` 1 dòng, bước `edit` `xong` hoặc `cho-ban` nếu `edit` có trong `stop_after` (kèm `why` "Duyệt bảng dựng").
  - `test_run_edit_only_kept_or_checked_facts_sent`: fact `keep: false` không có trong lời nhắc; fact `chua-khop` + `keep: null` không có; `da-kiem` có.
  - `test_rewrite_segment_replaces_one`: chỉ đoạn `g04` đổi, id giữ nguyên, các đoạn khác y nguyên; lời nhắc chứa ghi chú của chủ kênh.
  - `test_run_edit_short_material_warns`: tổng clip dùng được 6 phút, mục tiêu 18 → `warnings` có câu "thiếu khoảng … phút clip".
- [ ] **Step 2:** Chạy → FAIL.
- [ ] **Step 3:** Viết code. Lời nhắc `edit.md` chép luật ở thiết kế 6.6 (tỉ lệ, vòng chương, câu ngắn, cân bằng, phân biệt tin đồn, kết vòng lại đầu, không xin sub), kèm `style.md`. Mỗi clip gửi lời chép có mốc giây và `best_lines`. AI tự đặt id `g01…`; app đánh lại id liên tục sau khi kiểm.
- [ ] **Step 4:** Chạy → PASS. Commit `feat: bảng dựng: AI viết, kiểm, phụ đề clip, viết lại một đoạn`.

### Task 8: Giọng đọc từng đoạn

**Files:**
- Create: `src/dclip/voice/__init__.py`, `src/dclip/voice/ai33.py`, `src/dclip/voice/minimax.py`, `src/dclip/voice/split.py` (chép từ `marketdesk\voice\`, đổi import, bỏ câu `marketdesk resume`)
- Test: `tests/test_voice.py`

**Interfaces:**
- Consumes: `edit.json` (đoạn `narration`), `Channel.voice`, `cfg.secret`, `whisper.transcribe`.
- Produces: `voice.run_voice(v, cfg, *, log, client=None, transcribe=None) -> dict` ghi `voice/<id>.mp3` + `voice/index.json` (kiến trúc 5.6); `voice.save_upload(v, segment_id, data: bytes, suffix: str) -> dict`.

- [ ] **Step 1: Viết test hỏng**
  - `test_run_voice_one_file_per_narration`: 3 đoạn narration → client giả được gọi 3 lần với đúng `voice_id`, `speed`; 3 file mp3 (ffmpeg tạo 1 giây im lặng làm giả); `index.json` có `duration` và `words` từ `transcribe` giả.
  - `test_run_voice_only_changed_segments`: chạy lần 2 sau khi sửa chữ 1 đoạn → client gọi 1 lần.
  - `test_run_voice_voice_changed_rereads_all`: đổi `voice_id` của kênh → đọc lại cả 3.
  - `test_run_voice_upload_provider_waits`: `provider: upload` và thiếu file đoạn → bước `voice` `cho-ban`, `why` liệt kê id đoạn còn thiếu; sau `save_upload` đủ thì `run_voice` `xong`.
  - `test_run_voice_missing_key_message`: thiếu `AI33_API_KEY` → bước `loi`, câu chứa "trang Cài đặt".
  - `test_removed_segments_files_cleaned`: đoạn bị xoá khỏi bảng dựng → file giọng của nó chuyển vào `.da-xoa` của kênh, mục khỏi `index.json`.
- [ ] **Step 2:** Chạy → FAIL. **Step 3:** Viết code (`hash` = sha1 của `provider|voice_id|speed|text`). **Step 4:** Chạy → PASS. Ghi `NOTICE.md`.
- [ ] **Step 5:** Commit `feat: giọng đọc từng đoạn lời bình`.

### Task 9: Đồ hoạ

**Files:**
- Create: `src/dclip/graphics.py`
- Test: `tests/test_graphics.py`

**Interfaces:**
- Produces (mọi hàm trả `Path` PNG 1920×1080 trong `out_dir`, tên `<sha1-12 của tham số>.png`, có rồi thì không vẽ lại):
  - `article_card(fact: dict, *, accent: str, out_dir: Path) -> Path` (tên miền + ngày, tiêu đề = `source_name`, đoạn văn = `quote`, phần trùng `claim` hoặc cả câu tô vàng `#FFE45C`).
  - `quote_card(text: str, source: str, *, accent: str, out_dir: Path) -> Path`.
  - `chapter_card(number: int, title: str, *, out_dir: Path) -> Path` ("CHAPTER THREE", tên chương in hoa).
  - `kinetic_background(label: str, *, chapter: int, out_dir: Path) -> Path` (gradient pastel theo chương, vạch dọc màu chủ, nhãn nhỏ in hoa; chừa vùng chữ giữa khung).
  - `NUMBER_WORDS` 1–12 cho "ONE…TWELVE".

- [ ] **Step 1: Viết test hỏng**
  - `test_cards_size_and_cache`: mỗi hàm trả PNG 1920×1080; gọi lại cùng tham số → cùng file, `mtime` không đổi.
  - `test_article_card_long_quote_wraps`: câu trích 400 ký tự → không lỗi, chữ không vượt thẻ (kiểm bằng hàm đo `fits()` trả `True`).
  - `test_chapter_card_number_words`: `chapter_card(3, "When the plug says no")` vẽ có chữ "CHAPTER THREE" (kiểm qua hàm dựng chuỗi `chapter_kicker(3) == "CHAPTER THREE"`).
  - `test_unicode_and_missing_font`: phông không có trên máy → dùng `segoeui.ttf` hoặc phông mặc định, không lỗi.
- [ ] **Step 2:** Chạy → FAIL. **Step 3:** Viết code bằng Pillow theo phong cách thiết kế 6.7. **Step 4:** Chạy → PASS.
- [ ] **Step 5:** Commit `feat: đồ hoạ thẻ bài báo, trích dẫn, chương, nền chữ động`.

### Task 10: Dòng thời gian và bản nháp CapCut

**Files:**
- Create: `src/dclip/timeline.py` (dataclass chép `dungphim\desk.py`: `Key`, `Media`, `Clip`, `Timeline`, `measure_text`; thêm `build_timeline`)
- Create: `src/dclip/capcut/__init__.py`, `capcut/khung.py` (chép nguyên `capcut_khung.py`), `capcut/writer.py` (chép `_Writer`, `write_draft`, bảng chuyển cảnh/hiệu ứng, `_font_file` từ `capcut.py`), `capcut/install.py` (chép `CapCutHome`, `find_capcut`, `capcut_running`, `draft_of`, `install`, `_set_aside`…; file dấu `MARK = "dclip.json"`, đuôi thư mục `-dclip`, tên ẩn `.dclip-moi-`, `.dclip-cu-`, bản lưu `root_meta_info.json.dclip-bak`)
- Create: `src/dclip/export.py`
- Test: `tests/test_timeline.py`, `tests/test_capcut_writer.py`, `tests/test_capcut_install.py`, `tests/test_export.py`

**Interfaces:**
- Consumes: `edit.json`, `clips/index.json`, `voice/index.json`, `graphics.*`, `captions.*`, `Channel.brand`.
- Produces:
  - `timeline.build_timeline(edit, clips, voice_index, *, folder: Path, channel: Channel, graphics_dir: Path) -> Timeline` theo bảng ở kiến trúc mục 6.
  - `capcut.writer.write_draft(timeline, folder, *, name, draft_root, copy_under=None) -> list[str]`.
  - `capcut.install.install(built, home, *, channel_id, slug, title, trash, log) -> Path`.
  - `export.run_capcut(v, cfg, *, log, home=None, running=None) -> dict` ghi `capcut.json`.

- [ ] **Step 1: Viết test hỏng**
  - `test_build_timeline_layout`: bảng dựng [chapter, clip k01 2–12 s, narration kinetic 3 cụm (giọng 4 giây), narration article, narration broll] →
    - track `hinh`: thẻ chương 0–2,5; clip 2,5–12,5 `source_in` 2, nền `blur`; nền kinetic 12,5–16,75; …; broll `volume` 0;
    - track `giong`: giọng bắt đầu đúng đầu mỗi đoạn narration;
    - track `chu`: @tên của k01 suốt đoạn clip; 3 đoạn chữ kinetic bắt đầu ở mốc chữ đầu mỗi cụm, cùng kết thúc ở cuối đoạn;
    - `captions` có cụm của clip (giờ đã cộng đầu đoạn) và cụm lời bình article/broll.
  - `test_build_timeline_no_gaps`: các đoạn track `hinh` nối liền, tổng = tổng độ dài.
  - `test_write_draft_files` (chép từ test CapCut của DVideoPro, rút gọn): có `draft_content.json`, `Timelines/<id>/draft_content.json` giống từng byte, `draft_meta_info.json` có `draft_name`; đoạn clip có `source_timerange.start` đúng µs; canvas blur ở track hình dưới cùng.
  - `test_write_draft_unicode_path`: thư mục `Bản nháp có dấu` → chạy, đường dẫn vật liệu dùng `/`.
  - `test_install_new_and_reexport`: `CapCutHome` giả trong `tmp_path` (`root_meta_info.json` có 1 dự án của người dùng) → lần đầu thêm mục, giữ mục cũ, có `root_meta_info.json.dclip-bak`; lần hai thay đúng thư mục có `dclip.json` khớp, bản cũ vào `trash`.
  - `test_install_never_touches_user_draft_same_name`: thư mục trùng tên nhưng không có file dấu → bản mới thành `<tên>-dclip-2`.
  - `test_run_capcut_refuses_when_running`: `running=lambda: True` → `CapCutOpen`, câu "Đóng CapCut", không tạo gì trong thư mục CapCut giả; bước `capcut` `cho-ban`.
  - `test_run_capcut_no_capcut`: `home=None` và không tìm thấy → `loi`, câu "Cài CapCut PC rồi mở nó một lần".
  - `test_run_capcut_writes_capcut_json`: có `notes`, `fingerprint`; bước `xong`.
- [ ] **Step 2:** Chạy → FAIL.
- [ ] **Step 3:** Chép và cắt gọn bộ ghi (bỏ phần Concat, `fingerprint(project)`, `_name_beats`; giữ nguyên logic `lanes`, `canvas`, `text`, `keyframes`). Viết `build_timeline`, `run_capcut` (vẽ đồ hoạ → dựng dòng thời gian → `write_draft` vào `capcut-tam/` → `install`). Tên đoạn hình = id đoạn bảng dựng, để nhật ký "thêm tay" nói được đoạn nào. Ghi `NOTICE.md` với hash `git -C D:\Tools rev-parse HEAD`.
- [ ] **Step 4:** Chạy → PASS.
- [ ] **Step 5:** Commit `feat: dòng thời gian và bản nháp CapCut`.

### Task 11: Hàng việc và chạy bước

**Files:**
- Create: `src/dclip/jobs.py`, `src/dclip/steps.py`
- Test: `tests/test_jobs.py`, `tests/test_steps.py`

**Interfaces:**
- Consumes: `run_outline`, `run_clips`, `run_edit`, `run_voice`, `run_capcut`, `set_step`, `log.RunLog`.
- Produces:
  - `jobs.Jobs(max_workers_per_channel=1)`; `.submit(channel_id, key, fn) -> Job`; `.get(key) -> Job | None`; `.stop(key)`; `Job` có `status` (`cho|chay|xong|loi|da-dung`), `log: RunLog`, `started`, `error`. Cùng `key` đang chạy hay đang chờ thì không thêm lần nữa.
  - `jobs.StopFlag` (`.set()`, `.raise_if_set()` ném `Stopped`); các bước kiểm cờ giữa các clip, các đoạn giọng, các lô AI.
  - `steps.RUNNERS: dict[str, Callable]`; `steps.run_step(v, cfg, step, *, jobs, from_ui=True) -> Job`; `steps.continue_video(v, cfg, *, jobs) -> Job | None` (chạy bước đầu tiên chưa `xong`; dừng sau bước có trong `stop_after` với `cho-ban` + `why`).
- [ ] **Step 1: Viết test hỏng**
  - `test_jobs_one_at_a_time_per_channel`: 2 việc cùng kênh → việc 2 chỉ chạy sau việc 1; 2 kênh khác nhau → chạy song song.
  - `test_jobs_stop_marks_step_stopped`: việc kiểm cờ trong vòng lặp → `stop` → `da-dung`, bước video `da-dung`.
  - `test_jobs_error_marks_step_loi_with_user_message`: runner ném `UserError("…")` → bước `loi`, `error` đúng câu; lỗi lạ → câu "Lỗi không mong đợi, xem nhật ký" và traceback chỉ trong file nhật ký.
  - `test_continue_video_stops_after_outline`: `stop_after: ["outline"]` → chạy outline xong, bước `clips` `cho-ban` với `why` "Tải clip vào thư mục clips rồi bấm Nhận clip".
  - `test_whisper_lock_shared_across_channels`: hai kênh cùng nhận clip, `transcribe` giả ghi giờ vào/ra → không chồng nhau.
- [ ] **Step 2:** Chạy → FAIL. **Step 3:** Viết code (luồng `threading`, không asyncio cho việc nặng). **Step 4:** Chạy → PASS.
- [ ] **Step 5:** Commit `feat: hàng việc theo kênh, dừng, chạy tiếp`.

### Task 12: API web

**Files:**
- Create: `src/dclip/web/__init__.py`
- Test: `tests/test_web.py` (FastAPI `TestClient`)

**Interfaces:**
- Consumes: mọi module trên.
- Produces: `web.create_app(cfg: Config, *, jobs: Jobs | None = None, fakes: dict | None = None) -> FastAPI` (`fakes` thay `ask`, `transcribe`, `client`, `home`, `running` cho test và chế độ `serve --fake`). Các route (JSON; lỗi `UserError` → 400 `{"error": "<câu tiếng Việt>"}`):
  - `GET /api/settings`, `POST /api/settings` (gộp `config.yaml`), `POST /api/settings/key` `{name, value}` (trả `{"name", "has": true}`, không bao giờ trả giá trị).
  - `GET/POST /api/channels`, `GET/PUT /api/channels/{cid}`, `GET/PUT /api/channels/{cid}/style`.
  - `GET/POST /api/channels/{cid}/videos`, `GET /api/channels/{cid}/videos/{vid}` (video + state + job đang chạy).
  - `POST …/videos/{vid}/run/{step}`, `POST …/continue`, `POST …/stop`, `GET …/log` (500 dòng cuối).
  - `GET/PUT …/outline` (PUT chỉ cho sửa `keep` của fact và chữ của slot), `GET …/clips`, `PUT …/clips/{kid}` (`handle`, `source_url`, `skip`), `POST …/clips/upload` (nhiều file, ghi vào `clips/`), `POST …/clips/{kid}/source` (dán link → oEmbed).
  - `GET …/media/{kid}` (stream clip, hỗ trợ `Range`), `GET …/sheet/{kid}`.
  - `GET/PUT …/edit` (PUT chạy `validate` trước khi ghi, trả cảnh báo), `POST …/edit/{gid}/rewrite` `{note}`, `GET …/edit/stats`, `GET …/edit/{gid}/preview.png` (đồ hoạ của đoạn).
  - `POST …/voice/{gid}/upload`, `GET …/voice/{gid}.mp3`.
  - `POST …/open-folder/{what}` (`clips|xuat-ban|video`, mở Explorer).
  - `GET /` và `/static/*`.
- [ ] **Step 1: Viết test hỏng**
  - `test_settings_key_never_returned`: đặt khoá rồi `GET /api/settings` → không có giá trị khoá trong toàn bộ thân trả về.
  - `test_create_channel_and_video_flow`: tạo kênh → tạo video → `GET` video có 5 bước.
  - `test_user_error_is_400_vietnamese`.
  - `test_media_range_request`: header `Range: bytes=0-99` → 206, 100 byte.
  - `test_put_edit_validates`: PUT bảng dựng có `out` vượt độ dài → 200, trả `warnings`, file đã kẹp.
  - `test_upload_clip_unicode_name`: tải lên `clip của tôi.mp4` → nằm trong `clips/`, `GET clips` thấy sau khi quét.
  - `test_put_outline_only_keep_and_slot_text`: PUT đổi `url` của fact → bị bỏ qua, `keep` thì đổi.
- [ ] **Step 2:** Chạy → FAIL. **Step 3:** Viết code. **Step 4:** Chạy → PASS.
- [ ] **Step 5:** Commit `feat: API web`.

### Task 13: Giao diện

**Files:**
- Create: `src/dclip/web/static/index.html`, `app.js` (bộ định tuyến hash, gọi API, thông báo lỗi), `style.css`, `pages/channels.js`, `pages/videos.js`, `pages/video.js`, `pages/outline.js`, `pages/clips.js`, `pages/edit.js`, `pages/voice.js`, `pages/capcut.js`, `pages/settings.js`
- Create: `src/dclip/fake.py`: `fakes() -> dict` dùng cho `python -m dclip serve --fake` (AI trả mẫu cố định trong `tests/fixtures/fake_ai/<bước>.json`, Whisper trả lời mẫu, giọng là 1 giây im lặng, CapCut giả trong `%TEMP%`). Chỉ chạy khi có `--fake`; trang hiện dải đỏ "Chế độ giả".
- Test: `tests/test_static.py` (mọi file JS được phục vụ; `index.html` tham chiếu đúng file có thật), kiểm tay trên trình duyệt ở Step 3

**Interfaces:**
- Consumes: API Task 12.
- Produces: các trang như thiết kế 6.12:
  - Thanh trên: ô chọn kênh (cuối có "＋ Kênh mới…"), mục **Video**, **Kênh**, **Cài đặt**.
  - **Video:** danh sách thẻ video (chủ đề, ngày, nhãn bước hiện tại), nút **Video mới** (chủ đề, link, ghi chú).
  - **Một video:** dải 5 bước có trạng thái, nút **Chạy tiếp**, menu **Chạy lại từ…**, **Tạm dừng**, ô nhật ký tự cuộn (đứng yên khi đang kéo đọc). Mỗi bước một thẻ:
    - **Dàn ý & tìm clip:** chương, slot (mô tả, độ dài, nút link 5 nền tảng mở thẻ mới, nút chép danh sách tìm), fact (màu theo `check`, nút Giữ/Bỏ, link nguồn), mục **Cách tải clip**, nút **Mở thư mục clip**.
    - **Clip:** vùng kéo thả, nút **Nhận clip**, bảng clip (ảnh khung hình, độ dài, tóm tắt, ô @tên, ô link gốc + nút **Lấy @tên**, ô Bỏ), danh sách slot chưa có clip kèm link tìm.
    - **Bảng dựng:** thanh tổng (`stats`), danh sách đoạn kéo đổi thứ tự; đoạn clip có trình phát đúng `in`–`out`, nút ±0,5 giây; đoạn lời bình có ô chữ, chọn kiểu hình, ảnh xem trước đồ hoạ; nút **AI viết lại đoạn này** + ô ghi chú; nút **Thêm đoạn** (clip, lời bình, chương) và **Xoá**; **Lưu**, **Duyệt & chạy tiếp**.
    - **Giọng:** từng đoạn có trình phát, độ dài, nút tải giọng lên (khi `upload`).
    - **CapCut:** nút **Xuất sang CapCut** (hỏi lại nếu đã xuất), trạng thái, các dòng "thêm tay", nút **Mở CapCut**.
  - **Kênh:** tên, giọng (nhà cung cấp, mã giọng, tốc độ), màu chủ, phông, kênh đối thủ, độ dài mục tiêu, disclaimer, công tắc dừng chờ duyệt, ô sửa `style.md`.
  - **Cài đặt:** khoá (chỉ hiện đã có/chưa có), bộ máy AI theo bước, số clip mỗi lô, mô hình và thiết bị Whisper, thư mục dữ liệu, thư mục bản nháp CapCut.
- [ ] **Step 1:** Viết `tests/test_static.py` → FAIL. **Step 2:** Viết giao diện. Chạy test → PASS.
- [ ] **Step 3:** Mở `python -m dclip serve --fake` trên Browser pane, dữ liệu trong thư mục tạm, đi hết: tạo kênh → video → dàn ý → tải 3 clip fixture → nhận clip → bảng dựng (sửa, kéo, thêm, xoá đoạn) → giọng → xuất (CapCut giả). Chụp màn hình từng trang, sửa chỗ vỡ bố cục.
- [ ] **Step 4:** Commit `feat: giao diện DClip`.

### Task 14: Cửa sổ app, DClip.cmd, kiểm thật

**Files:**
- Create: `src/dclip/desktop.py` (chép phần mở cửa sổ Chrome/Edge chế độ app, hồ sơ riêng `%LOCALAPPDATA%\DClip\cua-so`, một cửa sổ duy nhất, đóng cửa sổ thì tắt máy chủ sau khi việc đang chạy xong), `src/dclip/__main__.py` (`app`, `serve`), `DClip.cmd`, `README.md` (mở app, kiểm thử)
- Test: `tests/test_desktop.py` (chọn trình duyệt: có Chrome thì Chrome, không thì Edge; cổng bận thì báo câu tiếng Việt)

**Interfaces:**
- Consumes: `web.create_app(cfg)`, `jobs`.
- Produces: `desktop.run_app(root: Path) -> None`.

- [ ] **Step 1:** Viết test → FAIL. **Step 2:** Viết code → PASS. Commit `feat: cửa sổ app DClip`.
- [ ] **Step 3: Kiểm thật (`live`, có chủ kênh):**
  1. Bấm đúp `DClip.cmd` → cửa sổ DClip mở.
  2. Trang Cài đặt: chủ kênh dán khoá ai33 (hoặc MiniMax).
  3. Tạo kênh thử, video thử với một chủ đề thật.
  4. Chạy Dàn ý bằng `claude` thật → xem link tìm, số liệu đã kiểm.
  5. Chủ kênh tải 6–10 clip thật → Nhận clip (Whisper thật, `agy` xem clip thật).
  6. Bảng dựng bằng `claude` thật → sửa một đoạn → duyệt.
  7. Giọng thật → Xuất sang CapCut (CapCut đã đóng) → mở CapCut, phát thử toàn bộ.
  8. Ghi lại vào `docs/bao-cao/dot-1-kiem-that.md`: chỗ nào lệch phong cách (cỡ chữ, vị trí @tên, nền mờ, phụ đề), dòng "thêm tay", thời gian từng bước, lượt AI đã dùng.
- [ ] **Step 4:** Sửa các lỗi chặn tìm thấy khi kiểm thật (mỗi lỗi một commit có test). Commit báo cáo `docs: báo cáo kiểm thật đợt 1`.

---

## Bổ sung 2026-12-18: hiệu ứng theo mẫu

Chủ kênh duyệt thêm mục 1–7 trong `docs/tham-khao/hieu-ung-va-cach-edit.md` vào Đợt 1. Làm Task 15 và 16 **trước** Task 14.

### Task 15: Phụ đề, dừng hình, âm lượng, chuyển cảnh, chuyển động

**Files:** `clips.py`, `prompts/inspect.md`, `prompts/edit.md`, `edit.py`, `media.py`, `voice/__init__.py`, `timeline.py`, `export.py`, `channels.py`, `fake.py`, `web/__init__.py`, `web/static/pages/edit.js`, `pages/clips.js`, `pages/channels.js`, tests.

**Interfaces:**
- `clips.json`: mỗi clip thêm `has_captions: bool` (AI xem clip điền: clip có chữ phụ đề in sẵn) và `lufs: float | null`.
- `voice/index.json`: mỗi đoạn thêm `lufs: float | null`.
- `edit.json`:
  - Đoạn `clip` thêm `captions: bool`, mặc định `not has_captions`.
  - Lời bình có thêm kiểu hình `freeze` với `freeze: {clip, at}`. Thiếu hoặc sai thì lấy clip của đoạn clip gần nhất phía trước, ở giây ra trừ 0,1. Không có thì đổi sang chữ động.
- `channel.brand.freeze`: `"dim"` (mặc định) | `"mono"`.
- `media.loudness(path) -> float | None` (LUFS tích hợp, ffmpeg `ebur128`). `media.freeze_frame(path, at, out, *, style) -> Path` (PNG, `dim` = tối 45%, `mono` = đen trắng và tối 25%).
- `timeline.gain(lufs) -> float`: đưa về −16 LUFS, kẹp trong khoảng 0,25–4,0. Không đo được thì trả 1,0.

**Hành vi:**
- Phụ đề DClip chỉ thêm cho đoạn clip có `captions` true.
- Âm lượng từng đoạn clip và giọng lấy theo `gain`. Bước CapCut đo bổ sung những file còn thiếu `lufs`.
- Track `hinh`: đoạn nào đứng sau đoạn khác mà không phải cặp video–video thì có `transition_in` = `concat.dissolve` 0,4 giây.
- Zoom chậm (khoá `scale` 1,00 → 1,05) trên clip, b-roll và dừng hình.

**Tests:**
- `test_inspect_has_captions`
- `test_validate_captions_default`
- `test_validate_freeze_defaults_to_previous_clip`
- `test_build_timeline_skips_captions_for_burned_in`
- `test_build_timeline_freeze`
- `test_build_timeline_dissolve_rules`
- `test_build_timeline_gain`
- `test_loudness_and_freeze_frame` (ffmpeg thật)
- `test_run_capcut_measures_missing_loudness`

Commit `feat: phụ đề theo clip, dừng hình, cân âm lượng, chuyển cảnh`.

### Task 16: Thẻ bài báo động, thẻ trích lời cạnh clip

**Interfaces:**
- `graphics.article_layers(fact, *, accent, out_dir, steps=4) -> (nền: Path, thẻ: list[Path])`. Thẻ là PNG trong suốt 1920×1080; ảnh thứ i tô vàng i/steps số chữ của câu trích.
- `graphics.pull_quote_card(words: list[str], dark: int, source: str, *, accent, out_dir) -> Path`. PNG trong suốt, thẻ trắng nằm nửa trái. `dark` từ đầu được tô đậm, còn lại xám. Từ có chữ số được tô hồng.
- Đoạn `clip` thêm `pull_quote: {text, start, end}` (giây trong clip, nằm trong `in`–`out`).

**Hành vi:**
- Timeline thêm track `the` giữa `chu` và `hinh`.
- Thẻ bài báo: nền đặt ở `hinh`. Các ảnh thẻ đặt ở `the`, đổi ảnh theo mốc từ 0,5 giây tới 70% độ dài đoạn. Ảnh đầu trượt lên (offsetY 0,06 → 0) và hiện dần (opacity 0 → 1) trong 0,4 giây.
- Đoạn clip có `pull_quote`: clip lệch phải `offset_x` 0,2, @tên đi theo mép trái của clip. Thẻ đặt ở `the` từ `start`, mỗi từ trong lời chép Whisper của clip một ảnh (tối đa 14), giữ tới hết đoạn.

**Tests:**
- `test_article_layers_progress`
- `test_pull_quote_card`
- `test_validate_pull_quote`
- `test_build_timeline_article_layers`
- `test_build_timeline_pull_quote`

Commit `feat: thẻ bài báo động, thẻ trích lời cạnh clip`.

---

## Bổ sung 2026-12-18 (2): kịch bản dán sẵn, giọng có sẵn

Chủ kênh duyệt: hộp Video mới có thêm **kịch bản của bạn** (dán hoặc file .txt) và **giọng của bạn** (một file cả bài hoặc nhiều file ghép theo tên). Lời bình giữ đúng từng chữ. Có giọng của bạn thì chữ lời bình bị khoá. Có giọng mà không có kịch bản thì lấy lời chép làm kịch bản. Làm **trước** bước kiểm thật của Task 14.

### Task 17: Kịch bản và giọng của bạn

**Files:**
- Create: `src/dclip/own.py`, `src/dclip/prompts/edit-own.md`.
- Modify: `outline.py`, `prompts/outline.md`, `edit.py`, `voice/__init__.py`, `steps.py` (nếu cần), `fake.py`, `web/__init__.py`, `web/static/pages/videos.js`, `pages/video.js`, `pages/edit.js`.
- Test: `tests/test_own.py`, `tests/test_web.py`.

**Interfaces (`own.py`):**
- `SCRIPT_FILE = "script.txt"`, thư mục giọng `voice/goc/`.
- `save_script(v, text)`, `read_script(v) -> str | None`, `script_lines(text) -> list[str]` (theo đoạn rồi theo câu, giữ nguyên chữ).
- `save_voice_parts(v, parts: list[tuple[str, bytes]])`: lưu `voice/goc/NN<đuôi>` theo thứ tự tên tự nhiên, thay bộ cũ. `has_own_voice(v) -> bool`.
- `joined_voice(v) -> Path`: nối các phần thành `voice/goc/ca-bai.mp3`.
- `voice_words(v, cfg, transcribe) -> list[Word]`: chép lời cả bài, lưu `voice/goc/words.json` theo hash các phần.
- `ensure_script(v, cfg, transcribe, log)`: có giọng mà chưa có kịch bản thì ghi lời chép thành kịch bản.
- `align(lines, words) -> (spans: list[tuple[float, float] | None], matched: float)`: mốc đầu và cuối từng câu kịch bản, cùng tỉ lệ chữ khớp.

**Hành vi:**
- **Dàn ý:** có kịch bản thì lời nhắc kèm kịch bản. AI chia chương, chỗ clip và số liệu theo kịch bản, không viết câu chuyện mới.
- **Bảng dựng:** có kịch bản thì dùng `edit-own.md`. Kịch bản đưa vào dạng câu đánh số `L1…Ln`. Đoạn lời bình trả `lines: {from, to}`.
  - `validate(..., script=lines)` điền `text` đúng chữ từ kịch bản.
  - Bỏ phần chồng lên câu đã dùng. Câu bị sót thì chèn thành đoạn chữ động ngay sau đoạn trước nó, kèm cảnh báo.
  - Có giọng của bạn mà đoạn lời bình không có `lines` thì bỏ đoạn, kèm cảnh báo. Lúc lưu bảng dựng, `text` luôn lấy lại từ `lines` (chữ bị khoá).
- **Giọng:** có giọng của bạn thì không cần mã giọng.
  - Chép lời cả bài, khớp với kịch bản. Khớp dưới 50% thì báo lỗi "Giọng không khớp kịch bản".
  - Mỗi đoạn lời bình được cắt `voice/gNN.mp3` từ đầu câu `from` (lùi 0,08 giây) tới cuối câu `to` (thêm 0,15 giây, không quá đầu câu sau), kèm mốc chữ đã dời về 0.
  - Đoạn nào cũng có hash `goc|…|from|to`, nên chạy lại không cắt lại.
- **Web:** `GET/PUT …/script`, `POST …/own-voice` (nhiều file), `GET …/own` → `{script, voice_files, matched}`.
- **Giao diện:**
  - Hộp Video mới có mục Kịch bản (AI viết / dán / file .txt) và Giọng (giọng kênh / file của bạn).
  - Trang video có thẻ "Kịch bản & giọng".
  - Bảng dựng khoá ô chữ lời bình và ẩn "＋ Lời bình" khi có giọng của bạn.

**Tests:**
- `test_script_lines`
- `test_save_voice_parts_order`
- `test_align_spans`
- `test_ensure_script_from_voice`
- `test_outline_prompt_has_script`
- `test_edit_own_fills_text_and_gaps`
- `test_edit_own_voice_locks_text`
- `test_voice_cuts_own_voice`
- `test_voice_own_mismatch_error`
- `test_web_script_and_own_voice`

Commit `feat: kịch bản và giọng có sẵn`.

---

## Bổ sung 2026-12-18 (3): AI làm từ A–Z

Chủ kênh duyệt: bấm một nút là AI làm từ A đến Z, kể cả chọn chủ đề. Chủ kênh chỉ tải clip. Có thêm AI tự soát kịch bản và giọng, và các nút sửa tay. Làm trước bước kiểm thật của Task 14.

### Task 18: AI làm từ A–Z

**Files:**
- Create: `src/dclip/publish.py`, `prompts/topic.md`, `prompts/review.md`, `prompts/publish.md`, `web/static/pages/publish.js`, `tests/test_auto.py`.
- Modify: `videos.py`, `steps.py`, `outline.py`, `edit.py`, `voice/__init__.py`, `fake.py`, `web/__init__.py`, `pages/videos.js`, `pages/video.js`, `pages/voice.js`, `pages/edit.js`.

**Interfaces:**
- `Video` gains `auto: bool`, `voice_mode: "" | "tts" | "segments"` and `hint: str`.
  - `create_video(..., auto=False, voice_mode="", hint="")`.
  - When `auto` is set, the topic may be empty. The video id is then `YYYYMMDD-a-z`.
- `videos.stops_after(v, step)`: true when `step` is in `channel.stop_after` and the video is not `auto`.
- `outline.pick_topic(v, cfg, *, log, ask)`:
  - The AI (web search) picks a topic that is not one of the channel's existing videos.
  - It writes `topic`, `links` and `notes` into video.json.
  - `run_outline` calls it when `auto` is set and the topic is empty.
- Voice:
  - `voice.provider_for(v)` returns `own | upload | ai33 | minimax`.
  - `voice.check_take(text, words, duration) -> str` returns the problem, or `""` when the take is fine:
    - fewer than 85% of the words match;
    - more than 0.75 s or less than 0.2 s per word;
    - a silence of over 1.5 s.
  - With TTS, a faulty segment is read again at most `RETAKES = 2` times. `item["check"]` keeps the last problem.
- `voice.redo_segment(v, cfg, gid, *, text=None, client, transcribe)`: reads one segment again, after changing its text if a new text is given.
  - Refused for own voice.
  - With per-segment uploads, changing the text drops the old file.
- `edit.review_board(v, cfg, *, log, ask)`:
  - The AI reviews the board against the style book and returns `changes [{id, text, reason}]`, for narration only.
  - With the owner's own script it only adds warnings and changes nothing.
  - The result is saved in `edit["review"]`. `run_edit` calls it when `auto` is set.
- `publish.run_publish(v, cfg, *, log, ask) -> publish.json` with:
  - `titles` (3–5);
  - `thumbnail {texts, image_prompt}`;
  - `description`, followed by the disclaimer and the sources of the facts used in the board.
  - `continue_video` runs it after CapCut when `auto` is set.
- Web:
  - `POST …/videos/auto {voice_mode, hint}`;
  - `POST …/new-topic`;
  - `POST …/voice/{gid}/redo {text?}`;
  - `POST …/edit/review`;
  - `GET/POST …/publish`;
  - `POST …/videos` accepts `voice_mode`.

**Tests:**
- `test_auto_video_id_and_fields`
- `test_auto_ignores_stop_after`
- `test_pick_topic`
- `test_new_topic`
- `test_provider_for`
- `test_check_take`
- `test_tts_retakes_bad_segment`
- `test_redo_segment_text`
- `test_review_board_changes`
- `test_review_board_own_script_only_warns`
- `test_publish`
- `test_web_auto_flow_fake` (fake mode: the button runs the outline, then waits for clips).

Commits: `feat: …` for each part.
