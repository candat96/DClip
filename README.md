# DClip

App dựng video tổng hợp clip người thật + giọng bình luận, xuất bản nháp CapCut.

Tài liệu: `docs/01-thiet-ke.md`, `docs/02-kien-truc.md`, `docs/ke-hoach/`, phân tích kênh mẫu trong `docs/tham-khao/`.

## Cài lần đầu

Trên máy mới (Windows 10/11, có mạng):

1. Tải code: bấm **Code → Download ZIP** trên GitHub rồi giải nén, hoặc `git clone https://github.com/candat96/DClip.git`.
2. Bấm đúp **`Cai-dat.cmd`**. File này tự cài Python và ffmpeg nếu thiếu, tải thư viện, chép bộ skill, đặt sẵn một kênh trống, tạo biểu tượng trên Desktop rồi mở DClip. Bấm lại lúc nào cũng được; thứ đã có thì giữ nguyên.
3. Cài và đăng nhập một AI: `claude` hoặc `agy`, hoặc khai AI nội bộ (Ollama, máy chủ kiểu OpenAI). Cài CapCut, mở một lần rồi đóng.
4. Trong DClip, vào **Cài đặt**: dán khoá giọng đọc (ai33 hoặc MiniMax) và khoá Pixabay, đăng nhập TikTok, rồi xem **Kiểm tra máy** còn thiếu gì.

Khoá, đăng nhập, kênh và video của máy cũ **không** nằm trong repo này.

Cài tay thay cho bước 2: `py -3.14 -m venv .venv`, `.venv\Scripts\pip install -e .`, rồi `.venv\Scripts\python -m dclip setup`.

### Bộ skill

Thư mục `skill/` có 13 skill `yt-*` (kịch bản, tiêu đề, dựng, SEO, tìm chủ đề…). `Cai-dat.cmd` chép chúng vào `~\.claude\skills` (Claude) và `~\.gemini\config\skills` (Antigravity), và cập nhật skill cũ do app đặt; skill bạn tự sửa thì giữ nguyên. Máy đã cài từ trước: tải code mới rồi bấm lại `Cai-dat.cmd`. Riêng `yt-survival` có nhắc `E:\docu-studio`, một công cụ khác không kèm ở đây.

## Bộ cài cho máy khác

```
.venv\Scripts\python dong-goi\build_setup.py          # một file Setup, không có kênh
.venv\Scripts\python dong-goi\build_setup.py --kenh   # thư mục dist\DClip-<phiên bản>: Setup + các kênh trên máy này
.venv\Scripts\python dong-goi\build_setup.py --kenh-moi front-porch-report   # Setup + một kênh trống, thiết lập như kênh mẫu
```

Ra một file `dist\DClip-Setup-<phiên bản>.exe`, kèm sẵn Python, ffmpeg, mô hình chép lời và các skill `yt-*` lấy từ `~\.claude\skills` của máy này (bộ cài chép vào `.claude\skills` và `.gemini\config\skills` của máy mới, không đè skill đã có). Không kèm `.env`, `config.yaml` hay dữ liệu kênh. Cách cài: `dong-goi\Huong-dan-cai-dat.html`.

Trước mỗi bản mới, nâng `__version__` trong `src\dclip\__init__.py` và `version` trong `pyproject.toml`. Cần Inno Setup 6 (đặt biến `ISCC` nếu nó không ở chỗ quen).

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

## Nhiều kênh

Mỗi kênh có chủ đề, giọng, màu, sổ phong cách và video riêng. Chủ đề khai lúc tạo kênh, đổi ở trang **Kênh** (viết tiếng Việt được).
Các kênh chạy song song; trong một kênh thì các bước chạy lần lượt. Chép lời và tìm TikTok dùng chung nên xếp hàng giữa các kênh.
Trong cửa sổ TikTok, tab mở từ video nào thì clip tải về video đó.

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

## 🔗 Chủ đề từ link YouTube

Ở trang Video, bấm **🔗 Từ link YouTube** rồi dán link video của kênh khác. DClip đọc tiêu đề, lượt xem và lời nói trong video. AI phân tích bằng tiếng Việt, tìm nguồn tin rồi lập dàn ý.

