# DClip

App dựng video tổng hợp clip người thật + giọng bình luận, xuất bản nháp CapCut.

Tài liệu: `docs/01-thiet-ke.md`, `docs/02-kien-truc.md`, `docs/ke-hoach/`, phân tích kênh mẫu trong `docs/tham-khao/`.

## Cài lần đầu

Cần Python 3.14, ffmpeg (`winget install Gyan.FFmpeg`), CapCut, và CLI `claude` hoặc `agy` đã đăng nhập.

```
py -3.14 -m venv .venv
.venv\Scripts\pip install -e .
```

## Mở app

- Bấm đúp **`DClip.cmd`**. DClip mở trong cửa sổ riêng (Chrome, máy không có Chrome thì Edge), dữ liệu cửa sổ để trong `%LOCALAPPDATA%\DClip`.
- Đóng cửa sổ là tắt DClip. Việc đang chạy (chép lời, AI, giọng) sẽ chạy xong rồi mới tắt.
- Bấm đúp lần nữa khi DClip đang mở thì chỉ đưa cửa sổ cũ lên trước.
- Tạo lối tắt trên Desktop và Start Menu: `.venv\Scripts\python -m dclip shortcut`.
- Gặp lỗi lúc mở: xem `%LOCALAPPDATA%\DClip\dclip.log`.

Lệnh khác:

- `.venv\Scripts\python -m dclip app --fake`: mở ở chế độ giả (AI, giọng, mạng, CapCut đều giả) để thử giao diện.
- `.venv\Scripts\python -m dclip serve --port 8790`: chỉ chạy máy chủ, mở `http://127.0.0.1:8790` bằng trình duyệt.

Khoá API (ai33, MiniMax) dán ở trang **Cài đặt**. DClip lưu vào `.env` và không bao giờ hiện lại giá trị.

## Kịch bản và giọng của bạn

Trong hộp **Video mới**, bạn có thể đổi hai mục sau:

- **Kịch bản:**
  - *AI viết* (mặc định).
  - *Kịch bản của tôi*: dán vào ô, hoặc mở một file `.txt`. Lời bình giữ đúng từng chữ, AI chỉ xếp clip và hình xen giữa các câu.
- **Giọng:**
  - *Giọng của kênh*: đọc bằng giọng đã chọn ở trang Kênh.
  - *File giọng của tôi*: chọn một file cả bài, hoặc nhiều file. Nhiều file thì ghép theo thứ tự tên.

DClip chép lời giọng của bạn, khớp với kịch bản rồi cắt theo từng đoạn lời bình. Khi đó chữ lời bình trên Bảng dựng bị khoá, chỉ đổi được thứ tự, kiểu hình và clip.

Có giọng mà không dán kịch bản thì DClip dùng lời chép làm kịch bản.

Muốn đổi sau khi đã tạo video: mở thẻ **Kịch bản & giọng** trên trang video.

## Kiểm thử

```
.venv\Scripts\python -m pytest -q
```

Test không gọi AI, giọng hay mạng thật.
