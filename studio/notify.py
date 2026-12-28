"""Báo về Telegram và nhận lệnh duyệt từ điện thoại (tùy chọn)."""

import json
import logging
from pathlib import Path

import httpx

from . import config

log = logging.getLogger("studio.notify")


def enabled() -> bool:
    return bool(config.get("TELEGRAM_BOT_TOKEN") and config.get("TELEGRAM_CHAT_ID"))


def _call(method: str, client: httpx.Client | None = None, files=None, **data):
    url = f"https://api.telegram.org/bot{config.get('TELEGRAM_BOT_TOKEN')}/{method}"
    try:
        response = (client or httpx).post(url, data=data, files=files, timeout=120)
        response.raise_for_status()
        return response.json()["result"]
    except (httpx.HTTPError, KeyError, ValueError) as error:
        log.warning("Telegram %s lỗi: %s", method, type(error).__name__)  # không ghi URL vì chứa token
        return None


def send(text: str, client=None) -> None:
    log.info(text)
    if enabled():
        _call("sendMessage", client, chat_id=config.get("TELEGRAM_CHAT_ID"), text=text[:4000])


def ask(ident: str, path: Path, text: str, client=None) -> None:
    """Gửi video kèm nút Duyệt/Bỏ."""
    if not enabled():
        return
    chat = config.get("TELEGRAM_CHAT_ID")
    keys = json.dumps({"inline_keyboard": [[{"text": "Duyệt đăng", "callback_data": f"approved:{ident}"},
                                            {"text": "Bỏ", "callback_data": f"rejected:{ident}"}]]})
    if path.stat().st_size < 49_000_000:  # giới hạn gửi file của bot
        with path.open("rb") as handle:
            if _call("sendVideo", client, files={"video": ("video.mp4", handle, "video/mp4")},
                     chat_id=chat, caption=text[:1024], reply_markup=keys):
                return
    _call("sendMessage", client, chat_id=chat, text=f"{text[:3500]}\n(Xem trên máy: python -m studio web)",
          reply_markup=keys)


def decisions(offset: int, client=None) -> tuple[list[tuple[str, str]], int]:
    """Các nút đã bấm từ đúng chat của bạn. Trả ([(trạng thái, id)], offset mới)."""
    if not enabled():
        return [], offset
    out = []
    for update in _call("getUpdates", client, offset=offset, timeout=0) or []:
        offset = update["update_id"] + 1
        pressed = update.get("callback_query") or {}
        chat = str(pressed.get("message", {}).get("chat", {}).get("id", ""))
        status, _, ident = pressed.get("data", "").partition(":")
        if chat == str(config.get("TELEGRAM_CHAT_ID")) and status in ("approved", "rejected"):
            out.append((status, ident))
            _call("answerCallbackQuery", client, callback_query_id=pressed["id"], text="Đã ghi nhận")
    return out, offset
