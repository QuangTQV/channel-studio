"""Dựng video dọc 1080x1920: mỗi cảnh một khung chữ kèm giọng đọc."""

import asyncio
import os
import random
import subprocess
import time
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import config

SIZE = (1080, 1920)
FONTS = ("C:/Windows/Fonts/segoeuib.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
         "/System/Library/Fonts/Supplemental/Arial Bold.ttf")


def font(size: int):
    for path in (config.get("FONT"), *FONTS):
        if path and os.path.exists(path):
            return ImageFont.truetype(path, size)
    raise RuntimeError("Không tìm thấy font tiếng Việt, đặt FONT=đường dẫn file .ttf")


def wrap(draw, text: str, face, width: int) -> list[str]:
    lines: list[str] = []
    for word in text.split():
        candidate = f"{lines[-1]} {word}" if lines else word
        if lines and draw.textlength(candidate, font=face) <= width:
            lines[-1] = candidate
        else:
            lines.append(word)
    return lines


def background() -> Image.Image:
    """Ảnh của bạn trong assets/ (phải là ảnh bạn có quyền dùng), không có thì nền màu."""
    images = [p for p in (config.ROOT / "assets").glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png")]
    if images:
        picture = ImageOps.fit(Image.open(random.choice(images)).convert("RGB"), SIZE)
        return Image.blend(picture, Image.new("RGB", SIZE), 0.45)
    top, bottom = random.choice([((24, 32, 72), (90, 40, 110)), ((8, 60, 70), (20, 110, 90)), ((70, 24, 40), (150, 70, 40))])
    mask = Image.linear_gradient("L").resize(SIZE)
    return Image.composite(Image.new("RGB", SIZE, bottom), Image.new("RGB", SIZE, top), mask)


def slide(text: str, path: Path) -> None:
    image = background()
    draw = ImageDraw.Draw(image)
    face = font(92)
    lines = wrap(draw, text, face, SIZE[0] - 160)
    y = (SIZE[1] - len(lines) * 130) / 2
    for line in lines:
        draw.text((SIZE[0] / 2, y), line, font=face, fill="white", anchor="ma", stroke_width=4, stroke_fill="black")
        y += 130
    image.save(path)


def speak(text: str, path: Path) -> None:
    import edge_tts

    for attempt in range(7):
        try:
            asyncio.run(edge_tts.Communicate(text, config.get("VOICE", "vi-VN-HoaiMyNeural")).save(str(path)))
            return
        except Exception:  # dịch vụ thỉnh thoảng ngắt kết nối
            if attempt == 6:
                raise
            time.sleep(min(30, 5 * (attempt + 1)))


def ffmpeg(*args) -> None:
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", *map(str, args)], check=True)


def render(scenes: list[dict], folder: Path, voice=speak) -> Path:
    parts = []
    for i, scene in enumerate(scenes):
        image, audio, part = folder / f"{i}.png", folder / f"{i}.mp3", folder / f"{i}.mp4"
        slide(scene["text"], image)
        voice(scene["voice"], audio)
        ffmpeg("-loop", "1", "-framerate", "30", "-i", image, "-i", audio, "-c:v", "libx264", "-tune", "stillimage",
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "44100", "-ac", "2", "-shortest", part)
        parts.append(part)
    playlist = folder / "parts.txt"
    playlist.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    output = folder / "video.mp4"
    ffmpeg("-f", "concat", "-safe", "0", "-i", playlist, "-c", "copy", "-movflags", "+faststart", output)
    for leftover in [*parts, playlist, *folder.glob("[0-9]*.png"), *folder.glob("[0-9]*.mp3")]:
        leftover.unlink(missing_ok=True)
    return output
