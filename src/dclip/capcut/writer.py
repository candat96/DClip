"""Ghi dòng thời gian (`dclip.timeline.Timeline`) thành một thư mục bản nháp CapCut 10 (draft 360000 / 197.0.0).

Chép từ DVideoPro `capcut.py` (phần _Writer và write_draft). Thứ CapCut không nhận qua file bản nháp thì không ghi,
chỉ trả về dòng "Đoạn …: … — thêm tay trong CapCut".
"""

from __future__ import annotations

import copy
import json
import shutil
import time
import uuid
from pathlib import Path

from PIL import Image

from dclip.capcut import khung
from dclip.timeline import Clip, Key, Media, Timeline

WRITER_VERSION = 3  # (theo DVideoPro) 2 (12-14): cỡ chữ đo thật, đoạn chồng sang track phụ, hiệu ứng nhẹ tay; 3: khoá vị trí đủ cặp X/Y
US = 1_000_000
PHOTO_DURATION = 10_800_000_000  # CapCut ghi độ dài vật liệu ảnh là 3 giờ
LONG_PATH = 260  # đường dẫn từ chừng này ký tự trở lên được chép vào media/ với tên ngắn
_BLUR_LEVELS = (0.0625, 0.375, 0.75, 1.0)  # bốn mức nền mờ của CapCut
_TEXT_SIZE = 100.0  # cỡ chữ CapCut cho mỗi phần bề cao khung (0,05 khung → 5); đo trong CapCut 10 thật ngày 14-12
_TOUCH = 1000  # µs: hai đoạn hở hay chồng nhau dưới 1 ms là sai số làm tròn, coi như nối liền
_Y_UP = True  # CapCut: toạ độ Y dương là đi lên (Concat: dương là đi xuống); đúng trong CapCut 10 thật

# Chuyển cảnh: gói Concat → tài nguyên CapCut (mã lấy từ bảng của pyJianYingDraft, Apache-2.0). Không có ở đây: ghi nhật ký.
CAPCUT_TRANSITIONS: dict[str, dict] = {
    "concat.dissolve": {"name": "Dissolve", "resource_id": "6724846004274729480", "effect_id": "392FD26E-A514-4d0f-8950-EA4A20CB407C", "md5": "986161b2af25f7aa752278aa8b39c7b7", "is_overlap": False},
    "concat.blur-dissolve": {"name": "Blur", "resource_id": "6916426617455645186", "effect_id": "C5F81057-B249-4f1c-9F80-050CE6C2B25C", "md5": "fc1352435f88c6f284b6c6dce8552ffe", "is_overlap": False},
    "concat.fade-black": {"name": "Black Fade", "resource_id": "6724239388189921806", "effect_id": "7CBE3442-7B48-4a73-9391-C74FB7580D30", "md5": "3bca53e9f3dfa2c184fbee96438ea097", "is_overlap": False},
    "concat.flash-transition": {"name": "White Flash", "resource_id": "6724845376098013708", "effect_id": "B5F63066-4B98-4c8a-B4AD-1398E1D313F2", "md5": "b033ea56618d5b0f098071fb326bb02a", "is_overlap": False},
    "concat.zoom-transition": {"name": "Pull in", "resource_id": "6724226861666144779", "effect_id": "E27206B3-FFA0-4ea4-B6E7-44350CED4574", "md5": "4d5a316f2eae582e7d0604b47feb8c32", "is_overlap": False},
    "concat.light-leak-transition": {"name": "Light Beam", "resource_id": "6983988935890309634", "effect_id": "6C2B6DA1-DDD0-4a27-9D87-15857C68B656", "md5": "84525ee78728b5cce44c8404d9f50b0d", "is_overlap": False},
}
# Hiệu ứng cảnh: gói Concat → tài nguyên CapCut. params: [tên, giá trị] ghi vào bản nháp (khoảng 0..1, tên lấy từ
# extra.json của hiệu ứng trong Cache\effect của CapCut 10). Mặc định của CapCut gần tối đa làm ảnh nháy loạn, nên
# hạt phim, phim cũ, nhiễu số được đặt nhẹ tay như bên Concat (hạt 8/100, phim cũ 35/100, nhiễu số 10/100).
CAPCUT_ACCENTS: dict[str, dict] = {
    "concat.vignette": {"name": "Vignette", "resource_id": "6723086142658318860", "effect_id": "15206403", "params": [["effects_adjust_texture", 1.0]]},
    "concat.shake": {"name": "Camera Shake", "resource_id": "6863326875649839623", "effect_id": "15206571", "params": [["effects_adjust_range", 0.15], ["effects_adjust_speed", 0.33]]},
    "concat.light-leak": {"name": "Leak 1", "resource_id": "6815093106841489934", "effect_id": "15206864", "params": []},
    "concat.old-film": {"name": "Retro Film", "resource_id": "7034407144908657154", "effect_id": "15206723", "params": [["effects_adjust_speed", 0.15], ["effects_adjust_filter", 0.35]]},
    "concat.film-grain": {"name": "Grain", "resource_id": "6732693826135134734", "effect_id": "15207311", "params": [["effects_adjust_texture", 0.3]]},
    "concat.glitch": {"name": "Glitch", "resource_id": "6707050322696606222", "effect_id": "15206805", "params": [["effects_adjust_speed", 0.2], ["effects_adjust_filter", 0.3], ["effects_adjust_range", 0.15]]},
}
# Chế độ hoà trộn của lớp phủ: chưa lấy được mẫu CapCut nên chưa ghi; lớp phủ giữ độ trong, nhật ký báo thêm tay.
CAPCUT_BLEND: dict[str, str] = {}
# Màu của beat: gói màu Concat → thông số chỉnh màu sẵn có của CapCut (mục Điều chỉnh), để bạn chỉnh tay theo đúng số.
TONE_ADJUST: dict[str, dict[str, int]] = {
    "concat.cool-blue": {"Nhiệt độ": -25, "Tương phản": 12, "Bão hoà": -8},
    "concat.golden-hour": {"Nhiệt độ": 18, "Sắc thái": 6, "Bão hoà": 6},
    "concat.moody": {"Độ sáng": -12, "Tương phản": 15, "Bão hoà": -15},
    "concat.silver": {"Bão hoà": -100, "Tương phản": 10},
}
_KEY_TYPES = {"scale": ("KFTypeScaleX", "KFTypeScaleY"), "offsetX": ("KFTypePositionX",), "offsetY": ("KFTypePositionY",), "opacity": ("KFTypeAlpha",), "volume": ("KFTypeVolume",)}
_ALIGN = {"left": 0, "center": 1, "right": 2}
_NOTE = "Đoạn {label}: {what} — thêm tay trong CapCut"


