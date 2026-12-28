"""Dựng video dọc 1080x1920: mỗi cảnh một khung chữ kèm giọng đọc."""

import asyncio
import os
import random
import re
import subprocess
import time
from pathlib import Path

import httpx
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


def stock_photo(query: str, path: Path) -> bool:
    """Ảnh miễn phí từ Pexels theo từ khóa (cần PEXELS_API_KEY)."""
    key = config.get("PEXELS_API_KEY")
    if not key or not query:
        return False
    try:
        found = httpx.get("https://api.pexels.com/v1/search", headers={"Authorization": key}, timeout=30,
                          params={"query": query, "orientation": "portrait", "per_page": 8}).raise_for_status().json()
        picture = random.choice(found["photos"])["src"]["large2x"]
        path.write_bytes(httpx.get(picture, timeout=60, follow_redirects=True).raise_for_status().content)
        return True
    except (httpx.HTTPError, KeyError, IndexError, ValueError):
        return False  # thiếu ảnh không được làm hỏng video


def background(query: str, scratch: Path) -> Image.Image:
    """Ưu tiên ảnh Pexels, rồi ảnh của bạn trong assets/ (phải có quyền dùng), cuối cùng là nền màu."""
    images = [p for p in (config.ROOT / "assets").glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png")]
    source = scratch if stock_photo(query, scratch) else random.choice(images) if images else None
    if source:
        picture = ImageOps.fit(Image.open(source).convert("RGB"), SIZE)
        return Image.blend(picture, Image.new("RGB", SIZE), 0.4)
    top, bottom = random.choice([((24, 32, 72), (90, 40, 110)), ((8, 60, 70), (20, 110, 90)), ((70, 24, 40), (150, 70, 40))])
    mask = Image.linear_gradient("L").resize(SIZE)
    return Image.composite(Image.new("RGB", SIZE, bottom), Image.new("RGB", SIZE, top), mask)


def text_layer(text: str, path: Path, size: int, center: int, color: str = "white") -> None:
    """Một lớp chữ nền trong suốt, căn giữa quanh độ cao `center`."""
    image = Image.new("RGBA", SIZE)
    draw = ImageDraw.Draw(image)
    face = font(size)
    lines = wrap(draw, text, face, SIZE[0] - 160)
    step = size * 1.4
    y = center - len(lines) * step / 2
    for line in lines:
        draw.text((SIZE[0] / 2, y), line, font=face, fill=color, anchor="ma", stroke_width=5, stroke_fill="black")
        y += step
    image.save(path)


def captions(voice: str, duration: float, words: int = 5) -> list[tuple[str, float, float]]:
    """Chia lời đọc thành cụm ngắn, thời gian tỉ lệ theo số ký tự."""
    tokens = voice.split()
    chunks = [" ".join(tokens[i:i + words]) for i in range(0, len(tokens), words)]
    total = sum(len(c) for c in chunks) or 1
    out, start = [], 0.0
    for chunk in chunks:
        end = start + duration * len(chunk) / total
        out.append((chunk, round(start, 3), round(end, 3)))
        start = end
    return out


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


def duration_of(path: Path) -> float:
    info = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-i", str(path)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stderr
    found = re.search(r"Duration: (\d+):(\d+):([\d.]+)", info)
    if not found:
        raise RuntimeError("File giọng đọc hỏng")
    hours, minutes, seconds = found.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def scene_clip(scene: dict, folder: Path, i: int, voice, note: str) -> Path:
    base, audio, part = folder / f"{i}.png", folder / f"{i}.mp3", folder / f"{i}.mp4"
    background(scene.get("image", ""), folder / f"{i}.photo").save(base)
    voice(scene["voice"], audio)
    length = duration_of(audio) + 0.25
    layers = [(folder / f"{i}-title.png", 0, length)]
    text_layer(scene["text"], layers[0][0], 92, 620)
    for n, (chunk, start, end) in enumerate(captions(scene["voice"], length)):
        layers.append((folder / f"{i}-cap{n}.png", start, end))
        text_layer(chunk, layers[-1][0], 62, 1350, "#ffe14d")
    if note:
        layers.append((folder / f"{i}-note.png", 0, length))
        text_layer(note, layers[-1][0], 40, 1600)
    inputs = ["-loop", "1", "-framerate", "30", "-i", base, "-i", audio]
    graph = ["[0:v]zoompan=z='min(1+0.0005*on,1.15)':d=1:x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':s=1080x1920:fps=30[v0]"]
    for n, (layer, start, end) in enumerate(layers):
        inputs += ["-i", layer]
        graph.append(f"[v{n}][{n + 2}:v]overlay=enable='between(t,{start},{end})'[v{n + 1}]")
    ffmpeg(*inputs, "-filter_complex", ";".join(graph), "-map", f"[v{len(layers)}]", "-map", "1:a", "-af", "apad",
           "-t", f"{length:.3f}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "44100", "-ac", "2", part)
    return part


def render(scenes: list[dict], folder: Path, voice=speak, note: str = "") -> Path:
    """`note` hiện ở cảnh cuối (ví dụ thông báo link tiếp thị)."""
    parts = [scene_clip(s, folder, i, voice, note if i == len(scenes) - 1 else "") for i, s in enumerate(scenes)]
    playlist = folder / "parts.txt"
    playlist.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    output, joined = folder / "video.mp4", folder / "joined.mp4"
    ffmpeg("-f", "concat", "-safe", "0", "-i", playlist, "-c", "copy", "-movflags", "+faststart", joined)
    music = sorted((config.ROOT / "assets" / "music").glob("*.mp3"))
    if music:
        ffmpeg("-i", joined, "-stream_loop", "-1", "-i", random.choice(music), "-filter_complex",
               "[1:a]volume=0.1[m];[0:a][m]amix=inputs=2:duration=first:normalize=0[a]", "-map", "0:v", "-map", "[a]",
               "-c:v", "copy", "-c:a", "aac", "-movflags", "+faststart", output)
    else:
        joined.replace(output)
    for leftover in folder.iterdir():
        if leftover != output:
            leftover.unlink()
    return output
