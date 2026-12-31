"""Kiểu dựng của từng video: "Ảnh nổi" (ảnh, icon kèm con số cạnh clip) hoặc "Ghi chú bên" (tóm tắt ngắn cạnh clip).

`Video.look` rỗng là video làm từ trước khi có lựa chọn này: giữ kiểu Ảnh nổi.
"""

from __future__ import annotations

from dclip.errors import UserError

PHOTO, NOTES = "anh-noi", "ghi-chu-ben"
NAMES = {PHOTO: "Ảnh nổi", NOTES: "Ghi chú bên"}
DEFAULT = NOTES  # video tạo mới

_BESIDE = {
    PHOTO: '''optional `pull_quote` ({"text", "start", "end"}: one striking sentence of 4–14 words the person says between `in` and `out`, copied from the transcript with its second marks; it appears as a quote card beside the clip and darkens word by word as they speak; vertical clips only, at most one per chapter), optional `props` (0–3 per clip: a real photo with a big number or short tag that pops up beside a vertical clip exactly when the person says it, for example a cake photo with "+30%". Each is {"icon", "photo", "text", "note", "said", "at"}: `icon` one emoji as a fallback; `photo` a 1–3 word English stock-photo search for the plain object, never a person, a brand or a logo ("birthday cake", "hospital bill", "tow truck"); `text` at most 14 characters, the number exactly as the person said it ("$2,000", "-200 points", "+30%") or a 1–2 word tag in capitals when there is no number; `note` at most 24 characters naming what the number is ("credit card debt"); `said` the exact word or number copied from the transcript; `at` its second. Use one only when the person names a concrete object, price or amount, never invent or convert a number, keep them at least 4 seconds apart and never during the `pull_quote`)''',
    NOTES: '''`summary` (for every vertical clip of 4 seconds or longer; the clip stands on one side of the screen and these short points stand beside it, so a viewer with the sound off still gets the issue. A list of {"text", "at"}: 1 point for a hook clip or a clip under 12 seconds, 2 points up to 30 seconds, 3 points for longer clips. `text`: 4–9 words in plain English, YOUR OWN short summary of what the person is saying, not a transcript and not a quote; put one or two key words between asterisks to underline them ("Same cart, *$40 more* than last year"). The points build on each other: who or what the problem is, what it costs or changes, what the person decided or feels. Keep a claim as the speaker's claim ("She says the *app* price was lower"). Never add a fact, name, reason or number the person did not say; write numbers in digits exactly as spoken. `at`: the second in the transcript where the person starts talking about that point, in order, inside `in`–`out`). Never use photos, icons, emoji or `pull_quote`''',
}
_RULES = {
    PHOTO: "- Use `article` or `quote` for every sourced number; do not use the `number` visual.",
    NOTES: '''- For most sourced numbers use the visual `number` instead of `article`: one huge figure on a clean card. It needs `fact`, `big` (the figure exactly as written in that fact, at most 16 characters, such as "$49", "9 weeks" or "$1,808 → $28") and `note` (at most 9 words saying what the figure is). Use `article` only when the exact wording of the source matters.
- The words in `summary` must not repeat the narration before or after the clip.''',
}


def of(look: str) -> str:
    return look if look in NAMES else PHOTO


def check(look: str) -> str:
    if look not in NAMES:
        raise UserError("Kiểu dựng này không có. Chọn Ảnh nổi hoặc Ghi chú bên.")
    return look


def prompt_values(look: str) -> dict[str, str]:
    """Phần lời nhắc AI khác nhau giữa hai kiểu dựng."""
    return {"beside": _BESIDE[of(look)], "look_rules": _RULES[of(look)]}