def _id() -> str:
    return str(uuid.uuid4()).upper()


def us(seconds: float) -> int:
    return round(float(seconds) * US)


def _y(offset_y: float) -> float:
    return -2.0 * offset_y if _Y_UP else 2.0 * offset_y


def _rgb(colour: str) -> tuple[list[float], float]:
    text = str(colour or "#ffffff").lstrip("#")
    if len(text) == 3:
        text = "".join(c * 2 for c in text)
    rgb = [round(int(text[i : i + 2], 16) / 255, 4) for i in (0, 2, 4)]
    alpha = round(int(text[6:8], 16) / 255, 4) if len(text) >= 8 else 1.0
    return rgb, alpha


def _label(clip: Clip) -> str:
    if clip.name:
        return clip.name
    whole = int(clip.start)
    return f"lúc {whole // 60}:{whole % 60:02d}"


class _Writer:
    def __init__(self, timeline: Timeline, folder: Path, copy_under: Path | None = None) -> None:
        self.timeline = timeline
        self.folder = folder
        self.copy_under = Path(copy_under).resolve() if copy_under is not None else None
        self.content = copy.deepcopy(khung.CONTENT)
        self.materials = self.content["materials"]
        self.materials.setdefault("masks", [])
        self.notes: list[str] = []
        self.media_ids: dict[str, str] = {}
        self.plate: Path | None = None

    def note(self, clip: Clip, what: str) -> None:
        line = _NOTE.format(label=_label(clip), what=what)
        if line not in self.notes:
            self.notes.append(line)

    def add(self, group: str, item: dict) -> str:
        self.materials.setdefault(group, []).append(item)
        return item["id"]

    def fresh(self, template: dict, **values) -> dict:
        item = copy.deepcopy(template)
        item["id"] = _id()
        item.update(values)
        return item

    # ---------- vật liệu ----------

    def _file(self, path: Path) -> Path:
        """File cho CapCut dùng. File tool tự tạo (có thể bị dọn khi dựng lại) và file đường dẫn quá dài được chép vào media/."""
        path = Path(path).resolve()
        made = self.copy_under is not None and path.is_relative_to(self.copy_under) and not path.is_relative_to(self.folder)
        if len(str(path)) < LONG_PATH and not made:
            return path
        short = self.folder / "media" / f"{len(list((self.folder / 'media').glob('*'))) if (self.folder / 'media').is_dir() else 0:03d}{path.suffix}"
        short.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f"\\\\?\\{path}", short)
        return short

    def picture_material(self, media: Media) -> str:
        if media.id in self.media_ids:
            return self.media_ids[media.id]
        file = self._file(media.path)
        still = media.kind == "image"
        item = self.fresh(
            khung.VIDEO_MATERIAL,
            type="photo" if still else "video",
            path=file.as_posix(),
            material_name=file.name,
            duration=PHOTO_DURATION if still else us(media.duration),
            width=media.width,
            height=media.height,
            has_audio=bool(media.has_sound) and not still,
        )
        self.media_ids[media.id] = self.add("videos", item)
        return item["id"]

    def plate_material(self) -> str:
        if self.plate is None:
            self.plate = self.folder / "media" / "den.png"
            self.plate.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (160, 90), (0, 0, 0)).save(self.plate)
            item = self.fresh(khung.VIDEO_MATERIAL, type="photo", path=self.plate.as_posix(), material_name="den.png", duration=PHOTO_DURATION, width=160, height=90, has_audio=False)
            self.media_ids["__den__"] = self.add("videos", item)
        return self.media_ids["__den__"]

    def audio_material(self, media: Media) -> str:
        if media.id in self.media_ids:
            return self.media_ids[media.id]
        file = self._file(media.path)
        material_id = _id()
        item = {
            "app_id": 0, "category_id": "", "category_name": "local", "check_flag": 1, "copyright_limit_type": "none",
            "duration": us(media.duration), "effect_id": "", "formula_id": "", "id": material_id, "intensifies_path": "",
            "is_ai_clone_tone": False, "is_text_edit_overdub": False, "is_ugc": False, "local_material_id": material_id,
            "music_id": material_id, "name": file.name, "path": file.as_posix(), "query": "", "request_id": "", "resource_id": "",
            "search_id": "", "source_from": "", "source_platform": 0, "team_id": "", "text_id": "", "tone_category_id": "",
            "tone_category_name": "", "tone_effect_id": "", "tone_effect_name": "", "tone_platform": "", "tone_second_category_id": "",
            "tone_second_category_name": "", "tone_speaker": "", "tone_type": "", "type": "extract_music", "video_id": "", "wave_points": [],
        }
        self.media_ids[media.id] = self.add("audios", item)
        return material_id

    def common_refs(self, *, picture: bool) -> list[str]:
        refs = [self.add("speeds", self.fresh(khung.SPEED)), self.add("placeholder_infos", self.fresh(khung.PLACEHOLDER_INFO))]
        if picture:
            refs.append("")  # chỗ của nền canvas, điền sau
        refs.append(self.add("sound_channel_mappings", self.fresh(khung.SOUND_CHANNEL_MAPPING)))
        if picture:
            refs.append(self.add("material_colors", self.fresh(khung.MATERIAL_COLOR)))
        refs.append(self.add("vocal_separations", self.fresh(khung.VOCAL_SEPARATION)))
        return refs

    # ---------- đoạn ----------

    def segment(self, clip: Clip, material_id: str, *, source_in: float | None, refs: list[str]) -> dict:
        segment = copy.deepcopy(khung.VIDEO_SEGMENT)
        segment["id"] = _id()
        segment["material_id"] = material_id
        segment["target_timerange"] = {"start": us(clip.start), "duration": us(clip.duration)}
        segment["source_timerange"] = None if source_in is None else {"start": us(source_in), "duration": us(clip.duration)}
        segment["extra_material_refs"] = [ref for ref in refs if ref]
        segment["clip"]["scale"] = {"x": clip.scale, "y": clip.scale}
        segment["clip"]["transform"] = {"x": 2.0 * clip.offset_x, "y": _y(clip.offset_y)}
        segment["clip"]["rotation"] = float(clip.rotation)
        segment["clip"]["alpha"] = float(clip.opacity)
        segment["volume"] = segment["last_nonzero_volume"] = float(clip.volume)
        segment["common_keyframes"] = self.keyframes(clip)
        return segment

    def keyframes(self, clip: Clip) -> list[dict]:
        lists = []
        for name, keys in clip.keys.items():
            kinds = _KEY_TYPES.get(name)
            if kinds is None:
                self.note(clip, f"khoá chuyển động “{name}”")
                continue
            for kind in kinds:
                lists.append({"id": _id(), "keyframe_list": [self.key(clip, name, key) for key in sorted(keys, key=lambda k: k.at)], "material_id": "", "property_type": kind})
        # Vị trí luôn đi theo cặp X/Y như CapCut tự ghi: thiếu một chiều thì CapCut 10 phát xen kẽ
        # chỗ đã đặt và 0 từng hình, ảnh giật lên xuống liên tục (kiểm thật 12-14).
        for have, missing, value in (("offsetX", "offsetY", clip.offset_y), ("offsetY", "offsetX", clip.offset_x)):
            if have in clip.keys and missing not in clip.keys:
                held = [Key(key.at, value) for key in sorted(clip.keys[have], key=lambda k: k.at)]
                lists.append({"id": _id(), "keyframe_list": [self.key(clip, missing, key) for key in held], "material_id": "", "property_type": _KEY_TYPES[missing][0]})
        return lists

    def key(self, clip: Clip, name: str, key: Key) -> dict:
        value = key.value
        if name == "offsetX":
            value = 2.0 * value
        elif name == "offsetY":
            value = _y(value)
        zero = {"x": 0.0, "y": 0.0}
        return {"curveType": "Line", "graphID": "", "id": _id(), "left_control": dict(zero), "right_control": dict(zero), "time_offset": us(key.at * clip.duration), "values": [round(value, 6)]}

    def fades(self, clip: Clip, refs: list[str]) -> None:
        if clip.fade_in or clip.fade_out:
            fade = {"id": _id(), "fade_in_duration": us(clip.fade_in), "fade_out_duration": us(clip.fade_out), "fade_type": 0, "type": "audio_fade"}
            refs.append(self.add("audio_fades", fade))

    def picture(self, clip: Clip) -> dict:
        media = self.timeline.media[clip.media] if clip.media else None
        if clip.kind == "shape":
            material_id, source_in = self.plate_material(), 0.0
        else:
            material_id, source_in = self.picture_material(media), (0.0 if media.kind == "image" else clip.source_in)
        refs = self.common_refs(picture=True)
        self.fades(clip, refs)
        for mask in clip.masks:
            refs.append(self.mask(clip, mask, media))
        for effect in clip.effects:
            refs.append(self.effect(clip, effect))
        if clip.blend:
            self.note(clip, f"chế độ hoà trộn “{clip.blend}” (đã giữ độ trong)")
        segment = self.segment(clip, material_id, source_in=source_in, refs=refs)
        segment["_clip"] = clip
        return segment

    def mask(self, clip: Clip, mask: dict, media: Media | None) -> str:
        if mask.get("shape") != "rectangle" or media is None or not media.width or not media.height:
            self.note(clip, "mặt nạ")
            return ""
        config = {"aspectRatio": round(media.width / media.height, 6), "centerX": 0.0, "centerY": 0.0, "feather": 0.0, "height": 1.0, "invert": False, "rotation": 0.0, "roundCorner": float(mask.get("roundness") or 0.0), "width": 1.0}
        item = {"config": config, "category": "video", "category_id": "", "category_name": "", "id": _id(), "name": "Rectangle", "platform": "all", "position_info": "", "resource_type": "rectangle", "resource_id": "7374021450748924432", "type": "mask"}
        return self.add("masks", item)

    def effect(self, clip: Clip, effect: dict) -> str:
        package = str(effect.get("id") or "")
        if package in TONE_ADJUST:
            values = ", ".join(f"{name} {value:+d}" for name, value in TONE_ADJUST[package].items())
            self.note(clip, f"màu ({values} ở mục Điều chỉnh)")
            return ""
        meta = CAPCUT_ACCENTS.get(package)
        if meta is None:
            self.note(clip, f"hiệu ứng {package}")
            return ""
        item = {
            "adjust_params": [{"name": name, "default_value": value, "value": value} for name, value in meta["params"]],
            "apply_target_type": 0, "apply_time_range": None, "category_id": "", "category_name": "", "common_keyframes": [],
            "disable_effect_faces": [], "effect_id": meta["effect_id"], "formula_id": "", "id": _id(), "name": meta["name"],
            "platform": "all", "render_index": 11000, "request_id": "", "resource_id": meta["resource_id"], "source_platform": 0,
            "time_range": None, "track_render_index": 0, "type": "video_effect", "value": 1.0, "version": "",
        }
        return self.add("video_effects", item)

    def transition(self, clip: Clip, before: dict | None) -> None:
        wanted = clip.transition_in
        if not wanted:
            return
        meta = CAPCUT_TRANSITIONS.get(str(wanted.get("id") or ""))
        if meta is None or before is None:
            self.note(clip, f"chuyển cảnh {wanted.get('id')}")
            return
        item = {
            "category_id": "", "category_name": "", "duration": us(wanted.get("duration") or 0.5), "effect_id": meta["effect_id"],
            "id": _id(), "is_overlap": meta["is_overlap"], "name": meta["name"], "path": "", "platform": "all", "request_id": "",
            "resource_id": meta["resource_id"], "type": "transition",
        }
        before["extra_material_refs"].append(self.add("transitions", item))

    def sound(self, clip: Clip) -> dict:
        media = self.timeline.media[clip.media]
        refs = self.common_refs(picture=False)
        self.fades(clip, refs)
        segment = self.segment(clip, self.audio_material(media), source_in=clip.source_in, refs=refs)
        segment["clip"] = segment["uniform_scale"] = segment["hdr_settings"] = None
        return segment

    def text(self, clip: Clip, style: dict, offset_y: float | None = None) -> dict:
        content = str(style.get("content") or "")
        size = round(float(style.get("fontSize") or 0.05) * _TEXT_SIZE, 3)
        base = {"color": style.get("color") or "#ffffff", "fontWeight": style.get("fontWeight") or 400, "fontScale": 1.0}
        cuts = {0, len(content)}
        for run in style.get("runs") or []:
            cuts |= {max(0, min(len(content), int(run["start"]))), max(0, min(len(content), int(run["end"])))}
        bounds = sorted(cuts)
        styles = []
        for start, end in zip(bounds, bounds[1:]):
            if start == end:
                continue
            look = dict(base)
            for run in style.get("runs") or []:
                if int(run["start"]) <= start and end <= int(run["end"]):
                    look.update({k: v for k, v in run.items() if k in ("color", "fontWeight", "fontScale")})
            rgb, alpha = _rgb(look["color"])
            styles.append({
                "fill": {"alpha": 1.0, "content": {"render_type": "solid", "solid": {"alpha": alpha, "color": rgb}}},
                "range": [start, end], "size": round(size * float(look.get("fontScale") or 1.0), 3),
                "bold": int(look.get("fontWeight") or 400) >= 600, "italic": False, "underline": False, "strokes": [],
            })
        if style.get("fontFamily") and not _font_file(str(style["fontFamily"])):
            self.note(clip, f"phông chữ “{style['fontFamily']}” (máy không có file phông)")
        font = _font_file(str(style.get("fontFamily") or ""))
        if font:
            for item in styles:
                item["font"] = {"id": "", "path": font.as_posix()}
        material = {
            "id": _id(), "type": "text", "content": json.dumps({"styles": styles, "text": content}, ensure_ascii=False),
            "alignment": _ALIGN.get(str(style.get("align") or "center"), 1), "typesetting": 0, "letter_spacing": 0.0,
            "line_spacing": round(max(0.0, float(style.get("lineHeight") or 1.25) - 1.0) / 2, 3), "line_feed": 1,
            "line_max_width": float(style.get("maxWidth") or 0.82), "force_apply_line_max_width": False, "check_flag": 7,
            "global_alpha": 1.0, "font_size": size, "text_size": round(size), "background_style": 0, "background_color": "",
            "background_alpha": 1.0, "background_round_radius": 0.0, "background_height": 0.14, "background_width": 0.14,
            "background_horizontal_offset": 0.0, "background_vertical_offset": 0.0, "fonts": [],
        }
        if style.get("background"):
            rgb_hex = "#" + str(style["background"]).lstrip("#")[:6]
            _, alpha = _rgb(style["background"])
            material.update(background_style=1, background_color=rgb_hex, background_alpha=alpha, check_flag=7 + 16,
                            background_round_radius=round(min(1.0, float(style.get("backgroundRadius") or 0.0) * 10), 3))
        if style.get("rotation"):
            clip.rotation = float(style["rotation"])
        refs: list[str] = []
        segment = self.segment(clip, self.add("texts", material), source_in=None, refs=refs)
        segment["clip"]["scale"] = {"x": 1.0, "y": 1.0}
        if offset_y is not None:
            segment["clip"]["transform"]["y"] = _y(offset_y)
        segment["hdr_settings"] = None
        return segment

    # ---------- dựng ----------

    def build(self) -> dict:
        groups: list[tuple[str, list[dict]]] = []  # (loại track, các đoạn) dưới lên trên
        by_track: dict[str, list[Clip]] = {}
        for clip in self.timeline.clips:
            by_track.setdefault(clip.track, []).append(clip)
        order = list(reversed(self.timeline.tracks)) + [t for t in by_track if t not in self.timeline.tracks]
        for track in order:
            clips = sorted(by_track.get(track, []), key=lambda c: c.start)
            for kind in ("audio", "video", "text"):
                chosen = [c for c in clips if _kind(c, self.timeline) == kind]
                if chosen:
                    groups += [(kind, lane) for lane in self.lanes(kind, chosen)]
        if self.timeline.captions:
            style = dict(self.timeline.caption_style)
            cues = []
            for number, cue in enumerate(self.timeline.captions, 1):
                clip = Clip(f"pd{number}", "phu-de", "title", float(cue["start"]), float(cue["end"]) - float(cue["start"]),
                            offset_x=float(cue.get("x") or 0.0), name=f"phụ đề {number}")
                look = {**style, "maxWidth": cue["width"]} if cue.get("width") else style
                cues.append(self.text(clip, {**look, "content": cue["text"]}, offset_y=self.timeline.caption_offset_y))
            groups.append(("text", cues))
        tracks = []
        bottom_video = next((i for i, (kind, _) in enumerate(groups) if kind == "video"), None)
        layer = 0
        for index, (kind, segments) in enumerate(groups):
            for segment in segments:
                clip = segment.pop("_clip", None)
                if kind == "video" and clip is not None:
                    self.canvas(segment, clip, bottom=index == bottom_video)
                if kind != "audio":
                    segment["render_index"] = segment["track_render_index"] = layer
            if kind != "audio":
                layer += 1
            tracks.append({"attribute": 0, "flag": 0, "id": _id(), "is_default_name": True, "name": "", "segments": segments, "type": kind})
        self.content["tracks"] = tracks
        ends = [s["target_timerange"]["start"] + s["target_timerange"]["duration"] for t in tracks for s in t["segments"]]
        self.content["duration"] = max(ends, default=0)
        self.content["canvas_config"].update(width=self.timeline.width, height=self.timeline.height, ratio="original")
        self.content["fps"] = float(self.timeline.fps)
        return self.content

    def lanes(self, kind: str, clips: list[Clip]) -> list[list[dict]]:
        """Xếp các đoạn của một track lên một hay nhiều track CapCut (CapCut không cho hai đoạn chồng nhau trên một track).

        Đoạn chồng lên đoạn trước được đặt lên track phụ đầu tiên còn trống ở đúng giờ của nó, không bị đẩy lùi.
        """
        rows: list[tuple[int, list[dict]]] = []  # (điểm cuối µs, các đoạn) của từng track con, dưới lên trên
        for clip in clips:
            start, end = us(clip.start), us(clip.start + clip.duration)
            lane = next((i for i, (last, _) in enumerate(rows) if start >= last - _TOUCH), None)
            if lane is None:
                rows.append((0, []))
                lane = len(rows) - 1
            last, segments = rows[lane]
            if segments and start != last and abs(start - last) <= _TOUCH:  # sai số làm tròn: nối liền
                start = last
            clip.start, clip.duration = start / US, (end - start) / US
            if kind == "audio":
                segment = self.sound(clip)
            elif kind == "text":
                segment = self.text(clip, dict(clip.style or {}))
            else:
                segment = self.picture(clip)
                previous = segments[-1] if segments else None
                touching = previous is not None and last == start
                self.transition(clip, previous if touching else None)
            segment["target_timerange"] = {"start": start, "duration": end - start}
            if segment.get("source_timerange"):
                segment["source_timerange"]["duration"] = end - start
            segments.append(segment)
            rows[lane] = (end, segments)
        return [segments for _, segments in rows]

    def canvas(self, segment: dict, clip: Clip, *, bottom: bool) -> None:
        wanted = clip.background or self.timeline.background
        item = self.fresh(khung.CANVAS)
        if wanted and bottom:
            if wanted.get("kind") == "blur":
                amount = float(wanted.get("amount") or 0.5)
                item.update(type="canvas_blur", blur=min(_BLUR_LEVELS, key=lambda level: abs(level - amount)))
            else:
                rgb = str(wanted.get("color") or "#000000").lstrip("#")[:6]
                item.update(type="canvas_color", color=f"#{rgb}ff")
        elif clip.background:
            self.note(clip, "nền tối sau ảnh (CapCut chỉ có nền cho track hình dưới cùng)")
        refs = segment["extra_material_refs"]
        refs.insert(2, self.add("canvases", item))


