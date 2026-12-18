# Nguồn code chép

DClip chép một phần code từ hai project khác của cùng chủ kênh rồi sửa cho hợp. Hai project gốc không bị sửa.

| File DClip | Chép từ | Commit gốc |
|---|---|---|
| `src/dclip/ai.py` | MarketDesk `src/marketdesk/ai.py` (bỏ run_agent, ask_with_fallback → ask_step) | 02af5fd |
| `src/dclip/whisper.py` | MarketDesk `src/marketdesk/voice/words.py` (thêm thiết bị auto GPU→CPU, khoá chung) | 02af5fd |
