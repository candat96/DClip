"""Ảnh thật miễn phí từ Pixabay cho hình minh hoạ. Kết quả tìm được nhớ một ngày, ảnh dùng thì tải hẳn về máy."""

from __future__ import annotations

import io
import logging
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from PIL import Image

from dclip import props
from dclip.config import Config
from dclip.errors import UserError
from dclip.store import read_json, sha1_text, write_json_atomic
from dclip.videos import Video

API = "https://pixabay.com/api/"
KEY = "PIXABAY_API_KEY"
DAY = 24 * 3600  # Pixabay yêu cầu nhớ kết quả 24 giờ
SHOWN = 8
BIGGEST = 15 * 1024 * 1024
PAUSE = 2.0  # giây nghỉ sau khi Pixabay báo bận; tải dồn dập thì bị chặn lâu hơn
TRIES = 4  # ảnh thử cho mỗi hình
GIVE_UP = 4  # hình liên tiếp không tải được thì thôi, để chủ kênh bấm lại sau
_PEOPLE = {"woman", "women", "man", "men", "girl", "boy", "people", "person", "portrait", "face", "child", "children", "kid",
           "kids", "baby", "couple", "family", "model", "lady", "guy"}
_DRAWN = {"illustration", "drawing", "drawn", "sketch", "sketched", "cartoon", "clipart", "vector", "doodle", "lineart", "painting"}
logging.getLogger("httpx").setLevel(logging.WARNING)  # nhật ký httpx ghi cả địa chỉ, trong đó có khoá


class PhotoBusy(UserError):
    """Pixabay đang giới hạn lượt tải ảnh."""


def _tags(hit: dict) -> set[str]:
    return set(re.findall(r"[a-z]+", str(hit.get("tags") or "").lower()))


def _page(hit: dict) -> set[str]:
    """Chữ trong tên trang: chủ đề chính của ảnh, đáng tin hơn nhãn phụ."""
    return set(re.findall(r"[a-z]+", str(hit.get("pageURL") or "").lower()))


def _drawn(hit: dict) -> bool:
    """Hình vẽ nằm lẫn trong mục ảnh chụp: nhận qua nhãn hoặc tên trang."""
    return bool((_tags(hit) | _page(hit)) & _DRAWN) or "line-art" in str(hit.get("pageURL") or "").lower()


def search(query: str, *, key: str, cache: Path, http: httpx.Client) -> list[dict]:
    """Ảnh chụp hợp từ khoá, khớp nhãn nhất đứng trước, ảnh có người đứng sau; bỏ hình vẽ."""
    query = " ".join(str(query or "").lower().split())[:100]
    if not query:
        raise UserError("Gõ từ khoá tiếng Anh để tìm ảnh, ví dụ: birthday cake.")
    path = cache / f"{sha1_text(query)[:16]}.json"
    old = read_json(path)
    if isinstance(old, dict) and time.time() - float(old.get("at") or 0) < DAY:
        return old["hits"]
    try:
        r = http.get(API, params={"key": key, "q": query, "image_type": "photo", "safesearch": "true", "per_page": 30},
                     timeout=20)
    except httpx.HTTPError:
        raise UserError("Không vào được Pixabay. Kiểm tra mạng rồi thử lại.") from None
    if r.status_code == 429:
        raise UserError("Pixabay đang giới hạn số lần tìm. Đợi một phút rồi bấm lại.")
    if r.status_code in (400, 401, 403) and "key" in r.text.lower():
        raise UserError("Khoá Pixabay không đúng. Chép lại khoá ở https://pixabay.com/api/docs rồi dán vào trang Cài đặt.")
    if r.status_code != 200:
        raise UserError(f"Pixabay báo lỗi {r.status_code}. Thử lại sau ít phút.")
    try:
        found = r.json().get("hits") or []
    except ValueError:
        raise UserError("Pixabay trả về nội dung lạ. Thử lại sau ít phút.") from None
    want = set(re.findall(r"[a-z]+", query))
    people_ok = bool(want & _PEOPLE)
    found.sort(key=lambda x: (not people_ok and bool(_tags(x) & _PEOPLE), -len(want & _tags(x)) - len(want & _page(x))))
    hits = [{"id": str(x["id"]), "url": x["webformatURL"], "thumb": x.get("previewURL") or x["webformatURL"],
             "page": str(x.get("pageURL") or ""), "user": str(x.get("user") or "")}
            for x in found if x.get("id") and x.get("webformatURL") and not _drawn(x)][:SHOWN]
    cache.mkdir(parents=True, exist_ok=True)
    write_json_atomic(path, {"at": time.time(), "query": query, "hits": hits})
    return hits


