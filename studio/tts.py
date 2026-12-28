"""Giọng đọc: thử lần lượt TTS_CHAIN (edge, openai, elevenlabs). Ghi kèm mốc từng từ nếu dịch vụ có."""

import asyncio
import json
import logging
import time
from pathlib import Path

import httpx

from . import config

log = logging.getLogger("studio.tts")


async def _edge_stream(text: str, path: Path) -> None:
    import edge_tts

    words = []
    stream = edge_tts.Communicate(text, config.get("VOICE", "vi-VN-HoaiMyNeural"), boundary="WordBoundary").stream()
    with path.open("wb") as audio:
        async for event in stream:
            if event["type"] == "audio":
                audio.write(event["data"])
            elif event["type"] == "WordBoundary":  # đơn vị 100 nano giây
                words.append([event["text"], event["offset"] / 1e7, (event["offset"] + event["duration"]) / 1e7])
    path.with_suffix(".words.json").write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")


def edge(text: str, path: Path) -> bool:
    for attempt in range(7):
        try:
            asyncio.run(_edge_stream(text, path))
            return True
        except Exception:  # dịch vụ thỉnh thoảng ngắt kết nối
            if attempt == 6:
                raise
            time.sleep(min(30, 5 * (attempt + 1)))


def openai(text: str, path: Path) -> bool:
    """OpenAI hoặc máy chủ giọng đọc tương thích (đặt OPENAI_TTS_URL)."""
    key, url = config.get("OPENAI_API_KEY"), config.get("OPENAI_TTS_URL")
    if not key and not url:
        return False
    response = httpx.post(f"{(url or 'https://api.openai.com/v1').rstrip('/')}/audio/speech", timeout=120,
                          headers={"Authorization": f"Bearer {key}"} if key else {},
                          json={"model": config.get("OPENAI_TTS_MODEL", "gpt-4o-mini-tts"),
                                "voice": config.get("OPENAI_TTS_VOICE", "alloy"), "input": text})
    path.write_bytes(response.raise_for_status().content)
    return True


def elevenlabs(text: str, path: Path) -> bool:
    key, voice = config.get("ELEVENLABS_API_KEY"), config.get("ELEVENLABS_VOICE_ID")
    if not key or not voice:
        return False
    response = httpx.post(f"https://api.elevenlabs.io/v1/text-to-speech/{voice}", headers={"xi-api-key": key},
                          timeout=120, json={"text": text, "model_id": config.get("ELEVENLABS_MODEL", "eleven_flash_v2_5")})
    path.write_bytes(response.raise_for_status().content)
    return True


PROVIDERS = {"edge": edge, "openai": openai, "elevenlabs": elevenlabs}


def speak(text: str, path: Path) -> None:
    failures = []
    for name in config.get("TTS_CHAIN", "edge").split(","):
        provider = PROVIDERS.get(name.strip())
        if not provider:
            continue
        path.with_suffix(".words.json").unlink(missing_ok=True)  # mốc của lần thử trước không còn đúng
        try:
            if provider(text, path):
                return
            failures.append(f"{name}: chưa cấu hình")
        except Exception as error:
            log.warning("Giọng đọc %s lỗi: %s", name, type(error).__name__)
            failures.append(f"{name}: {type(error).__name__}")
    raise RuntimeError("Không tạo được giọng đọc. " + "; ".join(failures))
