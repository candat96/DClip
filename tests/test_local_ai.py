"""AI nội bộ (Ollama hoặc máy chủ kiểu OpenAI) và máy chỉ có một bộ máy AI."""

from __future__ import annotations

import json

import httpx
import pytest

from dclip import ai, localai, machine, research
from dclip.ai import AiError, AiTimeout, AiUnavailable, ask_json, ask_step
from dclip.config import save_config
from dclip.errors import QuotaHit

OLLAMA = "http://127.0.0.1:11434"
OPENAI = "http://10.0.0.5:8000/v1"
SCHEMA = {"type": "object", "properties": {"ok": {"type": "integer"}}, "required": ["ok"]}


def _local(url=OLLAMA, model="qwen3:8b", vision="", key=""):
    return {"url": url, "model": model, "vision_model": vision, "key": key}


def _ollama(net, answer='{"ok": 1}', *, context=40960, done="stop"):
    net.get(f"{OLLAMA}/api/version").respond(json={"version": "0.40.25"})
    net.post(f"{OLLAMA}/api/show").respond(json={"model_info": {"qwen3.context_length": context}})
    return net.post(f"{OLLAMA}/api/chat").respond(json={"message": {"content": answer}, "done_reason": done})


def _ask(local, prompt="p", **kw):
    return ask_json(prompt, system="s", schema=SCHEMA, engine="local", local=local, timeout=30, **kw)


# ---------- Ollama ----------


def test_ollama_answers_by_schema_with_room_for_the_whole_prompt(net):
    chat = _ollama(net)
    assert _ask(_local(), "chữ " * 9000) == {"ok": 1}
    sent = json.loads(chat.calls[0].request.content)
    assert sent["model"] == "qwen3:8b" and sent["format"] == SCHEMA and sent["stream"] is False
    assert sent["options"]["num_ctx"] > 12000  # mặc định của Ollama ngắn, nó lặng lẽ cắt mất đề bài
    assert '"ok"' in sent["messages"][0]["content"]  # khuôn cũng nằm trong lời nhắc: có mô hình bỏ qua `format`


def test_ollama_thinking_is_switched_off_only_where_it_exists(net):
    """Mô hình nhỏ "nghĩ" mấy phút và chiếm chỗ của câu trả lời; mô hình không biết nghĩ thì đừng gửi cờ này."""
    chat = _ollama(net)
    _ask(_local())
    assert "think" not in json.loads(chat.calls[0].request.content)
    net.post(f"{OLLAMA}/api/show").respond(json={"model_info": {"x.context_length": 32768}, "capabilities": ["thinking"]})
    _ask(_local())
    assert json.loads(chat.calls[1].request.content)["think"] is False


def test_ollama_prompt_longer_than_the_model_can_read_is_refused(net):
    chat = _ollama(net, context=4096)
    with pytest.raises(AiError, match="quá dài"):
        _ask(_local(), "word " * 9000)
    assert not chat.called


def test_ollama_sends_pictures_to_the_vision_model(net, tmp_path):
    chat = _ollama(net)
    pic = tmp_path / "sheet.jpg"
    pic.write_bytes(b"\xff\xd8abc")
    _ask(_local(vision="qwen3-vl:8b"), images=[("k01 contact sheet", pic)])
    sent = json.loads(chat.calls[0].request.content)
    assert sent["model"] == "qwen3-vl:8b" and len(sent["messages"][1]["images"]) == 1
    assert "k01 contact sheet" in sent["messages"][1]["content"]


def test_cut_off_or_incomplete_answer_is_an_error(net):
    _ollama(net, done="length")
    with pytest.raises(AiError, match="cắt giữa chừng"):
        _ask(_local())
    net.post(f"{OLLAMA}/api/chat").respond(json={"message": {"content": '{"khac": 1}'}, "done_reason": "stop"})
    with pytest.raises(AiError, match="khuôn"):
        _ask(_local())


# ---------- máy chủ kiểu OpenAI ----------


def _openai(net):
    net.get("http://10.0.0.5:8000/api/version").respond(404)


def test_openai_style_server_with_key(net):
    _openai(net)
    chat = net.post(f"{OPENAI}/chat/completions").respond(
        json={"choices": [{"message": {"content": '```json\n{"ok": 1}\n```'}, "finish_reason": "stop"}]})
    assert _ask(_local(OPENAI, "m", key="khoa-noi-bo")) == {"ok": 1}
    req = chat.calls[0].request
    assert req.headers["authorization"] == "Bearer khoa-noi-bo"
    assert json.loads(req.content)["response_format"]["type"] == "json_schema"