def check_image(data: bytes) -> str:
    """Đuôi file của ảnh (jpg/png/webp); không phải ảnh thì báo lỗi."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            kind = img.format
            img.load()
    except Exception:  # noqa: BLE001 - Pillow ném nhiều loại lỗi khác nhau với file hỏng
        raise UserError("File này không phải ảnh hoặc đã hỏng. Chọn ảnh JPG, PNG hoặc WEBP.") from None
    if kind not in ("JPEG", "PNG", "WEBP"):
        raise UserError("Chỉ nhận ảnh JPG, PNG hoặc WEBP.")
    return {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}[kind]


def fetch(hit: dict, folder: Path, *, http: httpx.Client) -> dict:
    """Tải ảnh về `folder`; trả {image, credit}."""
    name = f"pixabay-{re.sub(r'[^0-9]', '', str(hit['id']))}.jpg"
    path = folder / name
    if not path.is_file():
        url = urlsplit(str(hit.get("url") or ""))
        host = url.hostname or ""
        if url.scheme != "https" or not (host == "pixabay.com" or host.endswith(".pixabay.com")):
            raise UserError("Địa chỉ ảnh không thuộc Pixabay nên không tải.")
        for address in (str(hit["url"]), str(hit["url"]).replace("_640.", "_340.")):  # cỡ nhỏ hơn, Pixabay có nêu trong hướng dẫn
            try:
                r = http.get(address, timeout=30, follow_redirects=True)
            except httpx.HTTPError:
                raise UserError("Tải ảnh từ Pixabay không được. Kiểm tra mạng rồi thử lại.") from None
            if r.status_code != 429:
                break
        if r.status_code == 429:
            raise PhotoBusy("Pixabay đang giới hạn lượt tải ảnh. Chọn ảnh khác, hoặc đợi ít phút rồi thử lại.")
        if r.status_code != 200 or len(r.content) > BIGGEST:
            raise UserError("Tải ảnh từ Pixabay không được. Chọn ảnh khác hoặc thử lại.")
        check_image(r.content)
        folder.mkdir(parents=True, exist_ok=True)
        path.write_bytes(r.content)
    return {"image": name, "credit": " · ".join(x for x in (hit.get("user"), hit.get("page")) if x)}


def cache_dir(cfg: Config) -> Path:
    return cfg.data_dir() / "pixabay"


def fill(v: Video, cfg: Config, segments: list[dict], *, http: httpx.Client | None = None) -> list[str]:
    """Tìm và tải ảnh cho mọi hình minh hoạ chưa có ảnh (sửa ngay trong `segments`). Trả các câu báo."""
    todo = [(s, p) for s in segments if s.get("kind") == "clip" for p in s.get("props") or []
            if p.get("photo") and props.photo_path(v.folder, p) is None]
    if not todo:
        return []
    if not cfg.has_secret(KEY):
        return [f"{len(todo)} hình minh hoạ đang dùng hình vẽ vì chưa có khoá Pixabay. Dán khoá ở trang Cài đặt rồi bấm "
                "🖼 Tìm ảnh thật ở thẻ Bảng dựng."]
    own = http is None
    http = http or httpx.Client()
    notes: list[str] = []
    busy = streak = 0
    try:
        for seg, p in todo:
            if streak >= GIVE_UP:
                busy += 1
                continue
            try:
                hits = search(p["photo"], key=cfg.secret(KEY), cache=cache_dir(cfg), http=http)
                if not hits:
                    notes.append(f"Đoạn {seg['id']}: Pixabay không có ảnh “{p['photo']}”, đang dùng hình vẽ. "
                                 "Đổi từ khoá hoặc chọn ảnh từ máy.")
                    continue
                for hit in hits[:TRIES]:
                    try:
                        p.update(fetch(hit, v.folder / props.FOLDER, http=http))
                        streak = 0
                        break
                    except PhotoBusy:
                        time.sleep(PAUSE)
                else:
                    busy, streak = busy + 1, streak + 1
            except UserError as exc:
                notes.append(f"Hình minh hoạ đang dùng hình vẽ: {exc}")
                break  # khoá sai, mất mạng, hết lượt: thử tiếp cũng vậy
    finally:
        if own:
            http.close()
    if busy:
        notes.append(f"{busy} hình minh hoạ đang dùng hình vẽ vì Pixabay giới hạn lượt tải ảnh. Đợi ít phút rồi bấm "
                     "🖼 Tìm ảnh thật ở thẻ Bảng dựng.")
    return notes
