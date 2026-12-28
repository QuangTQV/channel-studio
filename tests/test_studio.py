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
    def fake(query, path):
        video.ffmpeg("-f", "lavfi", "-i", "testsrc=duration=1:size=720x1280", "-f", "mp4", path)
        return True

    monkeypatch.setattr(video, "stock_video", fake)
    meta = make(tmp_path)
    assert (pipeline.folder() / meta["id"] / "video.mp4").stat().st_size > 1000
