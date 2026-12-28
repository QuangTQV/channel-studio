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
