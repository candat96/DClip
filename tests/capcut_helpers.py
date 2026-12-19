"""Dữ liệu mẫu cho test dòng thời gian / CapCut."""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

from dclip.capcut.install import CapCutHome
from dclip.channels import create_channel
from dclip.clips import save_index, work_dir
from dclip.store import write_json_atomic
from dclip.videos import create_video

FACT = {"id": "f1", "claim": "1 in 4 stores", "source_name": "News", "url": "https://n.example/a", "date": "2025-06-03",
        "quote": "One in four stores overcharged.", "check": "da-kiem", "keep": None}
OUTLINE = {"topic": "T", "angle": "a", "thesis": [], "hook_slots": [], "chapters": [
    {"id": "c1", "title": "One", "point": "", "slots": [], "facts": [FACT]}]}

EDIT = {"version": 1, "warnings": [], "segments": [
    {"id": "g01", "kind": "chapter", "number": 1, "title": "When the plug says no"},
    {"id": "g02", "kind": "clip", "clip": "k01", "in": 0.5, "out": 2.5, "hook": False, "label": "Walmart · Texas",
     "fixes": [{"from": "helo", "to": "hello"}]},
    {"id": "g03", "kind": "narration", "text": "Chores cost time. Time is money. Nobody pays it back.", "visual": "kinetic",
     "label": "OHIO"},
    {"id": "g04", "kind": "narration", "text": "The state found errors.", "visual": "article", "fact": "f1"},
    {"id": "g05", "kind": "narration", "text": "Over the b-roll.", "visual": "broll", "broll": {"clip": "k02", "in": 0.5}},
]}

VOICE_WORDS = {
    "g03": [("Chores", 0.0, 0.4), ("cost", 0.45, 0.7), ("time.", 0.75, 1.1), ("Time", 1.4, 1.7), ("is", 1.75, 1.9),
            ("money.", 1.95, 2.4), ("Nobody", 2.8, 3.1), ("pays", 3.15, 3.4), ("it", 3.45, 3.55), ("back.", 3.6, 3.9)],
    "g04": [("The", 0.0, 0.2), ("state", 0.25, 0.6), ("found", 0.65, 0.9), ("errors.", 0.95, 1.5)],
    "g05": [("Over", 0.0, 0.3), ("the", 0.35, 0.45), ("b-roll.", 0.5, 1.0)],
}
VOICE_SECONDS = {"g03": 4.0, "g04": 2.0, "g05": 1.5}


def make_video(cfg, sample_clips, mp3: Path):
    ch = create_channel(cfg, "Kênh thử")
    v = create_video(ch, "Walmart price tags", [], "", today=date(2026, 12, 18))
    shutil.copy(sample_clips["doc"], v.clips_dir / "doc.mp4")
    shutil.copy(sample_clips["them"], v.clips_dir / "video của tôi (1).mp4")
    clips = {"clips": [
        {"id": "k01", "file": "clips/doc.mp4", "sha1": "a", "duration": 3.0, "width": 720, "height": 1280, "has_audio": True,
         "status": "da-xem", "error": "", "handle": "@shopper1", "source_url": "", "handle_from": "ai", "summary": "",
         "speaker": "", "place": "", "emotion": "", "best_lines": [], "privacy": [], "fits_topic": True, "slot_guess": "",
         "skip": False},
        {"id": "k02", "file": "clips/video của tôi (1).mp4", "sha1": "b", "duration": 2.0, "width": 720, "height": 1280,
         "has_audio": True, "status": "da-xem", "error": "", "handle": "", "source_url": "", "handle_from": "",
         "summary": "", "speaker": "", "place": "", "emotion": "", "best_lines": [], "privacy": [], "fits_topic": True,
         "slot_guess": "", "skip": False}]}
    save_index(v, clips)
    write_json_atomic(work_dir(v, "k01") / "words.json", {"words": [
        {"w": "helo", "s": 0.6, "e": 0.9}, {"w": "there", "s": 1.0, "e": 1.3}, {"w": "friend.", "s": 1.4, "e": 1.8}]})
    write_json_atomic(v.path("outline.json"), OUTLINE)
    write_json_atomic(v.path("edit.json"), EDIT)
    items = {}
    (v.folder / "voice").mkdir(exist_ok=True)
    for gid, words in VOICE_WORDS.items():
        shutil.copy(mp3, v.folder / "voice" / f"{gid}.mp3")
        items[gid] = {"hash": "x", "file": f"voice/{gid}.mp3", "duration": VOICE_SECONDS[gid],
                      "words": [{"w": w, "s": s, "e": e} for w, s, e in words]}
    write_json_atomic(v.folder / "voice" / "index.json", {"items": items})
    return v


def fake_capcut(base: Path, user_drafts: int = 1) -> CapCutHome:
    root = base / "CapCut" / "User Data" / "Projects" / "com.lveditor.draft"
    root.mkdir(parents=True)
    entries = []
    for i in range(user_drafts):
        d = root / f"Dự án của tôi {i}"
        d.mkdir()
        entries.append({"draft_fold_path": d.as_posix(), "draft_name": d.name, "draft_id": f"U{i}"})
    (root / "root_meta_info.json").write_text(json.dumps({"root_path": str(root), "all_draft_store": entries,
                                                          "draft_ids": user_drafts}, ensure_ascii=False), encoding="utf-8")
    return CapCutHome(base / "CapCut" / "Apps" / "CapCut.exe", root, root / "root_meta_info.json")