def test_openai_style_server_without_schema_support(net):
    _openai(net)
    chat = net.post(f"{OPENAI}/chat/completions")
    chat.side_effect = [httpx.Response(400, json={"error": "response_format not supported"}),
                        httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": 2}'}}]})]
    assert _ask(_local(OPENAI, "m")) == {"ok": 2}
    assert "response_format" not in json.loads(chat.calls[1].request.content)


# ---------- lỗi nói bằng tiếng Việt ----------


def test_errors_say_what_to_do(net):
    with pytest.raises(AiUnavailable, match="Cài đặt"):
        _ask(_local(model=""))
    net.get(f"{OLLAMA}/api/version").mock(side_effect=httpx.ConnectError("x"))
    with pytest.raises(AiUnavailable, match="Không nối được"):
        _ask(_local())
    chat = _ollama(net)
    for status, kind, words in ((404, AiUnavailable, "ollama pull qwen3:8b"), (401, AiUnavailable, "khoá"),
                                (429, QuotaHit, "bận"), (500, AiError, "500")):
        chat.respond(status, json={"error": "x"})
        with pytest.raises(kind, match=words):
            _ask(_local())
    chat.mock(side_effect=httpx.ReadTimeout("x"))
    with pytest.raises(AiTimeout):
        _ask(_local())


def test_error_never_shows_the_key(net):
    _openai(net)
    net.post(f"{OPENAI}/chat/completions").respond(500, text="bad key khoa-noi-bo")
    with pytest.raises(AiError) as e:
        _ask(_local(OPENAI, "m", key="khoa-noi-bo"))
    assert "khoa-noi-bo" not in str(e.value)


def test_models_are_listed_for_both_kinds(net):
    _ollama(net)
    net.get(f"{OLLAMA}/api/tags").respond(json={"models": [{"name": "b"}, {"name": "a"}]})
    assert localai.models(_local(OLLAMA + "/")) == {"kind": "ollama", "models": ["a", "b"]}
    _openai(net)
    net.get(f"{OPENAI}/models").respond(json={"data": [{"id": "m"}]})
    assert localai.models(_local(OPENAI)) == {"kind": "openai", "models": ["m"]}


# ---------- chọn bộ máy ----------


def test_only_antigravity_does_every_step(cfg, monkeypatch):
    monkeypatch.setattr(ai, "_installed", lambda e: e == "antigravity")
    calls = []

    def fake(prompt, *, engine, **kw):
        calls.append(engine)
        if engine != "antigravity":
            raise AiUnavailable(f"chưa cài {engine}")
        return {"ok": 1}

    for step in ("topic", "outline", "inspect", "edit", "rewrite", "review", "translate", "publish"):
        assert ask_step(cfg, step, log=lambda m: None, ask=fake, prompt="p", system="s", schema={}) == {"ok": 1}
    assert set(calls) == {"antigravity"}  # không thử lệnh chắc chắn không có


def test_only_local_ai_does_every_step(cfg, monkeypatch):
    monkeypatch.setattr(ai, "_installed", lambda e: False)
    cfg = save_config(cfg, {"ai": {"local": {"url": OLLAMA, "model": "m"}}})
    seen = []

    def fake(prompt, *, engine, **kw):
        seen.append((engine, kw["local"]["url"]))
        return {"ok": 1}

    ask_step(cfg, "edit", log=lambda m: None, ask=fake, prompt="p", system="s", schema={})
    assert seen == [("local", OLLAMA)]


def test_translation_uses_the_engine_of_the_outline(cfg):
    cfg = save_config(cfg, {"ai": {"engine_by_step": {"outline": "local"}}})
    assert cfg.engine_for("translate") == "local"


def test_quota_message_survives_when_no_other_engine_is_here(cfg):
    def fake(prompt, *, engine, **kw):
        if engine == "claude":
            raise QuotaHit("claude hết hạn mức")
        raise AiUnavailable("chưa cài agy")

    with pytest.raises(QuotaHit, match="claude hết hạn mức"):
        ask_step(cfg, "edit", log=lambda m: None, ask=fake, prompt="p", system="s", schema={})


def test_local_ai_gets_the_pages_it_cannot_search_for(cfg, monkeypatch):
    monkeypatch.setattr(ai, "_installed", lambda e: e == "claude")
    prompts = {}

    def fake(prompt, *, engine, **kw):
        prompts[engine] = prompt
        return {"ok": 1}

    args = dict(log=lambda m: None, ask=fake, prompt="p", system="s", schema={}, material=lambda small: "TRANG BÁO")
    ask_step(cfg, "outline", **args)
    cfg = save_config(cfg, {"ai": {"engine_by_step": {"outline": "local"}, "local": {"url": OLLAMA, "model": "m"}}})
    ask_step(cfg, "outline", **args)
    assert prompts["claude"] == "p" and "TRANG BÁO" in prompts["local"]


# ---------- đọc báo thay cho AI không có web ----------


RSS = ("<rss><channel><item><title>Prices &amp; pay</title><link>http://www.bing.com/news/apiclick.aspx?ref=x&amp;"
       "url=https%3a%2f%2fnews.example%2fa&amp;c=1</link><description>Short.</description>"
       "<pubDate>Tue, 22 Dec 2026 11:06:00 GMT</pubDate></item></channel></rss>")


def test_research_opens_owner_links_and_fresh_news(net):
    net.get(url__startswith="https://www.bing.com/news/search").respond(text=RSS)
    net.get("https://news.example/a").respond(text="<nav>Menu</nav><p>" + "Eggs rose 12% in November. " * 30 + "</p>")
    net.get("https://own.example/b").respond(text="<p>" + "Owner page text. " * 30 + "</p>")
    with httpx.Client() as http:
        text = research.gather(["https://own.example/b"], ["Egg prices"], http=http, log=lambda m: None)
    assert text.index("https://own.example/b") < text.index("https://news.example/a")
    assert "Eggs rose 12%" in text and "Menu" not in text and "22 Dec 2026" in text


def test_news_search_asks_for_the_subject_not_the_filler_words():
    asked = research.queries("Americans are walking away from restaurants: they say the bill keeps going up")
    assert asked[0] == "walking away restaurants" and all("Americans" not in q and "they" not in q for q in asked)
    assert research.queries("They say") == ["They say"]  # toàn chữ đệm thì giữ nguyên câu


def test_local_ai_picks_the_news_keywords_itself(cfg, monkeypatch):
    asked = []
    monkeypatch.setattr(research, "gather", lambda links, words, **kw: asked.append(words) or "TRANG")
    cfg = save_config(cfg, {"ai": {"engine_by_step": {"outline": "local"}, "local": {"url": OLLAMA, "model": "m"}}})
    answers = [{"queries": ["restaurant prices", "dining out decline"]}, {"ok": 1}, AiError("hỏng"), {"ok": 1}]

    def fake(prompt, **kw):
        got = answers.pop(0)
        if isinstance(got, Exception):
            raise got
        return got

    from dclip.outline import _pages

    for _ in range(2):  # lần hai mô hình trả từ khoá hỏng: dùng từ khoá rút từ câu chủ đề
        ask_step(cfg, "outline", log=lambda m: None, ask=fake, prompt="p", system="s", schema={},
                 material=lambda small: _pages([], "People are leaving restaurants", lambda m: None, small, []))
    assert asked == [["restaurant prices", "dining out decline"], ["leaving restaurants"]]


def test_links_the_model_miscopied_go_back_to_the_page_it_read(cfg, monkeypatch, net):
    """Mô hình nhỏ chép sai một chữ trong link dài thì số liệu thành "không mở được" oan."""
    from datetime import date

    from dclip import fake, outline
    from dclip.channels import create_channel
    from dclip.videos import create_video

    right = "https://news.example/economy/why-americans-dining-less-140054182.html"
    monkeypatch.setattr(research, "gather", lambda links, words, **kw: f"### T\nURL: {right}\nDate: x\nBody")
    net.route().respond(404)
    cfg = save_config(cfg, {"ai": {"engine_by_step": {"outline": "local"}, "local": {"url": OLLAMA, "model": "m"}}})

    def ask(prompt, *, schema, **kw):
        if schema is not outline.OUTLINE_SCHEMA:
            return {"queries": ["x"]}
        out = fake.fake_ask(prompt, schema=schema)
        facts = [f for c in out["chapters"] for f in c["facts"]]
        for f in facts:
            f["url"] = "https://other.example/x"
        facts[0]["url"] = right.replace("americans-dining", "americans-are-dining")
        return out

    v = create_video(create_channel(cfg, "Kênh"), "T", [], "", today=date(2026, 12, 26))
    urls = [f["url"] for f in outline.all_facts(outline.run_outline(v, cfg, log=lambda m: None, ask=ask))]
    assert urls[0] == right and set(urls[1:]) == {"https://other.example/x"}


def test_research_prefers_pages_that_can_be_opened_again(net):
    """Trang chỉ đọc được tóm tắt thì số liệu lấy ở đó không kiểm được: chỉ dùng khi thiếu trang mở được."""
    items = "".join(RSS.split("<item>")[1].split("</item>")[0].join(["<item>", "</item>"]).replace("fa&amp;", f"f{n}&amp;")
                    for n in "abcd")
    net.get(url__startswith="https://www.bing.com/news/search").respond(text=f"<rss>{items}</rss>")
    net.get("https://news.example/a").respond(text="<p>.</p>")
    for n in "bcd":
        net.get(f"https://news.example/{n}").respond(text="<p>" + "Eggs rose 12% in November. " * 30 + "</p>")
    with httpx.Client() as http:
        text = research.gather([], ["Egg prices"], http=http, log=lambda m: None)
    assert "https://news.example/b" in text and "https://news.example/a" not in text


def test_research_with_no_network_says_so_and_goes_on(net):
    net.route().mock(side_effect=httpx.ConnectError("x"))
    logs = []
    with httpx.Client() as http:
        text = research.gather([], ["Egg prices"], http=http, log=logs.append)
    assert "no pages" in text.lower() and any("Không mở được trang nào" in x for x in logs)


# ---------- Kiểm tra máy ----------


def _rows(cfg, have=(), reach=None):
    return {r["id"]: r for r in machine.check(cfg, which=lambda n: n if n in have else None, capcut=lambda: None,
                                             browser=lambda: None, model_ready=lambda n: True, local=lambda c: reach)}


def test_machine_check_with_antigravity_only(cfg):
    rows = _rows(cfg, have=("agy",))
    assert rows["agy"]["ok"] and not rows["claude"]["ok"]
    assert "Không bắt buộc" in rows["claude"]["fix"] and "Dùng Antigravity cho mọi việc" in rows["claude"]["fix"]


def test_machine_check_with_local_ai(cfg):
    assert "local" not in _rows(cfg)
    cfg = save_config(cfg, {"ai": {"local": {"url": OLLAMA, "model": "m"},
                                   "engine_by_step": {k: "local" for k in cfg.raw["ai"]["engine_by_step"]}}})
    rows = _rows(cfg, reach=None)
    assert rows["local"]["ok"] and "claude" not in rows and "agy" not in rows
    rows = _rows(cfg, reach="Không nối được")
    assert not rows["local"]["ok"] and "Không nối được" in rows["local"]["fix"]


def test_whole_writing_flow_on_local_ai_only(cfg, monkeypatch, net, sample_clips):
    """Dàn ý → xem clip → bảng dựng → thẻ Đăng, mọi câu hỏi đi qua HTTP tới Ollama (giả), không có claude và agy."""
    import shutil
    from datetime import date

    from dclip import clips, edit, fake, outline, publish, vi
    from dclip.channels import create_channel
    from dclip.videos import create_video, read_state

    monkeypatch.setattr(ai, "_installed", lambda e: False)
    cfg = save_config(cfg, {"ai": {"local": {"url": OLLAMA, "model": "m", "vision_model": "mat"}}})
    known = [outline.OUTLINE_SCHEMA, clips.INSPECT_SCHEMA, edit.EDIT_SCHEMA, publish.PUBLISH_SCHEMA, vi.SCHEMA]
    used = []

    def answer(request):
        body = json.loads(request.content)
        schema = next((s for s in known if s == body["format"] or list(s["properties"]) == list(body["format"]["properties"])), None)
        used.append(body["model"])
        out = fake.fake_ask(body["messages"][1]["content"], schema=schema) if schema else {"queries": ["egg prices"]}
        return httpx.Response(200, json={"message": {"content": json.dumps(out)}, "done_reason": "stop"})

    _ollama(net).mock(side_effect=answer)
    net.route().respond(404)  # báo và trang nguồn đều không mở được
    v = create_video(create_channel(cfg, "Kênh"), "Egg prices", [], "", today=date(2026, 12, 26))
    logs = []
    outline.run_outline(v, cfg, log=logs.append)
    shutil.copy2(sample_clips["doc"], v.clips_dir / "@a clip.mp4")
    clips.run_clips(v, cfg, log=logs.append, transcribe=fake.fake_transcribe)
    clips.lock_clips(v, [])
    edit.run_edit(v, cfg, log=logs.append)
    assert publish.run_publish(v, cfg, log=logs.append)["titles"]
    steps = read_state(v)["steps"]
    assert steps["outline"]["status"] == "xong" and steps["edit"]["status"] in ("xong", "cho-ban"), logs
    assert "mat" in used and not any("chưa cài" in x for x in logs)
