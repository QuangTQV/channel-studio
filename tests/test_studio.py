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
    for name in ("AUTO_APPROVE", "TELEGRAM_BOT_TOKEN", "STYLE", "PER_DAY", "MIN_SCORE"):
        monkeypatch.delenv(name, raising=False)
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


def fake_ai(monkeypatch, scores):
    """Biên tập viên giả chấm lần lượt theo `scores`."""
    import json

    from studio import llm, quality

    marks = iter(scores)
    calls = []

    def complete(system, user):
        calls.append(system)
        if system == quality.CRITIC:
            return json.dumps({"score": next(marks), "problems": ["mở đầu nhạt"], "risks": []}), "fake"
        return SCRIPT, "fake"

    monkeypatch.setattr(llm, "complete", complete)
    return calls


def long_tone(text, path):
    video.ffmpeg("-f", "lavfi", "-i", "sine=duration=16", path)


def test_weak_script_is_rewritten_and_only_good_video_is_auto_approved(monkeypatch):
    from studio import quality

    monkeypatch.setenv("AUTO_APPROVE", "1")
    calls = fake_ai(monkeypatch, [4, 9, 5, 6])
    good = pipeline.make("một", voice=long_tone)
    assert good["status"] == "approved" and good["quality"]["score"] == 9
    assert calls.count(quality.CRITIC) == 2
    weak = pipeline.make("hai", voice=long_tone)
    assert weak["status"] == "review" and weak["quality"]["problems"]


def test_silent_video_fails_inspection(tmp_path):
    from studio import quality

    clip = tmp_path / "v.mp4"
    video.ffmpeg("-f", "lavfi", "-i", "color=black:s=320x320:d=20", "-f", "lavfi", "-i", "anullsrc", "-t", "20", clip)
    found = " ".join(quality.inspect(clip))
    assert "tiếng" in found and "câm" in found and "đen" in found


def test_autopilot_resumes_after_failure_and_respects_daily_limit(monkeypatch):
    from studio import autopilot, quality

    calls = fake_ai(monkeypatch, [8])
    spoken = []

    def flaky(text, path):
        if not spoken:
            spoken.append(1)
            raise ConnectionError
        long_tone(text, path)

    monkeypatch.setattr(pipeline, "next_topic", lambda: "chủ đề")
    original = pipeline.make
    monkeypatch.setattr(pipeline, "make", lambda topic="": original(topic, voice=flaky))
    autopilot.tick()
    assert not pipeline.videos() and autopilot.state()["failures"] == 1
    autopilot.tick()
    autopilot.tick()
    assert len(pipeline.videos()) == 1 and autopilot.state()["failures"] == 0
    assert len(calls) == 2 and calls[1] == quality.CRITIC  # không viết lại kịch bản khi chạy tiếp


def test_autopilot_pauses_after_repeated_failures(monkeypatch):
    from studio import autopilot

    tries = []
    monkeypatch.setattr(autopilot, "create", lambda current: tries.append(1) or 1 / 0)
    for _ in range(5):
        autopilot.tick()
    assert len(tries) == 3


def test_only_one_run_at_a_time():
    from studio import autopilot

    assert autopilot.lock() and not autopilot.lock()


def test_publishing_backs_off_and_limits_per_day(monkeypatch, tmp_path):
    attempts = []

    def fail(*args):
        attempts.append(1)
        raise RuntimeError("HTTP 500")

    monkeypatch.setenv("FB_PAGE_ID", "1")
    monkeypatch.setitem(publish.PLATFORMS, "facebook", (fail, ("FB_PAGE_ID",)))
    first = make(tmp_path)
    pipeline.set_status(first["id"], "approved")
    pipeline.publish_approved()
    pipeline.publish_approved()
    assert len(attempts) == 1  # chưa đến giờ thử lại
    second = make(tmp_path)
    pipeline.set_status(second["id"], "approved")
    monkeypatch.setitem(publish.PLATFORMS, "facebook", (lambda *a: "ok", ("FB_PAGE_ID",)))
    pipeline.publish_approved()
    assert sum(bool(m["posted"]) for m in pipeline.videos()) == 1


def test_telegram_accepts_only_own_chat(monkeypatch):
    from studio import notify

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "5")
    updates = [{"update_id": n, "callback_query": {"id": "c", "data": f"approved:{ident}", "message": {"chat": {"id": chat}}}}
               for n, chat, ident in ((1, 5, "a"), (2, 6, "b"))]
    client = httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"result": updates if "getUpdates" in str(r.url) else True})))
    assert notify.decisions(0, client) == ([("approved", "a")], 3)