- Tích **Làm đúng chủ đề này, theo đúng mạch kịch bản của họ** (mặc định): AI giữ nguyên chủ đề và thứ tự kể, không tự đổi sang chủ đề khác, kể cả khi kênh đã làm gần giống.
- Bỏ tích: AI chọn một góc riêng cùng đề tài.

Câu chữ và tiêu đề luôn viết mới, con số phải có nguồn. Video đã phân tích rồi thì bấm **🔁 Phân tích lại** ở đầu trang video.

## 🎨 Hai kiểu dựng

Chọn lúc tạo video, hoặc đổi ở đầu thẻ **Bảng dựng** (lời bình và giọng giữ nguyên, chỉ xuất lại CapCut).

- **Ghi chú bên:** clip đứng một bên, bên kia là 1–3 ý tóm tắt điều người đó nói. Không có ảnh, icon.
- **Ảnh nổi:** kiểu cũ, ảnh và con số nổi lên cạnh clip.

Video cũ đổi sang Ghi chú bên thì bấm **📝 AI viết tóm tắt** để có chữ bên cạnh clip.

- Bản phân tích nằm ở đầu trang video. Chưa ưng thì bấm **🎲 Chủ đề khác** và ghi muốn làm khác thế nào.
- Video không có phụ đề vẫn làm được, nhưng AI chỉ dựa vào tiêu đề và mô tả nên phân tích sơ sài hơn.
- Video riêng tư, đã xoá hoặc giới hạn tuổi thì không đọc được; app báo rõ lý do.

## ✨ AI làm từ A–Z

Ở trang Video, bấm **✨ AI làm từ A–Z**. Có thể gõ hướng chủ đề hoặc để trống, rồi chọn cách đọc giọng.

1. AI đọc sổ phong cách của kênh và tìm tin mới, rồi chọn một chủ đề chưa làm. Lý do chọn và nguồn có ngày nằm ở ô A–Z trên trang video. Không ưng thì bấm **🎲 Chủ đề khác**.
2. AI viết dàn ý và đưa từ khoá tìm clip, sau đó dừng chờ clip.
3. **Việc của bạn:** tải clip vào thư mục `clips` rồi bấm **▶ Chạy tiếp** một lần.
4. Phần còn lại AI làm một mạch:
   - xem clip và dựng bảng;
   - **tự soát lời bình**: sửa câu dài, ý lặp, chữ giật gân, số liệu chưa kiểm, lời dẫn lệch clip. Lý do ghi dưới từng đoạn;
   - đọc giọng và **tự nghe lại**: đoạn thiếu chữ, sai số, đọc quá nhanh hay quá chậm, hoặc im lặng lâu sẽ được đọc lại tối đa 2 lần. Còn lỗi thì đoạn đó hiện đỏ ở thẻ Giọng;
   - xuất bản nháp CapCut;
   - viết thẻ **Đăng**: tiêu đề, chữ thumbnail, gợi ý ảnh, mô tả kèm nguồn và câu miễn trừ.

Video A–Z không dừng chờ duyệt ở Dàn ý và Bảng dựng. Video thường vẫn dừng như cài ở trang Kênh.

**Cách đọc giọng của từng video.** Chọn khi tạo video, hoặc đổi trong mục "Kịch bản & giọng" của trang video.
- **Giọng AI (khoá API)**: dùng giọng đã chọn ở trang Kênh.
- **Tải từng đoạn**: bạn tải file lên cho từng đoạn ở thẻ Giọng.
- **File giọng cả bài**: DClip cắt file theo kịch bản.

**Ở thẻ Giọng, mỗi đoạn có các nút:**
- **🔁 Đọc lại**: đọc lại với cùng chữ; mỗi lần đọc là một lần tính tiền.
- **✏ Sửa lời**: sửa chữ rồi đọc lại riêng đoạn đó.
- **Tải file lên…**: dùng file của bạn cho đoạn này. File được giữ cho đến khi bạn đổi chữ của đoạn.

## 🎬 Xem thử trong app

