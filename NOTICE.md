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
