"""Tạo ảnh AI bằng Agnes (tùy chọn, cần AGNES_API_KEY). Cách gọi tham khảo lcy362/agnes-video-generator (MIT)."""

import base64
import time
from pathlib import Path

import httpx
from PIL import Image, ImageOps

from . import config

URL = "https://apihub.agnes-ai.com/v1/images/generations"


def enabled() -> bool:
    return bool(config.get("AGNES_API_KEY"))


def generate(prompt: str, path: Path, size=(1920, 1080), client: httpx.Client | None = None) -> None:
    http = client or httpx.Client(timeout=240)
    try:
        for attempt in range(5):
            response = http.post(URL, headers={"Authorization": f"Bearer {config.get('AGNES_API_KEY')}"},
                                 json={"model": config.get("AGNES_IMAGE_MODEL", "agnes-image-2.5-flash"),
                                       "prompt": prompt, "size": "1536x864", "n": 1})
            if response.status_code not in (429, 500, 502, 503) or attempt == 4:
                break
            time.sleep(20 * (attempt + 1))  # gói miễn phí hay báo bận
        if response.status_code >= 400:
            raise RuntimeError(f"Agnes HTTP {response.status_code}: {response.text[:200]}")
        item = response.json()["data"][0]
        if item.get("b64_json"):
            path.write_bytes(base64.b64decode(item["b64_json"]))
        else:
            path.write_bytes(http.get(item["url"], follow_redirects=True).raise_for_status().content)
    finally:
        if not client:
            http.close()
    ImageOps.fit(Image.open(path).convert("RGB"), size).save(path, "PNG")
