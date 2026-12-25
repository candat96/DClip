# Thiết kế: DClip, app làm video tổng hợp clip + bình luận

Ngày 2026-12-18. Trạng thái: bản nháp chờ chủ kênh duyệt.

## 1. Mục đích

Chủ kênh muốn làm đều đặn loại video **tổng hợp clip người thật + giọng bình luận** cho khán giả Mỹ, giống 4 kênh đã phân tích: Fed Up America (@usanewofone), Public Signal (@PublicSignal2212), The Receipt Rebellion (UCIAOTahWMr-E_m866PSbubA), Repossessed America (@RepossessedAmerica). Các kênh này chỉ 100–2.300 sub nhưng có video 100 nghìn tới 905 nghìn view, đăng 6–7 video mỗi tuần.

Hiện việc này phải làm qua chat với Claude từng lần. Chủ kênh muốn **một tool trên máy** làm được cả dây chuyền mà không phải vào chat:

> chủ đề → dàn ý + danh sách clip cần tìm (kèm link tìm) → **chủ kênh tự tải clip** → AI xem clip, viết lời bình và chữ trên màn hình cho khớp → **chủ kênh duyệt bảng dựng** → giọng đọc → **bản nháp CapCut** + gói xuất bản

Chủ kênh chỉnh lần cuối và Export trong CapCut. App không tự xuất MP4.

App là **một project riêng** ở `E:\DClip`, có git riêng, tách khỏi DVideoPro (`D:\Tools`) và MarketDesk (`E:\tool-news-fed`). Không sửa gì ở hai project đó.

## 2. Mục tiêu, không làm, phải tránh

**Mục tiêu**
- Một video 17–25 phút đi từ chủ đề tới bản nháp CapCut mà chủ kênh chỉ phải: chọn chủ đề, tải clip, duyệt bảng dựng, chỉnh trong CapCut.
- Dàn ý có **danh sách clip cần tìm**, mỗi ô có mô tả cảnh cần tìm và link tìm sẵn trên TikTok, YouTube, Instagram, Reddit, X.
- Chủ kênh thả clip vào là xong. AI tự chép lời, xem khung hình, đọc @tên tài khoản, xếp clip vào chương, chọn đoạn cắt.
- **Lời bình viết sau khi có clip** và bám theo đúng lời người trong clip.
- Bảng dựng sửa được từng dòng trước khi tạo giọng và xuất.
- Bản nháp CapCut có đủ phong cách của dạng video này (mục 6.7): clip dọc trên nền mờ, @tên gốc, phụ đề, thẻ bài báo tô vàng, chữ động, thẻ chương, giọng dẫn.
- Gói xuất bản: tiêu đề theo công thức, mô tả có disclaimer, mốc chương và danh sách nguồn clip, phụ đề `.srt`, thumbnail.
- Dùng cho **2–3 kênh** cùng dạng (mỗi kênh một giọng, màu, danh sách đối thủ), tổng cộng có thể tới 2–3 video mỗi ngày.
- **Cài được sang máy khác** bằng một bộ cài một file (như DVideoPro-Setup.exe), kèm hướng dẫn.

**Không làm (bản này)**
- Không tự tải clip từ TikTok, YouTube hay bất kỳ nền tảng nào. Chủ kênh tự tải và tự chịu trách nhiệm về clip.
- Không tự đăng YouTube, không làm Shorts, không tự xuất MP4.
- Không dùng ảnh hay video AI để giả làm clip người thật. Ảnh AI chỉ dùng cho thumbnail.
- Không canh tin 24/7, không Telegram.
- Không điều khiển CapCut. Chỉ ghi thư mục bản nháp khi CapCut đã đóng.

**Phải tránh (làm được vẫn coi là hỏng)**
- **Số liệu hay sự việc bịa**, hoặc số liệu không có link nguồn mở được. Mọi con số trong lời bình phải có nguồn.
- **Nói như sự thật một cáo buộc chưa được chứng minh** về một thương hiệu có thật. Lời bình phải phân biệt "đã xác nhận" với "người ta nói trên mạng", như các kênh mẫu làm ("Some of that isn't proven").
- **Video chỉ là ghép clip**, lời bình chỉ là câu nối rỗng. YouTube coi đó là "reused content" và tắt kiếm tiền. Lời bình phải có phân tích, số liệu, góc nhìn.
- Dùng clip mà không ghi @tên và link nguồn.
- Các video giống hệt nhau về câu chữ và cấu trúc (rủi ro "inauthentic content"). Câu nối, tên chương và thứ tự phải thay đổi theo từng video.
- Xuất bản nháp đè lên chỗ chủ kênh đã sửa trong CapCut mà không hỏi.

