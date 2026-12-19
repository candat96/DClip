# Quyết định và việc hoãn — Đợt 1

Chép từ sổ theo dõi khi khép đợt (2026-12-19). Mỗi dòng: điều đã quyết — vì sao — giá nếu sai.

## Quyết định (Ruling)

- Setup: Ruling: work on branch dot-1-xuong-song in the main checkout, no worktree — repo is new with docs only, nothing else to isolate — cost if wrong: none, branch can be discarded.
- - T5 clips/.work/<id>/words.json (arch §5) vs design 6.5 `clips/<id>.words.json` — Ruling: follow arch (plan names arch as canonical) — cost: none.
- - T12 create_app(fakes) ↔ T13 fake.py fakes() — fake.py not listed in arch §3 — Ruling: add to arch §3 in T13 commit — cost: none.
- Task 1: Ruling: config.yaml not committed (in .gitignore); defaults live in config.py — the app writes config.yaml from the Settings page, committing it would put the owner's settings into git — cost if wrong: none, file created on first save.
- Task 5: Ruling: contact_sheet takes optional duration= so scan does not probe twice; scan_clips takes optional stop= (StopFlag, Task 11) — small additions to the brief's signatures — cost: none.
- Task 6: Ruling: clip whose AI answer is missing stays da-chep-loi (picked up next run) instead of failing the batch; @handle from AI accepted only if it starts with @ and handle_from is not tay/link — cost if wrong: handle must be typed by hand.
- Task 7: Ruling: validate(..., renumber=False) — ids renumbered g01… only for fresh AI output; owner edits keep ids (only duplicates/missing get new ones) so the voice cache keyed by segment survives reordering — cost if wrong: none.
- Task 7: Ruling: stats(edit, clips, voice_index, outline=None) — unchecked_facts needs the outline, not in the brief's signature — cost: none.
- Task 7: Ruling: added edit.save_edit(v, edit) and videos.mark_later_stale(v, step) for owner edits (Review Focus #4) — used by API PUT and rewrite — cost: none.
- Task 7: Ruling: usable fact = keep True, or keep null and check da-kiem — matches brief's test — cost: owner must press Giữ for unverified numbers.
- Task 8: Ruling: voice cache reuses a file by text hash even when the segment id changed (reorder), not only by id — avoids paying TTS again after the owner reorders — cost: none.
- Task 8: Ruling: run_voice sets step loi itself on UserError and re-raises (brief test expects state loi); jobs layer will set the same — cost: none.
- Task 8: Ruling: VoiceError and without_queries live in dclip/errors.py (avoid voice/__init__ circular import) — cost: none.
- Task 9: Ruling: fit test uses fit_text() directly; kinetic_background gets accent= kwarg (brand colour for bar/label); article card highlights the whole quote paragraph (not only the claim words) — cost if wrong: visual polish only.
- Task 10: Ruling: build_timeline(..., outline=None) extra kwarg — article/quote cards need the facts — cost: none.
- Task 10: Ruling: CapCut draft references clips/voice/graphics in the DClip data folder (copy_under=None) instead of copying media into the draft — keeps drafts small; draft breaks if the owner deletes the video folder — cost if wrong: owner must keep data folder.
- Task 10: Ruling: b-roll shorter than the narration falls back to kinetic background; b-roll start is pulled back to fit — cost: none.
- Task 10: Ruling: kinetic text = one CapCut text per caption cue, stacked left-aligned from 36% height, pages of 4 lines — cost: visual polish only.
- Task 11: Ruling: job key is per video (channel/video), not per step — one video never runs two steps at once — cost: none.
- Task 11: Ruling: step-state updates on error/stop live in steps._call (jobs stays generic); added steps.approve(v, "edit") for "Duyệt & chạy tiếp" so continue never re-runs an approved edit board — cost: none.
- Task 11: Ruling: WHISPER_LOCK is an RLock held by scan_clips and voice around the transcribe call (so injected fakes are serialized too) and by whisper.transcribe itself — cost: none.
- Task 11: Ruling: brief's run_step(..., from_ui=True) param replaced by fakes=dict (injection for tests and --fake mode) — cost: none.
- Task 12: Ruling: found Windows PermissionError when the UI reads state.json during os.replace — store retries read and replace up to 1 s, tmp name per thread — test_concurrent_read_while_replacing RED→GREEN — cost: none.
- Task 12: Ruling: voice audio route is …/voice/{gid}/audio (file may be .wav/.m4a from upload, not always .mp3); added /approve/{step}, PUT video, GET voice, GET capcut, POST /api/open-capcut — cost: none.
- Task 12: Ruling: rewrite endpoint runs synchronously (FastAPI threadpool), not as a job — one AI call, UI shows a spinner — cost: could overlap a running step of the same video.
- Task 13: Ruling: fake AI answers are built in code (dclip/fake.py), not tests/fixtures/fake_ai/*.json — answers must name the real clip ids in the prompt; fakes(cfg) takes cfg — cost: none.
- Task 13: Ruling: minimal __main__.py with `serve [--fake] [--port] [--root]` written now (Task 14 adds `app`) — walkthrough needs it — cost: none.
- Task 13: Ruling: added continue_video(start=) + POST /continue {"from"} for "Chạy lại từ…"; continue refuses to rerun an edit board waiting for approval (UserError pointing to Duyệt & chạy tiếp) — tests RED→GREEN — cost: none.
- Task 13: Ruling: segment reorder uses pointer events instead of HTML5 drag-and-drop (works with mouse/touch and automation), plus ↑/↓ buttons — cost: none.
- Task 13: Ruling: GET …/capcut and /api/open-capcut use the injected fake CapCut home in fake mode (was checking the real CapCut) — test RED→GREEN — cost: none.
- Task 15: Ruling: preview.png route also renders freeze segments (plan silent) — owner reviews the board by preview, a kinetic background there would mislead — cost if wrong: none.
- Task 15: Ruling: loudness measured for every usable clip (da-xem, not skipped), not only clips on the board — simpler, cached in index; extra ffmpeg passes on unused clips — cost if wrong: a few seconds per export.
- Task 15: Ruling: edit prompt tells AI to prefer `freeze` for narration commenting on the previous clip, kinetic for thesis/chapter openers — mirrors observed reference pacing — cost if wrong: AI mix needs prompt tuning.
- Task 16: Ruling: article_layers returns steps+1 cards (0..steps/steps tô) so the card can appear unhighlighted first — matches reference — cost if wrong: none.
- Task 16: Ruling: pull_quote only on vertical clips; validate drops it with a warning on landscape clips — a left-half card would cover a full-width clip — cost if wrong: owner cannot use pull quotes on landscape clips.
- Task 16: Ruling: pull quote card source line uses the clip's @handle; article segments shorter than 0.6 s show only the fully highlighted card — cost if wrong: none.
- Task 14: Ruling: added local-only middleware (Host/Origin must be 127.0.0.1/localhost/::1) from DVideoPro — protects API quota from foreign pages; tests now use base_url http://127.0.0.1 — cost if wrong: LAN access impossible (not a goal).
- Task 14: Ruling: added `dclip shortcut` command (create_shortcuts came with the port) — cost if wrong: none.
- Task 17: Ruling: create-video route unchanged; the dialog creates the video, then PUTs the script and POSTs voice files — reuses tested routes, no multipart create — if wrong: a failed upload leaves a video without its voice (the toast shows it, and the "Kịch bản & giọng" card can add it).
- Task 17: Ruling: script → sentences split by line and by . ! ? …; edit board segments reference lines {from,to}; text is filled from the script; missed lines are inserted as kinetic segments with a warning — guarantees word-for-word narration even when the AI skips lines — if wrong: the AI-chosen visual for an inserted line is lost (kinetic).
- Task 17: Ruling: alignment uses difflib SequenceMatcher over normalised tokens instead of porting DVideoPro align.py — simpler, and the script is the truth; only per-sentence start and end times are needed — if wrong: heavy number/abbreviation mismatches give less exact cut points (interpolated); below 50% match the step stops with "Giọng không khớp kịch bản".
- Task 17: Ruling: own voice without a script → whisper transcript becomes script.txt at the Dàn ý step — if wrong: the user must paste the script in the card.
- Task 17: Ruling: saving a new script marks steps after Clip as needing a rerun (outline is kept) — re-researching the outline for a wording change costs a lot — if wrong: the user picks "Chạy lại từ Dàn ý".
- Task 17: Ruling: fixed a pre-existing race in graphics._save (concurrent previews of identical images → WinError 32 → 500) — unique tmp name + accept the existing file on PermissionError.
- Task 18: Ruling: auto video id is YYYYMMDD-a-z (numbered on clash), topic filled in by the outline step — topic unknown at creation — folder name does not show the topic.
- Task 18: Ruling: voice self-check thresholds: ≥85% of words heard, 0.2–0.75 s per word, no silence over 1.5 s; TTS retakes at most 2 — plan values — a false alarm costs up to 2 paid re-reads per segment.
- Task 18: Ruling: the check also runs on per-segment uploads (marks red, never re-reads) — same problem, same signal — an accented take may show red needlessly.
- Task 18: Ruling: owner uploads are kept in TTS mode while the segment text is unchanged (hash "upload|sha1(text)"); older uploads with hash "upload" get re-read in TTS mode — otherwise the next voice run overwrote uploads — a pre-Task-18 upload in a TTS video is re-read once.
- Task 18: Ruling: a failed publish card does not fail the A–Z run; the log says so and the Đăng tab has Viết lại — packaging is optional — owner may miss the log line.
- Task 18: Ruling: the A–Z dialog offers only AI voice / per-segment upload (no whole-file voice) — the script does not exist until the board is built — owner must use the normal dialog for own voice.
- Task 18: Ruling: "Chủ đề khác" works only on A–Z videos; it clears topic, links and notes and reruns from Dàn ý; clips already in the folder stay — they may not fit the new topic — owner removes them by hand.
- Task 18: Ruling: a later review with no changes keeps the reasons from earlier reviews — owner asked to see why AI changed things — stale reasons stay until the segment is re-reviewed.
- Task 14: Ruling: PING_GRACE 90 s → 30 min plus a ping when the window becomes visible — Chrome freezes hidden/occluded app windows so pings stop; the server quit with the window still open — cost if wrong: a server outlives a crashed window by 30 min.
- Task 14: Ruling: clips summary names off-topic clips and the Clip tab shows "⚠ Lạc đề" whenever fits_topic is false — the log said "8 clip dùng được" while 6 were off-topic — cost: none.
- Task 14: Ruling: voice check compares text with numbers normalised (digits ↔ words, "2 ,000" → 2000) and rechecks kept takes for free — g20 was flagged at 80% and retaken twice (paid) for "Two thousand" vs "2 ,000" — cost if wrong: a real misread number passes the check.
- Task 14: Ruling: test voice for the live check is ai33 edge_en-US-ChristopherNeural (format confirmed from D:\Tools tests), chosen by Claude — owner can change it in channel settings — cost: none.
- Task 14: Ruling (owner feedback "đoạn đầu phải vào cái có video luôn"): AI boards always open on a clip — hook clip moved first, else a 6 s teaser of the first clip; prompts say so — cost if wrong: a deliberate text cold open is overridden.
- Task 14: Ruling (owner feedback "text như shit"): kinetic text drawn into PNG (dark documentary background, channel accent bar, sentence per line, earlier lines dimmed) instead of CapCut text over a pastel card — CapCut text misaligned with the preview; owner can no longer edit that text inside CapCut — cost: text edits go through DClip.
- Task 14: Ruling (owner request): 🎬 Xem thử — 720p MP4 from the same timeline, rendered with ffmpeg per shot (cached by hash), cuts instead of dissolves, entry fades/slides dropped — cost: preview is close to, not identical with, CapCut.
- Task 14: Ruling (owner feedback "giữa 2 video đọc nhiều quá… nửa phút"): AI boards cap narration after each clip at 30 s (words/2.6 + pad), cut tail segments and empty chapters, renumber chapters; owner scripts no longer force every line — skipped lines are named, not re-inserted as kinetic — reverses the Task 17 "every line used" behaviour — cost if wrong: owner lines silently dropped when clips are few (mitigated by the warning).
- Final: Ruling: declined-to-judge items (sync rewrite endpoint, draft media not copied, preview cuts, no idle() on put_edit/upload/put_clip, in-place clip replace not re-probed, word-count talk estimate, uploads in memory, amix normalize=0, reused clip ids) stand — each either an earlier ruling or no concrete user-facing failure found — cost if wrong: a rare race between a hand edit and a running job.

## Lỗi nhỏ để sau

- Task 18: minor (deferred): board warning "Đoạn ?: số liệu f3 …" shows "?" for segments not yet numbered (pre-existing in validate).
- Final: minor (deferred): preview concat list breaks if the data path contains an apostrophe (no escaping).
- Final: minor (deferred): re-render can hit PermissionError if the app is still streaming the old xem-thu.mp4.
- Final: minor (deferred): preview "stale" ignores outline.json and channel brand changes.
- Final: minor (deferred): Stop/first ffmpeg error waits for already-queued preview shots to drain.
- Final: minor (deferred): "Bỏ câu L…" warning blames missing clips even when the AI simply skipped the line.
- Final: minor (deferred): two route functions named get_preview in web/__init__.py.
- Final: minor (deferred): preview.js can show "0 phút 60 giây".

## Kết quả soát cuối

- Final review: fresh reviewer (opus subagent) over 77cd7a3..4d812d7 — verdict "with fixes": 1 Critical, 6 Important, 7 Minor.
- Final: fixed reused voice copied over a source still needed when segment ids shift (all segments got sentence A's audio) — test_reuse_after_ids_shift_keeps_each_sentence_audio RED→GREEN, suite 254/254
- Final: fixed upload mode counting a recording made for old text as done — test_upload_mode_asks_again_when_text_changed RED→GREEN, suite 254/254
- Final: fixed typing a clip @handle/source link marking the board for an AI rebuild (now only CapCut) — test_typing_a_handle_does_not_rebuild_the_board RED→GREEN, suite 254/254
- Final: fixed 30 s talk limit deleting chapter cards: cards and each chapter's opening line always kept, only extra lines cut — test_cut_keeps_chapter_cards_and_their_opening_line RED→GREEN, suite 254/254
- Final: fixed preview overlays looped at 30 fps (quadratic, 600 s timeout) → single-frame inputs — test_overlay_is_read_once_and_still_shows_late RED→GREEN, suite 254/254
- Final: fixed preview leaving 0.2–1 GB WAV per render and duplicate shots rendered twice at once — test_same_shot_is_made_once_and_sound_files_are_cleaned RED→GREEN, suite 254/254
