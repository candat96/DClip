# Cài đặt và API key

Cần có: Python 3.10+, Pillow (`pip install pillow`), ffmpeg trong PATH. CapCut để chỉnh cuối.

## Lưu key

Key chỉ nằm trong biến môi trường của Windows, không nằm trong file dự án và không dán vào chat.
Người dùng tự chạy lệnh này trong PowerShell rồi dán key vào khi được hỏi (chữ gõ vào sẽ bị ẩn):

```powershell
$k = Read-Host "Key" -AsSecureString; [Environment]::SetEnvironmentVariable("ELEVENLABS_API_KEY", [Net.NetworkCredential]::new("", $k).Password, "User")
```

Đổi tên biến cho từng dịch vụ: `ELEVENLABS_API_KEY`, `OPENAI_API_KEY`, `PIXABAY_API_KEY`, hoặc
`VOICE_API_KEY` cho dịch vụ khác. Key Pixabay miễn phí, lấy tại https://pixabay.com/api/docs/ sau
khi đăng nhập. Wikimedia Commons không cần key.

## Chọn giọng đọc

Tạo file `~/.claude/youtube/docu.json`. Không có file này thì dùng giọng máy của Windows.

ElevenLabs:
```json
{"voice": {"provider": "elevenlabs", "voice_id": "ID_GIONG", "model": "eleven_multilingual_v2"}}
```

OpenAI, hoặc dịch vụ tương thích (đổi `base_url` và `key_env`):
```json
{"voice": {"provider": "openai", "voice_id": "onyx", "model": "gpt-4o-mini-tts"}}
```

Dịch vụ khác có API nhận JSON. `json_path` là chỗ chứa âm thanh dạng base64 hoặc link trong câu trả
lời; bỏ dòng đó nếu dịch vụ trả thẳng file âm thanh:
```json
{"voice": {"provider": "http", "url": "https://api.example.com/tts", "key_env": "VOICE_API_KEY",
  "headers": {"Authorization": "Bearer ${KEY}"},
  "body": {"text": "${TEXT}", "voice": "ID_GIONG"}, "json_path": "data.audio"}}
```

Dịch vụ chỉ có trang web, hoặc tự thu âm: `{"voice": {"provider": "files"}}`. Chạy
`docu.py voice <dự án> --list` để xem các câu đã đánh số, rồi lưu thành `voice/01.mp3`, `voice/02.mp3`…

Tên model và địa chỉ API có thể thay đổi. Nếu dịch vụ báo lỗi, kiểm tra tài liệu hiện tại của họ.

## Ảnh và clip AI

Skill không gọi trực tiếp công cụ tạo hình. `docu.py prompts` viết sẵn prompt cho từng cảnh; tạo hình
xong thì lưu vào `media/` theo số cảnh, ví dụ `media/05.png` hoặc `media/05.mp4`.

## rea-video (chỉ khi cần phân tích video mẫu)

```powershell
python -m venv "$HOME\.local\share\rea-video\venv"
& "$HOME\.local\share\rea-video\venv\Scripts\python" -m pip install "rea-video[ocr] @ git+https://github.com/JuneYaooo/rea-video"
```