## 3. Ràng buộc

- **Máy:** Windows 11, ổ E còn chỗ. Đã có Python 3.14, Node, ffmpeg 9.1 trên PATH, git. GPU NVIDIA RTX 3050 6 GB (đủ chạy faster-whisper `small` hoặc `medium` bằng CUDA; không có CUDA thì chạy CPU).
- **AI:** gọi CLI đã đăng nhập sẵn ở chế độ không tương tác: `claude` (Claude Code, gói Max) và `agy` (Antigravity/Gemini). Không dùng API AI trả tiền theo lượt.
- **CapCut:** CapCut PC 10 (định dạng bản nháp 360000 / 197.0.0). DVideoPro đã có bộ ghi bản nháp chạy được trên máy này (`D:\Tools\src\dungphim\capcut.py`, `capcut_khung.py`, `desk.py`, tài liệu `D:\Tools\docs\capcut-dinh-dang.md`). CapCut đang mở thì không ghi.
- **Giọng đọc:** chủ kênh đang dùng ai33.pro, MiniMax, 9Router trong DVideoPro. MarketDesk đã chép gọn ai33 và MiniMax (`E:\tool-news-fed\src\marketdesk\voice\`).
- **Khoá dịch vụ:** để trong `.env` riêng của DClip. Code và AI lập trình không bao giờ in giá trị khoá.
- **Clip nguồn:** file dọc 9:16 hoặc ngang, có thể có logo TikTok và @tên in trên hình, tiếng Anh Mỹ, mỗi clip 10 giây tới 3 phút. Chủ kênh chưa có cách tải cố định, nên app không được dựa vào tên file hay siêu dữ liệu của một công cụ tải cụ thể.
- **Hạn mức:** 2–3 kênh nghĩa là có thể 50–120 clip mỗi ngày cần chép lời và cho AI xem. Hạn mức Claude Max và Antigravity có giới hạn tuần; card đồ hoạ 6 GB chỉ chạy được một Whisper một lúc.
- **Máy khác:** máy cài bằng bộ cài có thể không có GPU NVIDIA, chưa đăng nhập `claude`/`agy`, chưa có CapCut, ổ dữ liệu khác E.

## 4. Các cách đã cân nhắc

**Đặt app ở đâu**

| | Cách | Được | Mất |
|---|---|---|---|
| A | Thêm kiểu video vào DVideoPro | Nhanh, dùng lại giao diện | Giao diện lẫn nhiều nút true crime; DVideoPro dựng theo giọng đọc, dạng này dựng theo clip |
| B | App thứ hai trong cùng bộ code DVideoPro | Chung bộ cài, chung lõi | Dính vào D:\Tools; sửa lõi có thể làm hỏng cả hai |
| **C (đã chọn)** | **Project riêng `E:\DClip`, tự chạy được, chép và cắt gọn phần cần dùng** | Tách bạch, sửa DVideoPro không ảnh hưởng | Một số code trùng với DVideoPro và MarketDesk |

**Chủ kênh chọn C.** Phần chép sang (xuất CapCut, giọng đọc, gọi AI, Whisper, cửa sổ app) được cắt gọn cho riêng dạng clip. Mỗi file chép ghi nguồn và hash commit gốc trong `NOTICE.md`.

**Ai code:** chủ kênh chọn để **Claude viết tài liệu và code luôn** trong phiên làm việc, không theo cách Claude chỉ đạo, Antigravity code như MarketDesk.

**Kịch bản viết khi nào**

| | Cách | Được | Mất |
|---|---|---|---|
| 1 | Viết kịch bản đầy đủ trước, chủ kênh tìm clip khớp từng câu | Biết trước độ dài | Clip thật hiếm khi khớp câu đã viết, phải sửa nhiều |
| **2 (đã chọn)** | **Dàn ý + danh sách clip trước, kịch bản thật viết sau khi có clip** | Lời bình bám đúng lời người trong clip, như các kênh mẫu | Phải chờ có clip mới biết video dài bao nhiêu |

## 5. Phần chủ kênh đã quyết

- App riêng ở `E:\DClip`, project Claude riêng, không dính `D:\Tools`.
- Chỉ một dạng video: tổng hợp clip người thật + giọng bình luận.
- Chủ kênh tự tải clip (bản đầu), tự chịu trách nhiệm. App chỉ đưa link tìm.
- AI xem clip rồi viết lời bình, chữ trên video, chỉnh cho phù hợp.
- Kết quả cuối là bản nháp CapCut. Chủ kênh chỉnh và Export trong CapCut.
- Claude code luôn.

## 6. Thiết kế

### 6.1 Các phần của app

```
┌─ Bàn làm việc (web trên máy, cửa sổ app riêng) ───────────────────┐
│ Kênh │ Video │ Cài đặt                                              │
└──────────────┬──────────────────────────────────────────────────────┘
               │
┌──────────────▼──────────────────────────────────────────────────────┐
│ Dây chuyền một video (hàng đợi theo kênh, chạy lại được từng bước)  │
│ 1 Chủ đề → 2 Dàn ý + clip cần tìm → [chủ kênh tải clip]             │
│ → 3 Nhận clip (chép lời, khung hình, @tên) → 4 Bảng dựng (AI viết)  │
│ → [chủ kênh duyệt] → 5 Giọng đọc → 6 Đồ hoạ → 7 Bản nháp CapCut     │
│ → 8 Gói xuất bản                                                     │
└──────────────────────────────────────────────────────────────────────┘
```

- Mỗi bước đọc file của bước trước, ghi file của mình, cập nhật `state.json`. Chạy lại một bước thì các bước sau thành "cần chạy lại".
- Mỗi bước có công tắc **dừng chờ duyệt**. Mặc định dừng sau bước 2 (để tải clip) và bước 4 (duyệt bảng dựng).
- Việc chạy lâu (Whisper, AI, xuất) chạy nền, có thanh tiến độ, nhật ký và nút Tạm dừng.

### 6.2 Kênh

Mỗi kênh có:
- tên, thư mục dữ liệu;
- giọng dẫn (nhà cung cấp, mã giọng, tốc độ);
- nhận diện: màu chủ (dải phụ đề, tô vàng), phông chữ;
- **danh sách kênh đối thủ** (mặc định 4 kênh ở mục 1);
- **sổ phong cách** `style.md` (mặc định chép từ mục 6.7), chủ kênh sửa được, AI đọc mỗi lần viết;
- disclaimer mặc định cho mô tả.

### 6.3 Bước 1: Chủ đề

- Chủ kênh **gõ chủ đề** (một câu, tuỳ chọn link nguồn và ghi chú), hoặc bấm **Gợi ý chủ đề**.
- **Gợi ý chủ đề:**
  - Lấy video gần đây của các kênh đối thủ qua YouTube Data API (khoá tuỳ chọn): tiêu đề, view, ngày đăng.
  - Tính độ nổi: view chia trung vị view của kênh đó.
  - Đưa cho AI kèm các chủ đề kênh đã làm, để AI đề xuất 5–10 chủ đề.
  - Mỗi chủ đề có: góc nhìn, vì sao đang ăn view (dẫn video đối thủ), độ dễ tìm clip (cao/vừa/thấp, kèm lý do), 2–3 tiêu đề nháp. Không trùng chủ đề kênh đã làm trong 30 ngày.
  - Không có khoá YouTube thì AI gợi ý từ kiến thức và tìm web, ghi rõ "chưa có số liệu đối thủ".
- Kết quả: `topic.json`.

### 6.4 Bước 2: Dàn ý và danh sách clip cần tìm

AI (có quyền tìm web) viết `outline.json`:
- **Mở đầu:** 2–4 ô clip "câu nói bức xúc nhất" để ghép liền nhau.
- **Luận đề:** 1–2 câu đặt vấn đề và câu hỏi treo.
- **5–8 chương**, mỗi chương có:
  - tên chương;
  - ý chính;
  - 2–4 **ô clip**, mỗi ô gồm mô tả cảnh cần tìm (ai, ở đâu, nói gì), độ dài mong muốn và 3–6 **cụm từ khoá tiếng Anh**;
  - 1–2 **số liệu**, mỗi số liệu gồm câu số liệu, tên nguồn, link, ngày và câu trích nguyên văn trên trang.
- **Ô "người bênh"**: ít nhất một ô clip góc nhìn ngược lại.

App tự tạo **link tìm** cho mỗi cụm từ khoá (không cần AI):
- TikTok: `https://www.tiktok.com/search/video?q=<cụm>`
- YouTube Shorts: `https://www.youtube.com/results?search_query=<cụm>&sp=EgIYAQ%253D%253D`
- Instagram: `https://www.instagram.com/explore/search/keyword/?q=<cụm>`
- Reddit: `https://www.reddit.com/search/?q=<cụm>&type=media`
- X: `https://x.com/search?q=<cụm>&f=video`

**Kiểm số liệu (không tốn AI):** app tải trang nguồn và tìm câu trích trong chữ của trang. Trang mở được và có câu trích thì đánh dấu **Đã kiểm**. Trang mở được nhưng không thấy câu thì đánh **Chưa khớp**. Không mở được thì đánh **Không mở được**. Số liệu chưa **Đã kiểm** hiện màu vàng ở bảng dựng, và chủ kênh phải bấm giữ hoặc bỏ.

Trang dàn ý có nút **Chép danh sách tìm clip** (dạng chữ, để dán vào ghi chú) và nút **Mở thư mục clip**.

### 6.5 Bước 3: Nhận clip

Chủ kênh thả file vào `clips/` của video (kéo vào trang, hoặc chép tay vào thư mục), không cần đặt tên. Nhận `.mp4 .mov .webm .mkv`. Với mỗi file mới, app:
1. Đọc thông số bằng ffprobe: độ dài, cỡ khung, có tiếng hay không.
2. **Chép lời** bằng faster-whisper, có mốc từng chữ, ghi `clips/<id>.words.json`.
3. **Bảng khung hình:** cứ 2 giây lấy một khung, tối đa 24 khung, ghép thành ảnh có mốc `MM:SS`. Cách làm như `make_contact_sheet` của DVideoPro.
4. **AI xem clip** (bảng khung hình + lời chép):
   - tóm tắt nội dung;
   - ai đang nói, ở đâu;
   - cảm xúc chính;
   - các câu đắt nhất kèm mốc giây;
   - **@tên tài khoản** đọc được trên hình (nếu có);
   - có lộ thông tin cá nhân cần che không (biển số, mặt trẻ em, số điện thoại, địa chỉ);
   - clip có hợp chủ đề không;
   - gợi ý ô clip nào của dàn ý.
5. Ghi `clips/index.json`.

Trang clip cho chủ kênh: xem từng clip, sửa @tên và **link gốc**, đánh dấu bỏ clip. Ô clip nào của dàn ý còn trống thì hiện rõ kèm lại link tìm.

**Điền nguồn clip cho đỡ gõ tay:**
- Chủ kênh **dán link gốc** của clip (link TikTok, YouTube, Instagram vừa dùng để tải) vào ô của clip. Với TikTok và YouTube, app gọi oEmbed công khai của nền tảng (không tải video, không cần khoá) để tự điền @tên và tiêu đề. Nền tảng khác thì lấy @tên từ chính link nếu có.
- App thử đọc mã video trong tên file (nhiều trang tải đặt tên kiểu `..._7312345678901234567.mp4`) và gợi ý link.
- AI đọc @tên in trên hình (bước 4 ở trên) để gợi ý khi chưa có link.
- Trang dàn ý có mục **Cách tải clip** ngắn: gợi ý dùng trang hay tiện ích tải giữ nguyên link, và nhắc chép link vào DClip.

**Clip thiếu nguồn:** không chặn xuất CapCut. Bảng dựng đếm số clip thiếu @tên. Gói xuất bản ghi `⚠ THIẾU NGUỒN` ở dòng clip đó trong mô tả và mục kiểm trước khi đăng báo đỏ, để chủ kênh không đăng khi chưa đủ nguồn.

### 6.6 Bước 4: Bảng dựng

AI viết `edit.json`: danh sách **đoạn** theo thứ tự phát. AI dùng dàn ý, lời chép và kết quả xem clip, số liệu đã kiểm, và sổ phong cách của kênh. Có 4 loại đoạn:

| Loại | Nội dung | Hình |
|---|---|---|
| `clip` | file, giây vào, giây ra, phụ đề đã làm sạch (bỏ "um", "uh", sửa chữ nghe nhầm), nhãn bối cảnh ngắn tuỳ chọn ("Walmart · Texas") | clip gốc, giữ tiếng |
| `narration` | lời bình (1–3 câu), kiểu hình: `article` (thẻ bài báo), `kinetic` (chữ động), `quote` (khung trích dẫn), `broll` (một đoạn clip khác chạy không tiếng) | theo kiểu hình |
| `chapter` | số chương, tên chương | thẻ chương 2–3 giây |
| `hook_montage` | 2–4 đoạn clip ngắn liền nhau | clip gốc |

**Luật AI phải theo** (lấy từ phân tích các kênh mẫu, ghi trong sổ phong cách):
- Clip chiếm khoảng 65–75% thời lượng, lời bình 25–35%.
- Lời bình mỗi lần 1–3 câu, câu ngắn 5–14 từ, giọng bình tĩnh kiểu phóng sự. Người trong clip bức xúc, giọng dẫn thì không.
- Mỗi chương theo vòng: câu dẫn vào clip → clip → câu chốt sắc → số liệu có nguồn → câu chuyển sang clip sau.
- Mọi con số chỉ lấy từ số liệu đã có trong dàn ý (Đã kiểm hoặc chủ kênh đã giữ).
- Có ít nhất một đoạn góc nhìn ngược lại. Có ít nhất một câu phân biệt điều đã xác nhận với điều chưa được chứng minh khi chủ đề có tin đồn.
- Kết thúc bằng cách quay lại nhân vật ở đầu video và một nhận định. Không xin like hay sub.
- Độ dài mục tiêu theo cài đặt kênh (mặc định 18–22 phút). Không đủ clip thì báo thiếu bao nhiêu phút, không kéo dài lời bình cho đủ.

**Trang bảng dựng** (chủ kênh duyệt):
- Mỗi dòng là một đoạn: loại, thời lượng, chữ. Đoạn clip có trình phát xem trước đúng giây vào và giây ra. Kéo để đổi thứ tự, sửa chữ, sửa giây vào/ra (nút −0,5 giây / +0,5 giây), xoá, thêm.
- Nút **AI viết lại đoạn này** kèm ô ghi chú.
- Thanh tổng: tổng thời lượng, tỉ lệ clip và lời bình, số clip chưa có @tên, số liệu chưa kiểm.
- Bấm **Duyệt** thì đi tiếp.

### 6.7 Phong cách dựng (sổ phong cách mặc định)

Rút từ khung hình và kịch bản của các video 478 nghìn view (Repossessed America) và 905 nghìn view (The Receipt Rebellion). Khung 1920×1080, 30 fps.

Bổ sung 2026-12-18 sau khi xem lại chuyển động thật (`docs/tham-khao/hieu-ung-va-cach-edit.md`).

- **Đoạn clip dọc:** clip đặt giữa, cao đúng khung. Nền hai bên là chính clip đó làm mờ (nền mờ canvas của CapCut). Clip ngang thì tràn khung. Clip zoom chậm 100→105% suốt đoạn.
- **@tên tài khoản:** chữ trắng trên nền tối mờ, góc trên trái của clip, suốt đoạn clip.
- **Phụ đề:**
  - Chữ trắng đậm khoảng 52 px trên dải bo tròn tối mờ, giữa dưới, 1–2 dòng, theo cụm từ từ mốc chữ của Whisper.
  - Lời bình cũng có phụ đề cùng kiểu.
  - **Clip đã có chữ in sẵn thì không thêm phụ đề** (AI xem clip đánh dấu, bảng dựng có công tắc từng đoạn).
- **Dừng hình (`freeze`), kiểu lời bình hay dùng nhất:**
  - Clip vừa chạy dừng ở một khung, lời bình chạy đè lên.
  - Khung bị làm tối 45% hoặc chuyển đen trắng (chọn ở trang Kênh), có zoom chậm.
- **Thẻ bài báo (`article`):**
  - Thẻ trắng hơi nghiêng trên nền màu chủ làm mờ, có tên trang và ngày, tiêu đề bài.
  - Thẻ trượt lên và hiện dần trong 0,4 giây.
  - Câu số liệu được **tô vàng dần** từ 0,5 giây tới 70% đoạn (4 mức).
  - Thẻ dựng bằng chữ (Pillow), không chụp trang thật.
- **Thẻ trích lời cạnh clip (`pull_quote` của đoạn clip dọc):**
  - Clip dời sang phải, bên trái là thẻ trắng trích đúng câu người trong clip đang nói.
  - Chữ đậm dần theo từng từ họ nói, từ có chữ số tô hồng, dưới có `— @tên`.
- **Hình minh hoạ cạnh clip (`props` của đoạn clip dọc):**
  - Khi người trong clip nói tới món đồ hay số tiền thì bên trái hiện ảnh thật kèm con số vàng viền đen, khoảng 3 giây, tối đa 3 hình mỗi clip.
  - Con số phải có trong lời nói quanh lúc đó; hình do AI đặt mà không khớp lời thì app bỏ và báo.
  - Ảnh lấy từ Pixabay (khoá `PIXABAY_API_KEY`, nhớ kết quả 24 giờ, tải hẳn về `hinh-minh-hoa/`) hoặc từ máy. Không có khoá, không có ảnh thì dùng hình vẽ.
- **Chữ động (`kinetic`):** nền gradient pastel đổi màu theo chương, dòng nhãn nhỏ màu chủ, câu chính chữ đậm to hiện theo từng cụm (chữ CapCut).
- **Khung trích dẫn (`quote`):** nền sáng, dấu ngoặc kép màu chủ, câu trích, tên nguồn dưới.
- **Thẻ chương:** nền tối có viền đen trên dưới, "CHAPTER THREE" chữ nhỏ cách chữ, tên chương in hoa to.
- **Âm thanh:**
  - Tiếng gốc của clip giữ nguyên.
  - Clip và giọng dẫn được **cân về cùng −16 LUFS** (đo bằng ffmpeg lúc xuất CapCut).
  - Không nhạc nền: kênh mẫu không dùng.
- **Chuyển cảnh:**
  - Clip nối clip: cắt thẳng.
  - Clip sang đồ hoạ, đồ hoạ sang clip, đồ hoạ sang đồ hoạ: **mờ dần 0,4 giây** (Dissolve của CapCut).
- **Nhịp:** không khoảng lặng. Lời bình vào ngay khi clip dừng.

### 6.8 Bước 5: Giọng đọc

- Mỗi đoạn `narration` đọc thành **một file riêng**, nên độ dài đoạn khớp đúng giọng và sửa một đoạn chỉ đọc lại đoạn đó.
- Nhà cung cấp: ai33.pro, MiniMax, 9Router (chép từ MarketDesk và DVideoPro), hoặc **tự tải giọng lên** (mỗi đoạn một file, hoặc một file cả bài kèm khớp bằng Whisper).
- Sau khi đọc, Whisper chép lại giọng để lấy mốc chữ cho phụ đề và báo chữ đọc sai.
- Có sổ chi phí ký tự theo tháng cho từng kênh.

### 6.9 Bước 6: Đồ hoạ

Render ảnh PNG (và clip ngắn nếu cần) cho thẻ bài báo, khung trích dẫn, thẻ chương, nền chữ động vào `graphics/`. Mỗi file có tên theo nội dung đã băm, để dựng lại thì chỉ vẽ lại cái đã đổi.

### 6.10 Bước 7: Bản nháp CapCut

- Dựng dòng thời gian từ `edit.json`: track hình (clip, đồ hoạ), track âm thanh (tiếng clip, giọng dẫn, nhạc), track chữ (phụ đề, @tên, nhãn).
- Ghi bản nháp bằng bộ ghi chép từ DVideoPro, kèm file dấu `dclip.json`. Chỉ thay bản nháp có file dấu khớp đúng kênh và video.
- **CapCut đang mở thì từ chối** và báo "Đóng CapCut rồi bấm lại".
- Xuất lại: hỏi trước, cất bản cũ (kể cả chỗ chủ kênh đã sửa) vào thùng rác của kênh.
- Thứ CapCut không nhận qua file thì nhật ký ghi "Đoạn …: … — thêm tay trong CapCut".

### 6.11 Bước 8: Gói xuất bản

Gói xuất bản lấy mốc chương và phụ đề từ dòng thời gian **của DClip lúc xuất CapCut**. Chủ kênh cắt, đổi thứ tự trong CapCut thì các mốc này lệch. Vì vậy:
- Trang xuất bản nhắc rõ điều này. Mốc chương trong `mo-ta.txt` sửa được ngay trên trang.
- Nút **Lấy lại từ MP4**: chủ kênh trỏ tới file MP4 đã Export từ CapCut (mặc định tìm `xuat-ban\<video>.mp4`). App chép lời file đó bằng Whisper để làm lại `phu-de.srt`, và dò mốc chương bằng cách so khớp lời đầu mỗi chương với lời chép.
- Không đọc ngược bản nháp CapCut (CapCut có thể lưu dạng không đọc được).

Ghi vào `xuat-ban/`:
- `tieu-de.txt`: 5 tiêu đề theo công thức `[Nhóm người] Are [CẢM XÚC IN HOA] [After/Over] [Thương hiệu] [hành động] — [hệ quả]`, có kiểm tiêu đề không hứa hơn nội dung.
- `mo-ta.txt`: câu tiêu đề, disclaimer của kênh, mốc chương thật lấy từ dòng thời gian, danh sách nguồn số liệu, danh sách nguồn clip (@tên + link nếu có).
- `phu-de.srt`.
- `thumbnail/`: prompt ảnh AI theo mẫu thumbnail của dạng này (2–3 người Mỹ bình thường đang giận dữ hoặc sốc, logo cửa hàng, đạo cụ như hoá đơn khoanh đỏ, mũi tên vàng). Có khoá 9Router thì app tạo ảnh. Ảnh (tạo hoặc chủ kênh tải lên) được ghép dải chữ vàng viền đen 2–4 từ ở đáy, xuất 1280×720.

### 6.12 Bàn làm việc (giao diện)

- Web cục bộ (FastAPI + HTML/JS thuần, không bước build), mở trong **cửa sổ app riêng** (Chrome hoặc Edge chế độ app), có biểu tượng DClip trên Desktop. Đóng cửa sổ là tắt app, việc đang chạy chạy nốt rồi mới tắt. Cách làm như `desktop.py` của DVideoPro.
- **Trang Kênh:** tạo hoặc sửa kênh, giọng, màu, đối thủ, sổ phong cách, công tắc dừng chờ duyệt.
- **Trang Video:** danh sách video của kênh kèm trạng thái, nút **Video mới**. Trang một video có dải 8 bước, mỗi bước một tab: Chủ đề, Dàn ý & tìm clip, Clip, Bảng dựng, Giọng, Đồ hoạ, CapCut, Xuất bản.
- **Trang Cài đặt:** khoá dịch vụ (ghi `.env`, không bao giờ hiện lại giá trị), AI mặc định (`claude` / `agy`), mô hình Whisper và thiết bị (CUDA/CPU), thư mục CapCut.
- Toàn bộ chữ trên giao diện, lỗi và nhật ký bằng tiếng Việt. Nội dung video bằng tiếng Anh.

### 6.13 Hàng đợi và hạn mức

- **Một hàng đợi Whisper chung** cho mọi kênh: chỉ một lượt chép lời chạy một lúc (GPU 6 GB). Các bước khác xếp hàng theo kênh.
- **AI xem clip theo lô:** mỗi lần gọi gửi 3–5 clip (bảng khung hình + lời chép rút gọn), không gọi riêng từng clip. Kết quả lưu đệm theo nội dung file, clip không đổi thì không hỏi lại.
- **Hai bộ máy AI:** mỗi loại việc chọn được `claude` hoặc `agy` trong Cài đặt (mặc định: viết dàn ý và bảng dựng bằng `claude`, xem clip bằng `agy`). Một bộ báo hết hạn mức thì app tự chuyển sang bộ kia và ghi nhật ký. Cả hai cùng hết thì bước dừng ở **Chờ bạn** kèm lý do.
- Trang Cài đặt có ô **số lượt AI đã dùng hôm nay / tuần này** theo từng bộ máy (đếm trong app).

### 6.14 Bộ cài

- Một file `DClip-Setup-<phiên bản>.exe` (PyInstaller + Inno Setup như DVideoPro), cài không cần quyền admin, có Start Menu, Desktop, gỡ cài đặt. Cài đè giữ nguyên `config.yaml`, `.env`, dữ liệu.
- Kèm `ffmpeg`, mô hình Whisper `small`, hướng dẫn PDF. Không kèm khoá dịch vụ, CLI AI, CapCut.
- **Tự kiểm khi mở:** có GPU NVIDIA dùng được thì chạy CUDA, không thì CPU (báo chậm hơn). Chưa có hay chưa đăng nhập `claude`/`agy` thì trang Cài đặt báo rõ cách cài và đăng nhập. Không thấy CapCut thì bước 7 báo và cho chọn thư mục bản nháp tay.
- Lần mở đầu hỏi thư mục dữ liệu (mặc định `<ổ có nhiều chỗ nhất>:\DClip-data`).

### 6.15 Dữ liệu

- Code ở `E:\DClip`. Dữ liệu ở `E:\DClip-data` (đổi được trong `config.yaml`), ngoài repo.
- `E:\DClip-data\kenh\<kênh>\video\<mã>-<tên-ngắn>\`: `state.json`, `topic.json`, `outline.json`, `clips/`, `edit.json`, `voice/`, `graphics/`, `capcut.json`, `xuat-ban/`, `log/`.
- Ghi file quan trọng nguyên tử (`*.tmp` rồi `os.replace`). JSON `ensure_ascii=False, indent=2`.

## 7. Để lại cho người làm

- Tên module, schema chi tiết của các file JSON, cấu trúc thư mục code: ghi ở `docs/02-kien-truc.md` (viết cùng kế hoạch).
- Cách ghi chữ động sang CapCut (hiệu ứng hiện chữ có ghi được qua file bản nháp không): thử trên CapCut thật. Không được thì render sẵn thành clip.
- Chọn mô hình Whisper mặc định (`small` hay `medium`) theo tốc độ đo trên RTX 3050.
- Cách vẽ thẻ bài báo chi tiết (phông, độ nghiêng, chỗ đặt).
- Chia đợt và điểm dừng trong `docs/ke-hoach/`.

## 8. Quyết định do Claude đề xuất (chủ kênh kiểm lại)

1. **Tên app DClip**, dữ liệu ở `E:\DClip-data`.
2. **Nhiều kênh ngay từ đầu** (MarketDesk chỉ một kênh). Lý do: các kênh mẫu chạy theo nhóm và đăng chung (collab), và chủ kênh đang chạy khoảng 10 kênh trong DVideoPro.
3. **Chỉ tiếng Anh Mỹ** cho nội dung video bản đầu.
4. **Kịch bản thật viết sau khi có clip** (cách 2 ở mục 4).
5. **Mỗi đoạn lời bình một file giọng.**
6. **Thẻ bài báo dựng bằng chữ**, không chụp trang thật ở bản đầu. Chụp trang thật vướng banner cookie, paywall và quảng cáo; để đợt sau.
7. **Kiểm số liệu bằng cách tải trang và tìm câu trích**, không tốn AI.
8. **Lưu bằng file JSON theo thư mục video, không dùng SQLite.** Không có kho tin lớn như MarketDesk.
9. **Gợi ý chủ đề dùng YouTube Data API** nếu có khoá. Nguồn xu hướng của `E:\tool-usa-trend` (Google Trends, Google News, Reddit) để đợt sau.
10. **Mặc định dừng chờ duyệt sau bước 2 và bước 4.**
11. **Chép code thay vì phụ thuộc** DVideoPro và MarketDesk, ghi nguồn trong `NOTICE.md`.
12. **Clip thiếu nguồn chỉ cảnh báo, không chặn xuất CapCut**; gói xuất bản và mục kiểm trước khi đăng báo đỏ (mục 6.5).
13. **Điền nguồn bằng link dán vào + oEmbed**, không phụ thuộc công cụ tải (mục 6.5).
14. **Gói xuất bản lấy từ dòng thời gian của DClip**, có nút **Lấy lại từ MP4** khi chủ kênh sửa nhiều trong CapCut (mục 6.11).
15. **Xem clip theo lô 3–5 clip một lần gọi, mặc định bằng `agy`**, viết bằng `claude`, tự chuyển khi hết hạn mức (mục 6.13).

Chủ kênh đã trả lời (2026-12-18): chạy **2–3 kênh**, **cần bộ cài** cho máy khác, **chưa có cách tải clip cố định**.

Tài liệu tham khảo cho lời nhắc của AI: `docs/tham-khao/phan-tich-4-kenh.md` (cấu trúc kịch bản, câu mẫu, khung hình, tiêu đề, thumbnail của 4 kênh mẫu).

## 9. Thứ tự làm (đề xuất, chi tiết ở kế hoạch)

- **Đợt 1, xương sống:** kênh, video, bước 2 → 7 với chủ đề gõ tay. Ra được bản nháp CapCut thật từ clip thật.
- **Đợt 2, xuất bản và gọt dựng:** bước 8 (tiêu đề, mô tả, `.srt`, thumbnail), nhạc nền, sửa phong cách sau khi xem bản nháp đầu trong CapCut.
- **Đợt 3, chủ đề:** bước 1 gợi ý chủ đề từ đối thủ, đếm hạn mức AI.
- **Đợt 4, bộ cài:** `DClip-Setup.exe`, tự kiểm máy mới, hướng dẫn PDF.
