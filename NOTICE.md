# Nguồn code chép

DClip chép một phần code từ hai project khác của cùng chủ kênh rồi sửa cho hợp. Hai project gốc không bị sửa.

| File DClip | Chép từ | Commit gốc |
|---|---|---|
| `src/dclip/ai.py` | MarketDesk `src/marketdesk/ai.py` (bỏ run_agent, ask_with_fallback → ask_step) | 02af5fd |
| `src/dclip/whisper.py` | MarketDesk `src/marketdesk/voice/words.py` (thêm thiết bị auto GPU→CPU, khoá chung) | 02af5fd |
| `src/dclip/voice/ai33.py` | MarketDesk `src/marketdesk/voice/ai33.py` (đổi import, câu hướng dẫn) | 02af5fd |
| `src/dclip/voice/minimax.py` | MarketDesk `src/marketdesk/voice/minimax.py` (đổi import, câu hướng dẫn) | 02af5fd |
| `src/dclip/voice/split.py` | MarketDesk `src/marketdesk/voice/split.py` (đổi import, câu hướng dẫn) | 02af5fd |
| `src/dclip/capcut/khung.py` | DVideoPro `src/dungphim/capcut_khung.py` (nguyên văn) | 05d0204 |
| `src/dclip/capcut/writer.py` | DVideoPro `src/dungphim/capcut.py` phần `_Writer`, `write_draft` | 05d0204 |
| `src/dclip/capcut/install.py` | DVideoPro `src/dungphim/capcut.py` phần đặt bản nháp (`find_capcut`, `install`…; file dấu `dclip.json`) | 05d0204 |
| `src/dclip/timeline.py` (Key, Media, Clip, Timeline, measure_text) | DVideoPro `src/dungphim/desk.py` | 05d0204 |
| `src/dclip/desktop.py` | DVideoPro `src/dungphim/desktop.py` (đổi tên, chỗ để, cách xem việc đang chạy; thêm `build_app`) | c313984 |

# Mô hình nghe và tách nhạc

`src/dclip/music.py` tải (hoặc bộ cài mang theo) hai mô hình, không sửa nội dung file:

- **YAMNet** (nhận ra nhạc), © 2019 The TensorFlow Authors, giấy phép Apache 2.0 (http://www.apache.org/licenses/LICENSE-2.0). Bản ONNX: https://huggingface.co/audiojs/yamnet (đổi sang ONNX, trọng số float16). Tên lớp âm thanh theo AudioSet ontology của Google, CC BY-SA 4.0.
- **UVR_MDXNET_3_9662** (tách giọng), của Ultimate Vocal Remover: Anjok07, KimberleyJSN và cộng đồng UVR (https://github.com/Anjok07/ultimatevocalremovergui). Kiến trúc KUIELab-MDX-Net: Woosung Choi, Minseok Kim, Jaehwa Chung, Daewon Lee, Soonyoung Jung. Bản sao https://huggingface.co/Acapellas/uvr5-models ghi giấy phép MIT:

> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions: The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
