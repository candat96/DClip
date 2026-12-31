# Tự tách nhạc, tắt tiếng clip có nhạc

**Vì sao:** video hay bị báo bản quyền vì nhạc trong clip TikTok. Trước đây DClip chỉ báo khi TikTok ghi tên bài, tiếng clip vẫn vào bản dựng còn nguyên nhạc.

**Mục tiêu:** clip có nhạc thì không bao giờ vào bản dựng với nhạc còn nguyên mà chủ kênh không biết. Giữ lời người nói khi giữ được. Luôn báo đã làm gì. File clip gốc không bị sửa.

**Không làm:** không bảo đảm YouTube không báo; không xử lý bản quyền phần hình; không né bộ dò (đổi cao độ, tốc độ).

## Các cách đã cân nhắc

| Cách | Được, mất |
|---|---|
| **Tách trên máy (chọn)** | Tự động, giữ lời, chạy được trên máy khác. Tải thêm khoảng 37 MB, mỗi phút clip có nhạc mất khoảng 15–20 giây. |
| Tắt tiếng mọi clip có nhạc | Đơn giản nhưng mất lời người trong clip. |
| Tách tay trong CapCut | Dễ quên. |

## Quyết định

- Nhận nhạc: YAMNet (Google, Apache 2.0). Có nhạc = TikTok ghi tên bài, hoặc ít nhất 4 cửa sổ (khoảng 2 giây) có điểm nhạc/hát > 0,2.
- Tách giọng: `UVR_MDXNET_3_9662` (UVR, MIT, ghi nguồn trong NOTICE.md). Đo trên 9 clip thật có người nói: nhạc sót 0%. Bản lớn hơn không sạch hơn mà chậm gần 3 lần.
- Tách xong đo lại bằng YAMNet: còn > 10% cửa sổ có nhạc/hát, hoặc < 5% có tiếng nói → tắt tiếng.
- Không kiểm được (mất mạng, thiếu mô hình): clip TikTok ghi tên bài thì tắt tiếng; clip khác giữ tiếng và báo; lần ghép/xuất sau thử lại.
- Chủ kênh đổi được từng clip: Tự động, Tách nhạc, Tắt tiếng, Tiếng gốc.
- Chạy ở Nhận clip, và chạy bù trước Xem thử / CapCut cho video cũ.

## Các phần

- [x] `src/dclip/music.py`: mô hình, nhận nhạc, tách, `ensure(v, cfg, log, ids, stop)`, `sound(folder, c) -> (Path, muted)`.
- [x] Nối: `clips.run_clips`, `clips._check_speech`, `edit._clips_text`, `edit.trim_dead`, `export.measure_loudness`, `export.run_capcut`, `preview.run_preview`, `timeline.build_timeline`.
- [x] Báo: nhật ký, thẻ Clip (nghe gốc / đã tách, đổi cách xử lý), Soát video.
- [x] Máy khác: Kiểm tra máy, bộ cài mang theo mô hình, README, NOTICE.
- [x] Kiểm: test không mạng, rồi chạy thật trên bản sao clip thật.
