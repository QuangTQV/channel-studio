import httpx
import pytest

from studio import pipeline, publish, script, video

SCRIPT = '{"title": "T", "hashtags": ["#a b"], "scenes": [{"text": "Xin chào", "voice": "Xin chào"}]}'


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    for _, keys in publish.PLATFORMS.values():
        for key in keys:
            monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("AUTO_APPROVE", raising=False)
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("AGNES_API_KEY", raising=False)


def tone(text, path):
    video.ffmpeg("-f", "lavfi", "-i", "sine=duration=1", path)


def make(tmp_path):
    source = tmp_path / "s.json"
    source.write_text(SCRIPT, encoding="utf-8")
    return pipeline.make(script_file=str(source), voice=tone)


def test_bad_script_is_rejected():
    for text in ("không phải json", '{"title": "x", "scenes": []}'):
        with pytest.raises(ValueError):
            script.parse(text)
    assert script.parse(SCRIPT)["hashtags"] == ["ab"]


def test_only_approved_videos_are_posted_once(monkeypatch, tmp_path):
    sent = []
    monkeypatch.setitem(publish.PLATFORMS, "facebook", (lambda *a: sent.append(a) or "id1", ("FB_PAGE_ID",)))
    monkeypatch.setenv("FB_PAGE_ID", "1")
    meta = make(tmp_path)
    assert (pipeline.folder() / meta["id"] / "video.mp4").stat().st_size > 1000
    assert meta["status"] == "review" and pipeline.publish_approved() == [] and not sent
    pipeline.set_status(meta["id"], "approved")
    pipeline.publish_approved()
    pipeline.publish_approved()
    assert len(sent) == 1 and pipeline.videos()[0]["posted"] == {"facebook": "id1"}


def test_facebook_upload_flow(monkeypatch, tmp_path):
    monkeypatch.setenv("FB_PAGE_ID", "9")
    monkeypatch.setenv("FB_PAGE_TOKEN", "secret")
    seen = []

    def handler(request):
        seen.append(request.url.host)
        assert "secret" not in str(request.url)
        return httpx.Response(200, json={"video_id": "v1", "upload_url": "https://rupload.facebook.com/x"})

    clip = tmp_path / "v.mp4"
    clip.write_bytes(b"abc")
    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert publish.facebook(client, clip, "t", "c") == "v1"
    assert seen == ["graph.facebook.com", "rupload.facebook.com", "graph.facebook.com"]


def test_captions_cover_whole_scene():
    parts = video.captions("một hai ba bốn năm sáu bảy", 7.0)
    assert [p[0] for p in parts] == ["một hai ba bốn năm", "sáu bảy"]
    assert parts[0][1] == 0 and parts[-1][2] == 7.0


def test_product_link_is_disclosed(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "products", lambda: {"Sổ": "https://x.test/so"})
    monkeypatch.delenv("AFFILIATE_LINK", raising=False)
    source = tmp_path / "s.json"
    source.write_text(SCRIPT[:-1] + ', "product": "Sổ"}', encoding="utf-8")
    meta = pipeline.make(script_file=str(source), voice=tone)
    assert pipeline.caption(meta).startswith("Link tiếp thị liên kết")
    assert meta["link"] == "https://x.test/so"


def test_review_page_needs_token_and_local_host():
    import threading
    from http.server import ThreadingHTTPServer

    from studio import web

    meta = {"id": "a1", "status": "review", "title": "<b>", "scenes": [], "posted": {}, "description": "", "hashtags": []}
    (pipeline.folder() / "a1").mkdir()
    pipeline.save(meta)
    server = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    try:
        assert "&lt;b&gt;" in httpx.get(url).text
        assert httpx.get(url, headers={"Host": "evil.test"}).status_code == 403
        assert httpx.post(url, data={"id": "a1", "status": "approved", "token": "x"}).status_code == 403
        assert httpx.post(url, data={"id": "a1", "status": "approved", "token": web.TOKEN}).status_code == 303
        assert pipeline.videos()[0]["status"] == "approved"
    finally:
        server.shutdown()


def test_cli_provider_reads_reply_and_skips_when_missing(monkeypatch):
    import sys

    from studio import llm

    monkeypatch.setattr(llm, "_find", lambda name: None)
    assert llm._codex("s", "u") is None
    monkeypatch.setattr(llm, "_find", lambda name: sys.executable)
    echo = "import sys; open('reply.txt','w',encoding='utf-8').write('ok')"
    assert llm._run_cli("x", ["-c", echo], "Xin chào", "reply.txt") == "ok"
    assert "Sản phẩm" in pipeline.prompt("chủ đề")


def test_services_and_custom_command(monkeypatch):
    import sys

    from studio import llm

    calls = []
    monkeypatch.setattr(llm, "_openai_compatible", lambda *a: calls.append(a) or "ok")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert llm.PROVIDERS["groq"]("s", "u") is None
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setenv("GROQ_MODEL", "m")
    assert llm.PROVIDERS["groq"]("s", "u") == "ok" and calls[0][:3] == (llm.SERVICES["groq"], "m", "k")
    monkeypatch.setenv("AI_COMMAND", f'"{sys.executable}" -c print(1)')
    assert llm._command("s", "u").strip() == "1"