def _kind(clip: Clip, timeline: Timeline) -> str:
    if clip.kind == "title":
        return "text"
    if clip.kind == "media" and clip.media and timeline.media[clip.media].kind == "audio":
        return "audio"
    return "video"


def _font_file(family: str) -> Path | None:
    if not family:
        return None
    fonts = Path("C:/Windows/Fonts")
    for name in (f"{family}.ttf", f"{family}.otf", f"{family.replace(' ', '')}.ttf", f"{family.replace(' ', '')}-Regular.ttf"):
        if (fonts / name).is_file():
            return fonts / name
    return None


def write_draft(timeline: Timeline, folder: Path, *, name: str, draft_root: Path, copy_under: Path | None = None) -> list[str]:
    """Ghi đủ bộ file một bản nháp CapCut vào `folder`. Trả về các dòng "cần thêm tay".

    File nằm trong `copy_under` (thư mục làm việc tool tự dọn, như thẻ ảnh dựng sẵn) được chép vào bản nháp,
    để lần dựng Concat sau có xoá chúng thì bản nháp CapCut vẫn đủ file.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    folder = folder.resolve()  # đường dẫn trong bản nháp và lúc sửa đường dẫn sau khi chuyển chỗ phải viết cùng một kiểu
    writer = _Writer(timeline, folder, copy_under)
    content = writer.build()
    timeline_id = _id()
    now = int(time.time() * US)
    content["id"] = timeline_id
    content["create_time"] = content["update_time"] = now
    text = json.dumps(content, ensure_ascii=False)
    (folder / "draft_content.json").write_text(text, encoding="utf-8")
    inner = folder / "Timelines" / timeline_id
    inner.mkdir(parents=True, exist_ok=True)
    (inner / "draft_content.json").write_text(text, encoding="utf-8")

    project = copy.deepcopy(khung.PROJECT)
    project.update(id=_id(), main_timeline_id=timeline_id, create_time=now, update_time=now)
    project["timelines"] = [{**project["timelines"][0], "id": timeline_id, "create_time": now, "update_time": now}]
    (folder / "Timelines" / "project.json").write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")

    meta = copy.deepcopy(khung.META)
    meta.update(
        draft_fold_path=folder.resolve().as_posix(), draft_id=_id(), draft_name=name, draft_root_path=str(Path(draft_root).resolve()),
        draft_cover="", tm_draft_create=now, tm_draft_modified=now, tm_duration=content["duration"], draft_timeline_materials_size_=0,
    )
    (folder / "draft_meta_info.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    seconds = now // US
    (folder / "draft_settings").write_text(
        f"[General]\ndraft_create_time={seconds}\ndraft_last_edit_time={seconds}\nreal_edit_seconds=0\nreal_edit_keys=0\n", encoding="utf-8"
    )
    used = [item["id"] for group in ("videos", "audios") for item in content["materials"][group]]
    store = {
        "draft_materials": [],
        "draft_virtual_store": [
            {"type": 0, "value": [{"creation_time": 0, "display_name": "", "filter_type": 0, "id": "", "import_time": 0, "import_time_us": 0, "material_color_tag": "", "sort_sub_type": 0, "sort_type": 0, "subdraft_filter_type": 0}]},
            {"type": 1, "value": [{"child_id": material_id, "parent_id": ""} for material_id in used]},
            {"type": 2, "value": []},
        ],
    }
    (folder / "draft_virtual_store.json").write_text(json.dumps(store, ensure_ascii=False), encoding="utf-8")
    return writer.notes