Sau bước Giọng, mở thẻ **🎬 Xem thử** (cạnh thẻ CapCut) và bấm **Ghép bản xem thử**. DClip ghép một MP4 720p từ đúng
dòng thời gian sẽ xuất sang CapCut (clip, thẻ chữ, bài báo, trích lời, giọng, phụ đề) và phát ngay trong app, không cần
mở CapCut. Video 8 phút mất khoảng 3 phút lần đầu; lần sau chỉ ghép lại cảnh đã đổi. Chuyển cảnh chỉ cắt thẳng, nên
muốn y hệt bản cuối thì xem trong CapCut. Sửa bảng dựng hay giọng thì thẻ báo cần ghép lại. File nằm ở
`xem-thu.mp4` trong thư mục video.

## ♪ Nhạc trong clip

Nhạc trong clip TikTok hay làm video bị báo bản quyền, nên lúc **Nhận clip** DClip nghe từng clip, kể cả khi TikTok không
ghi tên bài:

- có nhạc và có người nói: tách bỏ nhạc, chỉ giữ giọng (tiếng động xung quanh cũng mất theo);
- chỉ có nhạc, có tiếng hát hoặc tách không sạch: tắt tiếng clip;
- không có nhạc: để nguyên.

Nhật ký, thẻ **Clip** và phần Soát video đều báo clip nào bị tách, bị tắt và ở phút nào. Thẻ Clip có hai nút nghe tiếng gốc
và bản đã tách, cùng ô **Tiếng clip** để tự chọn: Tự động, Tách nhạc, Tắt tiếng, Tiếng gốc. File clip gốc không bị sửa.
Video cũ được kiểm bù khi ghép xem thử hoặc xuất CapCut. Lần đầu tải thêm khoảng 37 MB. Tách nhạc giảm nhiều rủi ro nhưng
không bảo đảm YouTube không báo.

## 🔎 Tìm & tải clip TikTok

Thẻ **Clip** có mục **🔎 Tìm & tải clip**, mỗi ô clip của dàn ý một dòng:

- **🔎 AI tìm trên TikTok**: DClip tìm từ khoá của ô trên TikTok (tab nền trong cửa sổ TikTok của DClip), AI đọc
  chú thích các video tìm được và chỉ giữ video đúng chủ đề video và đúng mô tả ô. Máy tìm kiếm web gần như không có
  từng video TikTok, nên DClip tìm thẳng trên TikTok. Bấm ảnh để xem ngay trong app (DClip lấy một bản nhẹ để phát),
  ưng thì **✓ Chọn & tải**.
- **Video đăng trong**: chọn 1 tuần, 1 tháng hay 3 tháng qua thì AI chỉ lấy video mới (DClip đọc ngày đăng trong mã video). Càng hẹp càng ít clip.
- AI nhìn cả ảnh bìa và không lấy phim hoạt hình, hình vẽ minh hoạ, trang chữ hay hình do AI tạo: chỉ lấy cảnh người thật quay.
- **🪟 Mở TikTok có nút Tải**: khi Cài đặt chọn "Cửa sổ riêng của DClip", mở một cửa sổ Edge (hoặc Chrome) hồ sơ riêng ở trang tìm TikTok; mỗi video có nút
  **⤓ Tải vào DClip**. Đăng nhập một lần bằng nút **🔑 Đăng nhập TikTok** ở trang Cài đặt, xong thì đóng cửa sổ đó;
  hồ sơ riêng nằm ở `trinh-duyet-tiktok-edge` (hoặc `-chrome`) trong thư mục dữ liệu, không đụng trình duyệt thường ngày của bạn.
  DClip nói chuyện với cửa sổ này qua cổng gỡ lỗi chỉ mở trên máy (127.0.0.1).
- Hoặc dán link video TikTok vào ô trên cùng rồi bấm **⤓ Tải**.

Clip tải về nằm trong thư mục clip với tên `@tên ô mã.mp4`; DClip ghi sẵn @tên và link gốc. Tải xong bấm
**⤓ Nhận clip** như thường. Bạn chọn clip nào thì bạn chịu trách nhiệm về clip đó. Trình tải là yt-dlp; TikTok đổi
cách chặn thì cập nhật: `.venv\Scripts\python -m pip install -U yt-dlp`.

## Kiểm thử

```
.venv\Scripts\python -m pytest -q
```

Test không gọi AI, giọng hay mạng thật.