def test_recap_uses_own_pictures_in_order_and_waits_for_review(monkeypatch, tmp_path):
    from PIL import Image

    from studio import llm, recap, sources

    media = tmp_path / "truyen"
    media.mkdir()
    Image.new("RGB", (300, 1500), "blue").save(media / "10.png")  # trang dài, được cuộn
    Image.new("RGB", (640, 360), "red").save(media / "2.png")
    assert [p.name for p in sorted(media.glob("*.png"), key=sources.natural)] == ["2.png", "10.png"]
    with pytest.raises(RuntimeError):
        recap.make("Phim", "movie", str(media), voice=tone)
    (media / "notes.txt").write_text("Phim hay", encoding="utf-8")
    plan = '{"title": "T", "scenes": [{"heading": "A", "voice": "một"}, {"heading": "B", "voice": "hai"}]}'
    seen = []
    monkeypatch.setattr(llm, "see", lambda s, u, images: seen.append(images[0].name) or (plan, "fake"))
    monkeypatch.setenv("AUTO_APPROVE", "1")
    meta = recap.make("Phim", "movie", str(media), voice=tone)
    out = pipeline.folder() / meta["id"] / "video.mp4"
    assert meta["status"] == "review" and abs(video.duration_of(out) - 2.7) < 0.3


def test_anilist_facts_and_pictures():
    from studio import recap

    found = {"title": {"romaji": "R", "english": None}, "description": "<br>Chuyện", "genres": ["Drama"],
             "averageScore": 80, "bannerImage": None, "coverImage": {"extraLarge": "https://x/c.jpg"},
             "characters": {"nodes": [{"name": {"full": "Nhân vật"}, "image": {"large": "https://x/n.png"}}]}}
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": {"Media": found}})))
    info = recap.lookup("R", "anime", client)
    assert info["pictures"] == ["https://x/c.jpg", "https://x/n.png"] and "<br>" not in info["facts"]


def test_manga_page_is_split_in_reading_order():
    from PIL import Image, ImageDraw

    from studio import panels

    page = Image.new("RGB", (600, 900), "white")
    draw = ImageDraw.Draw(page)
    for box, color in (((20, 20, 580, 420), "red"), ((20, 440, 290, 880), "green"), ((310, 440, 580, 880), "blue")):
        draw.rectangle(box, fill=color)
    colors = [p.getpixel((p.width // 2, p.height // 2)) for p in panels.split(page)]
    assert colors == [(255, 0, 0), (0, 0, 255), (0, 128, 0)]
    assert [p.getpixel((5, 5)) for p in panels.split(page, right_to_left=False)][1] == (0, 128, 0)
    assert len(panels.split(Image.new("RGB", (400, 600), "gray"))) == 1


def test_image_reading_falls_back_when_no_provider_can_see(monkeypatch, tmp_path):
    from studio import llm

    monkeypatch.setenv("LLM_CHAIN", "local,claude_cli")
    monkeypatch.setitem(llm.VISION, "claude_cli", lambda s, u, i: "thấy")
    assert llm.see("s", "u", []) == ("thấy", "claude_cli")
    monkeypatch.setenv("LLM_CHAIN", "local")
    assert llm.see("s", "u", []) is None


def test_comic_files_and_direct_links_are_unpacked_safely(tmp_path):
    import io
    import zipfile

    from PIL import Image

    from studio import sources

    buffer = io.BytesIO()
    Image.new("RGB", (100, 150), "red").save(buffer, "PNG")
    book = tmp_path / "truyen.cbz"
    with zipfile.ZipFile(book, "w") as archive:
        for name in ("ch1/10.png", "ch1/2.png", "../../thoat.png", "ghi-chu.exe"):
            archive.writestr(name, buffer.getvalue())
    found, temporary = sources.pages(str(book))
    assert [p.name for p in found] == ["0001.png", "0002.png", "0003.png"] and all(p.parent == temporary for p in found)
    Image.new("RGB", (100, 150)).save(tmp_path / "a.pdf")
    assert len(sources.pages(str(tmp_path / "a.pdf"))[0]) == 1

    def serve(content):
        return httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=content)))

    assert len(sources.pages("https://x.test/t.cbz", serve(book.read_bytes()))[0]) == 3
    with pytest.raises(RuntimeError):
        sources.pages("https://x.test/chapter-1", serve(b"<html><img src=1.jpg></html>"))


def test_anilist_link_selects_exact_work():
    from studio import recap

    assert recap.anilist_link("https://anilist.co/manga/118586/Frieren/") == ("MANGA", 118586)
    assert recap.anilist_link("Frieren") is None


def test_recap_attaches_and_discloses_affiliate_link(monkeypatch, tmp_path):
    from PIL import Image

    from studio import llm, recap

    media = tmp_path / "anh"
    media.mkdir()
    Image.new("RGB", (640, 360), "red").save(media / "1.png")
    (media / "notes.txt").write_text("Hay", encoding="utf-8")
    plan = '{"title": "T", "scenes": [{"heading": "A", "voice": "một"}]}'
    monkeypatch.setattr(llm, "see", lambda *a: (plan, "fake"))
    monkeypatch.setattr(pipeline, "products", lambda: {"Phim": "https://x.test/mua"})
    monkeypatch.delenv("AFFILIATE_LINK", raising=False)
    meta = recap.make("Phim", "movie", str(media), voice=tone)
    assert meta["link"] == "https://x.test/mua" and pipeline.caption(meta).startswith("Link tiếp thị liên kết")


