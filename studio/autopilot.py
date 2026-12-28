"""Một nhịp tự vận hành, chạy lặp lại mỗi giờ: nhận lệnh duyệt, đăng bài, làm video mới, dọn dẹp.

Chạy lại bao nhiêu lần cũng được: việc đã xong không làm lại, việc lỗi được thử lại ở nhịp sau.
"""

import json
import logging
import os
import shutil
import time
from datetime import datetime
from logging.handlers import RotatingFileHandler

from . import config, explainer, llm, notify, pipeline

log = logging.getLogger("studio.auto")
PAUSE_HOURS = 6


def state() -> dict:
    path = config.data_dir() / "state.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def remember(values: dict) -> None:
    pipeline.write_json(config.data_dir() / "state.json", values)


def lock() -> bool:
    """Không cho hai nhịp chạy chồng nhau. Khóa cũ hơn 3 giờ coi như của lần chạy bị tắt ngang."""
    path = config.data_dir() / "run.lock"
    if path.exists() and time.time() - path.stat().st_mtime > 3 * 3600:
        path.unlink()
    try:
        os.close(os.open(path, os.O_CREAT | os.O_EXCL))
        return True
    except FileExistsError:
        return False


def made_today() -> int:
    today = datetime.now().strftime("%Y%m%d")
    return sum(m["id"].startswith(today) for m in pipeline.videos())


def pick_topic(current: dict) -> str:
    """Giữ chủ đề đang làm dở cho đến khi xong, để dùng lại phần đã tạo."""
    if current.get("topic"):
        return current["topic"]
    topic = pipeline.next_topic()
    if not topic and config.get("STYLE") == "explainer":
        done = "; ".join(m["title"] for m in pipeline.videos()[-30:])
        result = llm.complete("Chỉ trả lời một dòng là chủ đề video, không giải thích.",
                              f"Kênh: {config.get('NICHE', 'kiến thức đời sống')}. Đã làm: {done}. Đề xuất chủ đề mới.")
        if not result:
            raise RuntimeError("Chưa gọi được AI để chọn chủ đề")
        topic = result[0].splitlines()[0].strip(' "')[:120]
    return topic


def create(current: dict) -> None:
    topic = pick_topic(current)
    current["topic"] = topic
    remember(current)
    if config.get("STYLE") == "explainer":
        meta = explainer.make(topic, minutes=float(config.get("MINUTES", "1")))
    else:
        meta = pipeline.make(topic)
    current.update(topic="", failures=0)
    quality = meta.get("quality") or {}
    notes = quality.get("problems", []) + [f"cần kiểm tra: {r}" for r in quality.get("risks", [])]
    summary = f"{meta['title']}\nĐiểm: {quality.get('score', '-')}\n" + "\n".join(f"• {n}" for n in notes)
    if meta["status"] == "review":
        notify.ask(meta["id"], pipeline.folder() / meta["id"] / "video.mp4", "Chờ bạn duyệt: " + summary)
        log.info("Chờ duyệt: %s", summary)
    else:
        notify.send("Video đạt chuẩn, sẽ tự đăng: " + summary)


def cleanup(keep_days: float) -> None:
    """Xóa file video đã đăng hết hoặc đã bỏ sau `keep_days` ngày (giữ meta), và bản nháp kẹt quá 2 ngày."""
    now = time.time()
    for meta in pipeline.videos():
        path = pipeline.folder() / meta["id"] / "video.mp4"
        done = meta["status"] == "rejected" or (
            meta["status"] == "approved" and meta["posted"] and not set(pipeline.publish.configured()) - set(meta["posted"]))
        if done and path.exists() and now - path.stat().st_mtime > keep_days * 86400:
            path.unlink()
    for draft in (config.data_dir() / "drafts").glob("*"):
        if draft.is_dir() and now - draft.stat().st_mtime > 2 * 86400:
            shutil.rmtree(draft, ignore_errors=True)


def publish() -> None:
    for line in pipeline.publish_approved():
        notify.send(line)


def tick() -> None:
    current = state()
    decisions, current["offset"] = notify.decisions(current.get("offset", 0))
    waiting = {m["id"] for m in pipeline.videos() if m["status"] == "review"}
    for status, ident in decisions:
        if ident in waiting:
            pipeline.set_status(ident, status)
    remember(current)
    try:
        pipeline.update_views()
    except Exception as error:  # thiếu lượt xem không chặn việc khác
        log.warning("Không lấy được lượt xem: %s", type(error).__name__)
    publish()

    pending = sum(m["status"] == "review" for m in pipeline.videos())
    wanted = made_today() < int(config.get("PER_DAY", "1")) and pending < int(config.get("MAX_PENDING", "3"))
    if wanted and time.time() >= current.get("paused_until", 0):
        try:
            create(current)
        except Exception as error:
            current["failures"] = current.get("failures", 0) + 1
            log.exception("Tạo video lỗi")
            if current["failures"] >= 3:
                # Ngắt tạm để không đốt hạn mức; hết giờ nghỉ tự thử lại.
                current["paused_until"] = time.time() + PAUSE_HOURS * 3600
                current["topic"] = "" if current["failures"] >= 6 else current.get("topic", "")
                notify.send(f"Lỗi {current['failures']} lần liên tiếp, nghỉ {PAUSE_HOURS} giờ rồi thử lại. "
                            f"Lỗi cuối: {type(error).__name__}: {str(error)[:200]}")
        remember(current)
        publish()
    cleanup(float(config.get("KEEP_DAYS", "14")))


def setup_log() -> None:
    handler = RotatingFileHandler(config.data_dir() / "run.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger = logging.getLogger("studio")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def run() -> None:
    setup_log()
    if not lock():
        log.info("Nhịp trước còn đang chạy")
        return
    try:
        tick()
    except Exception:
        log.exception("Nhịp chạy lỗi")
        notify.send("Channel Studio gặp lỗi ngoài dự kiến, xem data/run.log")
        raise
    finally:
        (config.data_dir() / "run.lock").unlink(missing_ok=True)
