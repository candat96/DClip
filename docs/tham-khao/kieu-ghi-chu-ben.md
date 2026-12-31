# Kiểu dựng "Ghi chú bên": phân tích video mẫu

Video mẫu: "Watch Scalpers SCRAMBLE After Christmas…", kênh America Gone Too Far, 28:01, 20.027 lượt xem lúc đọc
(đăng 30/12/2026), https://www.youtube.com/watch?v=pLC4FNplj4o. Dò được khoảng 143 lần đổi cảnh, 10 chương.

**Cách họ dựng**
- Mở bằng clip người thật ngay giây 0.
- Clip dọc đứng một bên trên nền đen, viền mảnh; bên kia là câu trích chữ to, gạch chân từ khoá, dưới ghi @tên. Đổi bên trái, phải.
- Xen với clip nền mờ đứng giữa màn hình.
- Lời bình đè trên khung hình đen trắng của clip.
- Thẻ sáng: thẻ chữ có vạch bên trái, thẻ một con số rất to kèm nguồn, thẻ chương.
- Có bảng ảnh ghim dây đỏ.

**DClip làm khác**
- Chữ bên cạnh là 1–3 ý tóm tắt hiện dần theo lời nói, không phải một câu trích đứng yên cả clip.
- Con số trong tóm tắt phải có người nói trong đoạn clip đó (video mẫu có chỗ chép nhầm chữ).
- Không làm bảng ảnh ghim: chủ kênh không muốn hình phụ.

Mã: `looks.py` (hai kiểu), `sidenote.py` (tóm tắt), `graphics.py` (`side_panel`, `number_card`, `chapter_light`),
`timeline.py` (`_side_clip`). Skill cho AI: `skill/yt-sidenotes`.
