"""Video dọc giới thiệu sản phẩm từ ảnh/video bạn tự quay.

Thư mục tư liệu gồm ảnh, video và notes.txt (những điều có thật về sản phẩm).
"""

import shutil
from datetime import datetime
from pathlib import Path

from . import config, llm, pipeline, script, video

PHOTOS = (".jpg", ".jpeg", ".png")
CLIPS = (".mp4", ".mov")

SYSTEM = script.SYSTEM + """
Đây là video giới thiệu sản phẩm. Chỉ dùng thông tin trong ghi chú của người bán, không thêm công dụng, giá,
khuyến mãi, chứng nhận hay trải nghiệm không có trong ghi chú. Nêu cả hạn chế nếu ghi chú có."""


def make(product: str, media: str, voice=video.speak) -> dict:
    source = Path(media)
    notes = source / "notes.txt"
    files = sorted(p for p in source.glob("*") if p.suffix.lower() in PHOTOS + CLIPS)
    if not notes.exists() or not files:
        raise RuntimeError("Thư mục cần có notes.txt và ít nhất một ảnh hoặc video")
    result = llm.complete(SYSTEM, f"Sản phẩm: {product}\nGhi chú của người bán:\n{notes.read_text(encoding='utf-8-sig')[:4000]}")
    if not result:
        raise RuntimeError("Chưa gọi được AI viết kịch bản")
    data = script.parse(result[0])
    link = pipeline.products().get(product) or config.get("AFFILIATE_LINK")
    ident = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder = pipeline.folder() / ident
    folder.mkdir()
    try:
        parts = []
        for i, scene in enumerate(data["scenes"]):
            chosen = files[i % len(files)]
            note = "Mô tả có link tiếp thị liên kết" if link and i == len(data["scenes"]) - 1 else ""
            parts.append(video.scene_clip(scene, folder, i, voice, note, media=chosen))
        video.join(parts, folder)
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    meta = {"id": ident, "topic": product, **data, "link": link, "posted": {}, "errors": {}, "status": "review"}
    pipeline.save(meta)
    return meta
