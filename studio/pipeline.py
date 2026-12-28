"""Tạo -> chờ duyệt -> đăng. Trạng thái mỗi video nằm trong data/videos/<id>/meta.json."""

import csv
import hashlib
import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from . import config, publish, quality, script, video

# Đổi cách kể giữa các video để kênh không thành một khuôn lặp lại.
FORMATS = ("đập tan một hiểu lầm phổ biến", "kể một tình huống cụ thể có nhân vật", "so sánh hai lựa chọn",
           "ba bước làm ngay hôm nay", "một sai lầm hay gặp và cách sửa", "trả lời một câu hỏi người xem hay thắc mắc")
MAX_ATTEMPTS = 7


def folder() -> Path:
    path = config.data_dir() / "videos"
    path.mkdir(exist_ok=True)
    return path


def write_json(path: Path, data: dict) -> None:
    """Ghi qua file tạm để tắt máy giữa chừng không làm hỏng dữ liệu."""
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def save(meta: dict) -> None:
    write_json(folder() / meta["id"] / "meta.json", meta)


def draft(key: str) -> Path:
    path = config.data_dir() / "drafts" / hashlib.sha1(key.encode()).hexdigest()[:12]
    path.mkdir(parents=True, exist_ok=True)
    return path


def cached(voice):
    """Giọng đọc đã tạo thì dùng lại khi chạy tiếp một bản nháp."""
    def speak(text: str, path: Path) -> None:
        if path.exists():
            return
        partial = path.with_name("partial-" + path.name)
        voice(text, partial)
        timing = partial.with_suffix(".words.json")
        if timing.exists():
            timing.replace(path.with_suffix(".words.json"))
        partial.replace(path)

    return speak


def finish(work: Path, meta: dict, judged: dict | None, shortest: float = 15, check: bool = True) -> dict:
    """Chuyển bản nháp thành video, chấm chất lượng và quyết định có tự duyệt không."""
    previous = [m["title"] for m in videos()]
    ident = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = folder() / ident
    work.rename(target)
    result = quality.verdict_of(meta, judged, target / "video.mp4", previous, shortest) if check else None
    auto = config.get("AUTO_APPROVE") == "1" and (not check or result["passed"])
    meta = {"id": ident, **meta, "quality": result, "posted": {}, "errors": {},
            "status": "approved" if auto else "review"}
    save(meta)
    return meta


def videos() -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder().glob("*/meta.json"))]


def next_topic() -> str:
    """Lấy dòng đầu trong topics.txt chưa làm; hết thì để AI tự chọn."""
    path = config.ROOT / "topics.txt"
    used = {m.get("topic") for m in videos()}
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    return next((t.strip() for t in lines if t.strip() and t.strip() not in used), "")


def products() -> dict[str, str]:
    """products.csv: name,link. Link tiếp thị của bạn."""
    path = config.ROOT / "products.csv"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return {r["name"].strip(): r["link"].strip() for r in csv.DictReader(handle)
                if (r.get("name") or "").strip() and (r.get("link") or "").strip().startswith("http")}


def best_titles(limit: int = 5) -> list[str]:
    seen = [m for m in videos() if m.get("views")]
    return [m["title"] for m in sorted(seen, key=lambda m: -m["views"])[:limit]]


def prompt(topic: str = "") -> str:
    """Lời nhắc để dán vào bản web của một trợ lý AI bất kỳ."""
    titles = [m["title"] for m in videos()]
    return f"{script.SYSTEM}\n\n{script.request(topic or next_topic(), titles, best_titles(), list(products()))}"


def make(topic: str = "", script_file: str = "", voice=video.speak) -> dict:
    """Lỗi giữa chừng thì chạy lại sẽ dùng tiếp kịch bản và giọng đọc đã có trong data/drafts."""
    topic = topic or next_topic()
    manual = Path(script_file).read_text(encoding="utf-8-sig") if script_file else ""
    work = draft(f"short|{topic}|{manual}")
    plan = work / "script.json"
    if plan.exists():
        saved = json.loads(plan.read_text(encoding="utf-8"))
        data, judged = saved["data"], saved["judged"]
    elif manual:
        data, judged = script.parse(manual), None
    else:
        titles = [m["title"] for m in videos()]
        form = f"Cách kể lần này: {FORMATS[len(titles) % len(FORMATS)]}"
        data, judged = quality.improve(
            lambda advice: script.write(topic, titles, best_titles(), list(products()), f"{form}\n{advice}"))
    write_json(plan, {"data": data, "judged": judged})
    link = products().get(data.get("product", "")) or config.get("AFFILIATE_LINK")
    video.render(data["scenes"], work, cached(voice), "Mô tả có link tiếp thị liên kết" if link else "")
    # Kịch bản tự viết là của bạn nên không chấm.
    return finish(work, {"topic": topic, **data, "link": link}, judged, check=not manual)


