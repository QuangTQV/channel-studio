"""Tạo video review từ file truyện tải lên trang web, mỗi lần một việc, chạy nền."""

import logging
import threading

from . import recap

log = logging.getLogger("studio.jobs")
LOCK = threading.Lock()
STATE = {"running": False, "title": "", "message": "", "error": "", "done": ""}


class Progress(logging.Handler):
    """Lấy dòng nhật ký mới nhất của luồng đang dựng để hiện lên trang."""

    def __init__(self, ident: int):
        super().__init__(logging.INFO)
        self.ident = ident

    def emit(self, record):
        if record.thread == self.ident:
            STATE["message"] = record.getMessage()


def claim(title: str) -> bool:
    with LOCK:
        if STATE["running"]:
            return False
        STATE.update(running=True, title=title, message="Đang nhận file", error="", done="")
        return True


def release(error: str = "", done: str = "") -> None:
    STATE.update(running=False, error=error, done=done)


def start(upload, **options) -> threading.Thread:
    def work():
        logger = logging.getLogger("studio")
        handler = Progress(threading.get_ident())
        before = logger.level
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        try:
            meta = recap.make(STATE["title"], "manga", str(upload), **options)
            upload.unlink(missing_ok=True)
            release(done=meta["id"])
        except Exception as error:  # hiện lỗi lên trang thay vì chết lặng trong luồng nền
            log.exception("Tạo video lỗi")
            release(error=str(error) or type(error).__name__)
        finally:
            logger.removeHandler(handler)
            logger.setLevel(before)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread
