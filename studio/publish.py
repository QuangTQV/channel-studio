"""Đăng lên YouTube, Facebook Reels, TikTok bằng API chính thức."""

from pathlib import Path

import httpx

from . import config

GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"


def _ok(response: httpx.Response) -> httpx.Response:
    if response.status_code >= 400:
        # Không đưa URL vào lỗi vì có thể chứa token.
        raise RuntimeError(f"HTTP {response.status_code}: {response.text[:300]}")
    return response


def _google_token(http: httpx.Client) -> str:
    return _ok(http.post(GOOGLE_TOKEN, data={
        "client_id": config.get("YOUTUBE_CLIENT_ID"), "client_secret": config.get("YOUTUBE_CLIENT_SECRET"),
        "refresh_token": config.get("YOUTUBE_REFRESH_TOKEN"), "grant_type": "refresh_token"})).json()["access_token"]


def youtube_views(http: httpx.Client, ids: list[str]) -> dict[str, int]:
    headers = {"Authorization": f"Bearer {_google_token(http)}"}
    counts = {}
    for i in range(0, len(ids), 50):
        items = _ok(http.get("https://www.googleapis.com/youtube/v3/videos", headers=headers,
                             params={"part": "statistics", "id": ",".join(ids[i:i + 50])})).json()["items"]
        counts.update({v["id"]: int(v["statistics"].get("viewCount", 0)) for v in items})
    return counts


def youtube(http: httpx.Client, video: Path, title: str, caption: str) -> str:
    token = _google_token(http)
    start = _ok(http.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        headers={"Authorization": f"Bearer {token}", "X-Upload-Content-Type": "video/mp4"},
        json={"snippet": {"title": title, "description": caption, "categoryId": "27"},
              "status": {"privacyStatus": config.get("YOUTUBE_PRIVACY", "private"), "selfDeclaredMadeForKids": False,
                         "containsSyntheticMedia": True}}))
    done = _ok(http.put(start.headers["location"], content=video.read_bytes(),
                        headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4"}))
    ident = done.json()["id"]
    cover = video.with_name("thumbnail.jpg")
    if cover.exists():
        # Kênh chưa xác minh không được đặt ảnh bìa; video vẫn tính là đã đăng.
        http.post(f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={ident}",
                  headers={"Authorization": f"Bearer {token}", "Content-Type": "image/jpeg"}, content=cover.read_bytes())
    return ident


def facebook(http: httpx.Client, video: Path, title: str, caption: str) -> str:
    url = f"https://graph.facebook.com/{config.get('FB_API_VERSION', 'v26.0')}/{config.get('FB_PAGE_ID')}/video_reels"
    token = config.get("FB_PAGE_TOKEN")
    auth = {"Authorization": f"OAuth {token}"}
    start = _ok(http.post(url, headers=auth, data={"upload_phase": "start"})).json()
    data = video.read_bytes()
    _ok(http.post(start["upload_url"], headers={**auth, "offset": "0", "file_size": str(len(data))}, content=data))
    _ok(http.post(url, headers=auth, data={"upload_phase": "finish", "video_id": start["video_id"],
                                           "video_state": "PUBLISHED", "title": title, "description": caption}))
    return start["video_id"]


def tiktok(http: httpx.Client, video: Path, title: str, caption: str) -> str:
    """Gửi vào hộp nháp TikTok; người dùng mở app, dán mô tả và bấm đăng."""
    saved = config.data_dir() / "tiktok_refresh_token"  # TikTok có thể đổi refresh token sau mỗi lần dùng
    refresh = saved.read_text() if saved.exists() else config.get("TIKTOK_REFRESH_TOKEN")
    token = _ok(http.post("https://open.tiktokapis.com/v2/oauth/token/", data={
        "client_key": config.get("TIKTOK_CLIENT_KEY"), "client_secret": config.get("TIKTOK_CLIENT_SECRET"),
        "grant_type": "refresh_token", "refresh_token": refresh})).json()
    saved.write_text(token.get("refresh_token", refresh))
    data = video.read_bytes()
    size = len(data)
    if size > 64_000_000:
        raise RuntimeError("Video quá 64 MB")
    start = _ok(http.post("https://open.tiktokapis.com/v2/post/publish/inbox/video/init/",
                          headers={"Authorization": f"Bearer {token['access_token']}"},
                          json={"source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": size,
                                                "total_chunk_count": 1}})).json()["data"]
    _ok(http.put(start["upload_url"], content=data,
                 headers={"Content-Type": "video/mp4", "Content-Range": f"bytes 0-{size - 1}/{size}"}))
    return start["publish_id"]


PLATFORMS = {
    "youtube": (youtube, ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN")),
    "facebook": (facebook, ("FB_PAGE_ID", "FB_PAGE_TOKEN")),
    "tiktok": (tiktok, ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_REFRESH_TOKEN")),
}


def configured() -> list[str]:
    return [name for name, (_, keys) in PLATFORMS.items() if all(config.get(k) for k in keys)]