def set_status(ident: str, status: str) -> None:
    meta = next((m for m in videos() if m["id"] == ident), None)
    if not meta:
        raise SystemExit("Không có video này")
    meta["status"] = status
    save(meta)


def caption(meta: dict) -> str:
    parts = []
    if meta.get("link"):
        # Đặt đầu mô tả để người xem thấy được thông báo tiếp thị.
        parts.append(f"Link tiếp thị liên kết (mình có thể nhận hoa hồng): {meta['link']}")
    parts += [meta["description"], " ".join(f"#{h}" for h in meta["hashtags"])]
    return "\n\n".join(p for p in parts if p)


def update_views() -> int:
    """Lấy lượt xem YouTube để lần sau AI ưu tiên góc nhìn hiệu quả."""
    posted = {m["posted"]["youtube"]: m for m in videos() if "youtube" in m["posted"]}
    if not posted or "youtube" not in publish.configured():
        return 0
    with httpx.Client(timeout=30) as http:
        counts = publish.youtube_views(http, list(posted))
    for ident, views in counts.items():
        meta = posted[ident]
        meta["views"] = views
        save(meta)
    return len(counts)


def publish_approved() -> list[str]:
    """Đăng video đã duyệt, mỗi nền tảng tối đa PUBLISH_PER_DAY video một ngày.

    Đăng rồi thì bỏ qua. Lỗi thì giãn dần: 1, 2, 4... giờ; quá số lần thì dừng và báo.
    """
    log = []
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    everything = videos()
    limit = int(config.get("PUBLISH_PER_DAY", "1"))
    with httpx.Client(timeout=300) as http:
        for name in publish.configured():
            sent = sum(m.get("posted_at", {}).get(name, "").startswith(today) for m in everything)
            for meta in everything:
                if sent >= limit:
                    break
                path = folder() / meta["id"] / "video.mp4"
                tries = meta.setdefault("attempts", {}).get(name, 0)
                if (meta["status"] != "approved" or name in meta["posted"] or not path.exists()
                        or tries >= MAX_ATTEMPTS or meta.setdefault("retry_after", {}).get(name, "") > now.isoformat()):
                    continue
                send = publish.PLATFORMS[name][0]
                try:
                    meta["posted"][name] = send(http, path, meta["title"], caption(meta))
                    meta.setdefault("posted_at", {})[name] = now.isoformat()
                    meta["errors"].pop(name, None)
                    sent += 1
                    log.append(f"Đã đăng {name}: {meta['title']}")
                except (httpx.HTTPError, RuntimeError, KeyError, ValueError, OSError) as error:
                    meta["errors"][name] = str(error) if isinstance(error, RuntimeError) else type(error).__name__
                    # Hết giờ chờ phản hồi thì video có thể đã lên; thử lại dễ đăng trùng.
                    unsure = isinstance(error, (httpx.ReadTimeout, httpx.WriteTimeout))
                    meta["attempts"][name] = MAX_ATTEMPTS if unsure else tries + 1
                    meta["retry_after"][name] = (now + timedelta(hours=2 ** tries)).isoformat()
                    if unsure:
                        log.append(f"Không rõ {name} đã nhận chưa, hãy kiểm tra tay: {meta['title']}")
                    elif tries == 0 or tries + 1 >= MAX_ATTEMPTS:
                        again = "đã dừng thử" if tries + 1 >= MAX_ATTEMPTS else "sẽ tự thử lại"
                        log.append(f"LỖI đăng {name} ({again}): {meta['errors'][name][:200]}")
                save(meta)  # lưu ngay để không đăng trùng nếu dừng giữa chừng
    return log
