"""Tạo -> chờ duyệt -> đăng. Trạng thái mỗi video nằm trong data/videos/<id>/meta.json."""

import json
import shutil
from datetime import datetime
from pathlib import Path

import httpx

from . import config, publish, script, video


def folder() -> Path:
    path = config.data_dir() / "videos"
    path.mkdir(exist_ok=True)
    return path


def save(meta: dict) -> None:
    path = folder() / meta["id"] / "meta.json"
    path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def videos() -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder().glob("*/meta.json"))]


def next_topic() -> str:
    """Lấy dòng đầu trong topics.txt chưa làm; hết thì để AI tự chọn."""
    path = config.ROOT / "topics.txt"
    used = {m.get("topic") for m in videos()}
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    return next((t.strip() for t in lines if t.strip() and t.strip() not in used), "")


def make(topic: str = "", script_file: str = "", voice=video.speak) -> dict:
    topic = topic or next_topic()
    if script_file:
        data = script.parse(Path(script_file).read_text(encoding="utf-8-sig"))
    else:
        data = script.write(topic, [m["title"] for m in videos()])
    ident = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = folder() / ident
    target.mkdir()
    try:
        video.render(data["scenes"], target, voice)
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise
    meta = {"id": ident, "topic": topic, **data, "posted": {}, "errors": {},
            "status": "approved" if config.get("AUTO_APPROVE") == "1" else "review"}
    save(meta)
    return meta


def set_status(ident: str, status: str) -> None:
    meta = next((m for m in videos() if m["id"] == ident), None)
    if not meta:
        raise SystemExit("Không có video này")
    meta["status"] = status
    save(meta)


def caption(meta: dict) -> str:
    parts = [meta["description"], " ".join(f"#{h}" for h in meta["hashtags"])]
    link = config.get("AFFILIATE_LINK")
    if link:
        parts.append(f"Link tiếp thị liên kết (mình có thể nhận hoa hồng): {link}")
    return "\n\n".join(p for p in parts if p)


def publish_approved() -> list[str]:
    """Đăng video đã duyệt. Nền tảng đã đăng thì bỏ qua, nên chạy lại không bị đăng trùng."""
    log = []
    with httpx.Client(timeout=300) as http:
        for meta in videos():
            if meta["status"] != "approved":
                continue
            for name in publish.configured():
                if name in meta["posted"]:
                    continue
                send = publish.PLATFORMS[name][0]
                try:
                    meta["posted"][name] = send(http, folder() / meta["id"] / "video.mp4", meta["title"], caption(meta))
                    meta["errors"].pop(name, None)
                    log.append(f"{meta['id']} -> {name}: OK")
                except (httpx.HTTPError, RuntimeError, KeyError, ValueError) as error:
                    meta["errors"][name] = str(error) if isinstance(error, RuntimeError) else type(error).__name__
                    log.append(f"{meta['id']} -> {name}: LỖI {meta['errors'][name]}")
                save(meta)  # lưu ngay để không đăng trùng nếu dừng giữa chừng
    return log
