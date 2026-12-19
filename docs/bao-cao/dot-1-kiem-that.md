# Báo cáo kiểm thật — Đợt 1

Ngày 18–19/12/2026, máy của chủ kênh, kênh **Front Porch Report**. Chạy thật: `claude`, `agy` (Antigravity), faster-whisper `small.en`, giọng ai33 (`edge_en-US-ChristopherNeural`), CapCut PC.

## Hai video đã chạy

| Video | Cách làm | Kết quả |
|---|---|---|
| `20261218-homeowners-are-furious-after-one-letter` (demo) | Kịch bản dán sẵn ("The Letter"), 9 clip TikTok chủ kênh tải | Chạy đủ 5 bước → CapCut → Xem thử. Bản cuối 2 phút 1 giây, 2 clip. |
| `20261218-a-z` | ✨ AI làm từ A–Z | AI tự chọn chủ đề (hoá đơn điện mùa đông Mid-Atlantic và trung tâm dữ liệu, tin PECO tăng giá 1/12), dàn ý 8 chương, 25 ô clip, 15/15 số liệu kiểm được. Đang chờ chủ kênh tải clip. |

## Thời gian từng bước (video demo)

| Bước | Thời gian | Ghi chú |
|---|---|---|
| Dàn ý (`claude`, có tìm web) | ~4,5 phút | 13 số liệu, tự kiểm từng nguồn |
| Chọn chủ đề A–Z (`claude`) | ~1 phút | |
| Nhận clip, 9 file (1 trùng) | ~3 phút | `agy` hết hạn mức giữa chừng, tự chuyển sang `claude` |
| Bảng dựng (`claude`) | ~1–1,5 phút | |
| Giọng ai33, 46 đoạn | ~6 phút | lần sau chỉ đọc đoạn đổi (0–1 đoạn) |
| Xuất CapCut | 10–40 giây | |
| 🎬 Xem thử 8 phút / 2 phút | ~3 phút / ~2 phút | lần sau chỉ ghép cảnh đổi |

Lượt AI: mỗi video khoảng 1 lượt chọn chủ đề, 1 lượt dàn ý, 1 lượt xem mỗi clip, 1 lượt bảng dựng, (A–Z) 1 lượt soát và 1 lượt viết thẻ Đăng.

## Lỗi tìm thấy và đã sửa

| Lỗi | Sửa (commit) |
|---|---|
| DClip tự tắt khi cửa sổ bị che hay thu nhỏ lâu (Chrome tạm dừng trang nên không gửi tín hiệu sống) | Chờ 30 phút, gửi tín hiệu khi cửa sổ hiện lại (e91bf71) |
| Nhật ký báo "8 clip dùng được" trong khi 6 clip lạc đề; thẻ Clip không báo | Báo rõ clip lạc đề ở nhật ký và thẻ Clip (f4ce952) |
| Soát giọng báo nhầm "Two thousand" ≠ "2 ,000", đọc lại 2 lần mất tiền | So số viết bằng chữ và con số như nhau; kiểm lại đoạn cũ miễn phí (36bd9c6) |
| Video mở bằng thẻ chữ, không vào clip ngay | Bảng AI luôn mở bằng clip (5b76d0b, dee01ee) |
| Thẻ chữ động xấu: nền hồng phấn, chữ đè vạch màu, "non -renewal" | Thẻ nền tối vẽ sẵn thành ảnh, chữ có gạch nối đúng (5b76d0b) |
| Thẻ chữ ngắt câu giữa chừng | Mỗi dòng một câu trọn (0846cd2) |
| Lời bình giữa 2 clip dài tới 4 phút | Sau mỗi clip tối đa ~30 giây lời bình; thiếu clip thì bỏ câu và báo (ae6670e) |
| Không xem được video ghép trong app | Thẻ 🎬 Xem thử (6665da9) |

## So với phong cách kênh mẫu

- Nền mờ sau clip dọc, @tên và nhãn ở góc trên, phụ đề giữa dưới: đúng vị trí trong CapCut và Xem thử.
- Thẻ bài báo tô vàng dần, thẻ trích lời đậm dần theo lời nói: chạy đúng.
- Clip có chữ in sẵn (TikTok) thì DClip không chồng phụ đề — đúng, nhưng chữ in sẵn của TikTok vẫn hiện, như kênh mẫu.
- Dòng "thêm tay trong CapCut": không còn mục nào ở lần xuất cuối.

## Việc còn lại cho chủ kênh

- Thay khoá ai33 (khoá cũ từng dán trong khung chat).
- Video A–Z đang chờ clip: tải clip theo các ô ở thẻ Dàn ý rồi bấm ▶ Chạy tiếp.
- Kênh đặt mục tiêu 16–20 phút: cần khoảng 30–45 clip đúng chủ đề mỗi video; có thể hạ mục tiêu ở trang Kênh.