def test_stock_footage_is_used_as_background(monkeypatch, tmp_path):
    def fake(query, path, length):
        video.ffmpeg("-f", "lavfi", "-i", "testsrc=duration=1:size=720x1280", "-f", "mp4", path)
        return True

    monkeypatch.setattr(video, "stock_video", fake)
    meta = make(tmp_path)
    assert (pipeline.folder() / meta["id"] / "video.mp4").stat().st_size > 1000


def test_explainer_layers_are_sanitised_and_rendered(monkeypatch):
    import json

    from studio import explainer, llm

    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080"><g id="bg"><rect width="1920" height="1080"/>'
           '<image href="C:/secret.png"/></g><g id="front"><circle cx="900" cy="500" r="200" fill="red"/></g></svg>')
    assert "secret" not in explainer.split_layers(svg)["bg"]
    plan = json.dumps({"title": "T", "scenes": [{"heading": "A", "voice": "một hai", "visual": "x"}]})
    monkeypatch.setattr(llm, "complete", lambda system, user: (plan if system == explainer.SCRIPT else svg, "fake"))
    def broken(text, path):
        raise ConnectionError

    with pytest.raises(ConnectionError):
        explainer.make("chủ đề", voice=broken)
    plan, svg = "hỏng", "hỏng"  # lần hai phải dùng lại kịch bản và tranh đã lưu
    meta = explainer.make("chủ đề", voice=tone)
    assert (pipeline.folder() / meta["id"] / "video.mp4").stat().st_size > 1000
    assert (pipeline.folder() / meta["id"] / "thumbnail.jpg").exists()


def test_review_uses_own_media_and_requires_notes(monkeypatch, tmp_path):
    from PIL import Image

    from studio import llm, review

    media = tmp_path / "sp"
    media.mkdir()
    Image.new("RGB", (800, 600), "red").save(media / "a.jpg")
    with pytest.raises(RuntimeError):
        review.make("Đèn bàn", str(media), voice=tone)
    (media / "notes.txt").write_text("Đèn LED, pin sạc", encoding="utf-8")
    monkeypatch.setattr(llm, "complete", lambda s, u: (SCRIPT, "fake"))
    meta = review.make("Đèn bàn", str(media), voice=tone)
    assert (pipeline.folder() / meta["id"] / "video.mp4").stat().st_size > 1000
    assert meta["status"] == "review"


def test_ai_image_is_downloaded_and_resized(monkeypatch, tmp_path):
    import base64
    import io

    from PIL import Image

    from studio import images

    monkeypatch.setenv("AGNES_API_KEY", "k")
    buffer = io.BytesIO()
    Image.new("RGB", (640, 640)).save(buffer, "PNG")
    reply = {"data": [{"b64_json": base64.b64encode(buffer.getvalue()).decode()}]}
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=reply)))
    images.generate("x", tmp_path / "a.png", client=client)
    assert Image.open(tmp_path / "a.png").size == (1920, 1080)


def test_subtitles_follow_word_timings(tmp_path):
    audio = tmp_path / "a.mp3"
    (tmp_path / "a.words.json").write_text('[["một",0.1,0.4],["hai",0.5,0.9],["ba",2.0,2.4]]', encoding="utf-8")
    assert video.subtitles("x", audio, 3.0, 2) == [("một hai", 0.0, 2.0), ("ba", 2.0, 3.0)]
    assert video.subtitles("một hai", tmp_path / "b.mp3", 2.0, 5) == [("một hai", 0.0, 2.0)]


def test_long_explainer_scene_with_close_up(tmp_path):
    from studio import explainer

    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080"><rect width="1920" height="1080"/></svg>'

    def long_tone(text, path):
        video.ffmpeg("-f", "lavfi", "-i", "sine=duration=8", path)

    part = explainer.clip({"heading": "A", "voice": "một hai ba"}, {"bg": svg, "front": svg}, tmp_path, 0, long_tone)
    assert video.duration_of(part) > 8


def test_voice_falls_back_to_next_service(monkeypatch, tmp_path):
    from studio import tts

    def broken(text, path):
        raise ConnectionError

    monkeypatch.setitem(tts.PROVIDERS, "edge", broken)
    monkeypatch.setitem(tts.PROVIDERS, "openai", lambda t, p: p.write_bytes(b"x") > 0)
    monkeypatch.setenv("TTS_CHAIN", "edge,openai")
    tts.speak("a", tmp_path / "a.mp3")
    assert (tmp_path / "a.mp3").read_bytes() == b"x"
    monkeypatch.setenv("TTS_CHAIN", "edge")
    with pytest.raises(RuntimeError):
        tts.speak("a", tmp_path / "b.mp3")


def test_word_highlight_positions(tmp_path):
    (tmp_path / "a.words.json").write_text('[["thế giới",0.1,0.8],["đổi",0.9,1.2],["thay",1.5,2.0]]', encoding="utf-8")
    assert video.karaoke(tmp_path / "a.mp3", 3.0, 2) == [
        ("thế giới đổi", 0, 0.0, 0.9), ("thế giới đổi", 2, 0.9, 1.5), ("thay", 0, 1.5, 3.0)]