def test_open_webcomic_episode_is_downloaded_with_translation_fallback():
    from studio import sources

    index = [{"name": "ep02_X", "translated_languages": ["en"],
              "pages": {"1": "P01.jpg", "2": "P02.jpg", "cover": "c.jpg", "credits": "k.jpg"}}]
    seen = []

    def handler(request):
        seen.append(request.url.path)
        return httpx.Response(200, json=index) if request.url.path.endswith(".json") else httpx.Response(200, content=b"x")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert [p.name for p in sources.pages("pepper:2", client)[0]] == ["0001.jpg", "0002.jpg"]
    assert seen[1:] == ["/0_sources/ep02_X/low-res/en_P01.jpg", "/0_sources/ep02_X/low-res/en_P02.jpg"]
    with pytest.raises(RuntimeError):
        sources.pages("pepper:99", client)


def test_lone_word_joins_previous_caption():
    marks = [["một", 0, 0.2], ["hai", 0.25, 0.4], ["ba", 0.45, 0.6]]
    assert [len(g) for g in video.phrases(marks, 2)] == [3]
    assert [p[0] for p in video.captions("một hai ba", 3.0, 2)] == ["một hai ba"]


def test_offline_voice_needs_model(monkeypatch, tmp_path):
    from studio import tts

    monkeypatch.delenv("PIPER_MODEL", raising=False)
    assert tts.piper("a", tmp_path / "a.mp3") is False


def test_offline_voice_receives_vietnamese_as_utf8(monkeypatch, tmp_path):
    import subprocess

    from studio import tts

    seen = {}

    def fake(command, **options):
        seen.update(options)
        video.ffmpeg("-f", "lavfi", "-i", "sine=duration=1", command[command.index("-f") + 1])

    real = subprocess.run
    monkeypatch.setattr(tts.subprocess, "run", lambda c, **o: fake(c, **o) if "piper" in c else real(c, **o))
    monkeypatch.setenv("PIPER_MODEL", "x.onnx")
    assert tts.piper("Đường đi", tmp_path / "a.mp3")
    assert seen["env"]["PYTHONUTF8"] == "1" and seen["encoding"] == "utf-8"


def test_upload_comic_from_web_page(monkeypatch):
    import threading
    import time
    from http.server import ThreadingHTTPServer

    from pathlib import Path

    from studio import jobs, recap, web

    seen = {}

    def fake(title, kind, media, **options):
        seen.update(title=title, kind=kind, data=Path(media).read_bytes(), **options)
        seen["noted"] = Path(options["notes_file"]).read_text(encoding="utf-8")
        return {"id": "v1"}

    monkeypatch.setattr(recap, "make", fake)
    jobs.release()
    server = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    query = {"name": "tap 1.cbz", "title": "Truyện thử", "minutes": "99", "ltr": "1", "notes": "hay"}
    token = {"X-Token": web.TOKEN}
    try:
        assert "Tạo video từ file truyện" in httpx.get(url).text
        assert httpx.post(f"{url}/create", params=query, content=b"x", headers={"X-Token": "sai"}).status_code == 403
        assert httpx.post(f"{url}/create", params={**query, "name": "a.exe"}, content=b"x", headers=token).status_code == 400
        assert httpx.post(f"{url}/create", params=query, content=b"PK-data", headers=token).status_code == 202
        for _ in range(100):
            if not httpx.get(f"{url}/status").json()["running"]:
                break
            time.sleep(0.05)
        assert httpx.get(f"{url}/status").json()["done"] == "v1"
        assert seen["data"] == b"PK-data" and seen["kind"] == "manga" and seen["noted"] == "hay"
        assert seen["minutes"] == 6 and seen["right_to_left"] is False
        assert jobs.claim("đang bận")
        assert httpx.post(f"{url}/create", params=query, content=b"x", headers=token).status_code == 409
    finally:
        jobs.release()
        server.shutdown()


def test_soundtrack_adds_whoosh_and_ducks_music(monkeypatch, tmp_path):
    from studio import config, recap, video

    monkeypatch.setattr(config, "ROOT", tmp_path)
    voice = tmp_path / "v.wav"
    video.ffmpeg("-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "3", voice)
    monkeypatch.setenv("SFX", "0")
    assert video.soundtrack(voice, [1.0], tmp_path / "a.wav") == voice
    monkeypatch.setenv("SFX", "1")
    mixed = video.soundtrack(voice, [1.0, 2.0], tmp_path / "b.wav")
    assert abs(video.duration_of(mixed) - 3) < 0.05
    loud = video.run_ffmpeg("-i", mixed, "-af", "volumedetect", "-f", "null", "-")
    assert float(loud.split("max_volume:")[1].split()[0]) > -40  # nghe được tiếng vút
    (tmp_path / "assets" / "music").mkdir(parents=True)
    video.ffmpeg("-f", "lavfi", "-i", "sine=frequency=220:duration=1", tmp_path / "assets" / "music" / "m.mp3")
    assert abs(video.duration_of(video.soundtrack(voice, [], tmp_path / "c.wav")) - 3) < 0.05

    layer = recap.Image.new("RGBA", (100, 40))
    small, spot = recap.popped(layer, (10, 10), 0)
    assert small.size == (80, 32) and spot == (20, 14)
    assert recap.popped(layer, (10, 10), 1) == (layer, (10, 10))
