"""Dựng video dọc 1080x1920: mỗi cảnh một khung chữ kèm giọng đọc."""

import json
import os
import random
import re
import subprocess
from pathlib import Path

import httpx
import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from . import config
from .tts import speak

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


def _download(url: str, path: Path) -> None:
    response = httpx.get(url, timeout=120, follow_redirects=True, headers={"User-Agent": "channel-studio"})
    path.write_bytes(response.raise_for_status().content)


def stock_video(query: str, path: Path, length: float = 4, every: float = 4) -> bool:
    """Ghép vài đoạn quay dọc từ Pexels, mỗi đoạn vài giây (cần PEXELS_API_KEY)."""
    key = config.get("PEXELS_API_KEY")
    if not key or not query:
        return False
    try:
        found = httpx.get("https://api.pexels.com/videos/search", headers={"Authorization": key}, timeout=30,
                          params={"query": query, "orientation": "portrait", "per_page": 8}).raise_for_status().json()
        wanted = max(1, round(length / every))
        pieces = []
        for n, item in enumerate(random.sample(found["videos"], min(wanted, len(found["videos"])))):
            usable = [f for f in item["video_files"] if f.get("file_type") == "video/mp4" and (f.get("height") or 0) >= 1280]
            if not usable:
                continue
            raw, piece = path.with_name(f"{path.stem}-raw{n}.mp4"), path.with_name(f"{path.stem}-cut{n}.mp4")
            _download(min(usable, key=lambda f: f["height"])["link"], raw)
            ffmpeg("-i", raw, "-t", every, "-an", "-vf",
                   "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30",
                   "-c:v", "libx264", "-pix_fmt", "yuv420p", piece)
            pieces.append(piece)
        if not pieces:
            return False
        playlist = path.with_name(f"{path.stem}-cuts.txt")
        playlist.write_text("".join(f"file '{p.name}'\n" for p in pieces), encoding="utf-8")
        ffmpeg("-f", "concat", "-safe", "0", "-i", playlist, "-c", "copy", "-f", "mp4", path)
        return True
    except (httpx.HTTPError, subprocess.CalledProcessError, KeyError, IndexError, ValueError, TypeError):
        return False  # thiếu cảnh quay không được làm hỏng video


EMOJI_FONTS = (("C:/Windows/Fonts/seguiemj.ttf", 440), ("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", 109),
               ("/System/Library/Fonts/Apple Color Emoji.ttc", 160))


def emoji_layer(emoji: str, path: Path) -> bool:
    """Biểu tượng lớn trên đĩa tròn, làm minh họa khi không có cảnh quay."""
    found = next(((f, size) for f, size in EMOJI_FONTS if os.path.exists(f)), None)
    if not found or not emoji:
        return False
    tile = Image.new("RGBA", (700, 700))
    draw = ImageDraw.Draw(tile)
    face = ImageFont.truetype(*found)
    draw.text((350, 350), emoji, font=face, anchor="mm", embedded_color=True)
    box = tile.getbbox()
    if not box:
        return False
    icon = ImageOps.contain(tile.crop(box), (440, 440))
    image = Image.new("RGBA", SIZE)
    ImageDraw.Draw(image).ellipse((200, 520, 880, 1200), fill=(255, 255, 255, 235))
    image.alpha_composite(icon, ((SIZE[0] - icon.width) // 2, 860 - icon.height // 2))
    image.save(path)
    return True


def background() -> Image.Image:
    """Ảnh của bạn trong assets/ (phải có quyền dùng), không có thì nền màu."""
    images = [p for p in (config.ROOT / "assets").glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png")]
    if images:
        picture = ImageOps.fit(Image.open(random.choice(images)).convert("RGB"), SIZE)
        return Image.blend(picture, Image.new("RGB", SIZE), 0.35)
    top, bottom = random.choice([((24, 32, 72), (90, 40, 110)), ((8, 60, 70), (20, 110, 90)), ((70, 24, 40), (150, 70, 40))])
    mask = Image.linear_gradient("L").resize(SIZE)
    return Image.composite(Image.new("RGB", SIZE, bottom), Image.new("RGB", SIZE, top), mask)


def text_layer(text: str, path: Path, size: int, center: int, color: str = "white", canvas=SIZE) -> None:
    """Một lớp chữ nền trong suốt, căn giữa quanh độ cao `center`."""
    image = Image.new("RGBA", canvas)
    draw = ImageDraw.Draw(image)
    face = font(size)
    lines = wrap(draw, text, face, canvas[0] - 160)
    step = size * 1.4
    y = center - len(lines) * step / 2
    for line in lines:
        draw.text((canvas[0] / 2, y), line, font=face, fill=color, anchor="ma", stroke_width=5, stroke_fill="black")
        y += step
    image.save(path)


def phrases(marks: list, words: int) -> list[list]:
    """Gom từ thành cụm, ngắt khi đủ số từ hoặc giọng ngừng (hết câu)."""
    groups: list[list] = []
    for mark in marks:
        if not groups or len(groups[-1]) >= words or mark[1] - groups[-1][-1][2] > 0.25:
            groups.append([])
        groups[-1].append(mark)
    # Một chữ lẻ bị tách chỉ vì đủ số từ thì nhập vào cụm trước.
    for i in range(len(groups) - 1, 0, -1):
        if len(groups[i]) == 1 and groups[i][0][1] - groups[i - 1][-1][2] <= 0.25:
            groups[i - 1] += groups.pop(i)
    return groups


def karaoke(audio: Path, duration: float, words: int) -> list[tuple[str, int, float, float]]:
    """(cụm chữ, vị trí từ đang đọc, bắt đầu, kết thúc). Rỗng nếu không có mốc từng từ."""
    timing = audio.with_suffix(".words.json")
    marks = json.loads(timing.read_text(encoding="utf-8")) if timing.exists() else []
    out = []
    i = 0
    for group in phrases(marks, words):
        chunk = " ".join(w[0] for w in group)
        before = 0
        for n, word in enumerate(group):
            start = 0.0 if i + n == 0 else word[1]
            end = marks[i + n + 1][1] if i + n + 1 < len(marks) else duration
            out.append((chunk, before, round(start, 3), round(end, 3)))
            before += len(word[0].split())
        i += len(group)
    return out


def highlight_layer(chunk: str, active: int, path: Path, size: int, center: int) -> None:
    """Cụm chữ trắng, từ đang đọc màu vàng."""
    image = Image.new("RGBA", SIZE)
    draw = ImageDraw.Draw(image)
    face = font(size)
    lines = wrap(draw, chunk, face, SIZE[0] - 160)
    y = center - len(lines) * size * 1.4 / 2
    # Mốc giọng đọc có thể gồm nhiều tiếng trong một "từ" nên đếm theo tiếng.
    index = 0
    for line in lines:
        x = SIZE[0] / 2 - draw.textlength(line, font=face) / 2
        for word in line.split():
            draw.text((x, y), word, font=face, fill="#ffe14d" if index == active else "white", stroke_width=5,
                      stroke_fill="black")
            x += draw.textlength(word + " ", font=face)
            index += 1
        y += size * 1.4
    image.save(path)


def captions(voice: str, duration: float, words: int = 5) -> list[tuple[str, float, float]]:
    """Chia lời đọc thành cụm ngắn, thời gian tỉ lệ theo số ký tự."""
    tokens = voice.split()
    chunks = [" ".join(tokens[i:i + words]) for i in range(0, len(tokens), words)]
    if len(chunks) > 1 and len(chunks[-1].split()) == 1:
        chunks[-2:] = [" ".join(chunks[-2:])]
    total = sum(len(c) for c in chunks) or 1
    out, start = [], 0.0
    for chunk in chunks:
        end = start + duration * len(chunk) / total
        out.append((chunk, round(start, 3), round(end, 3)))
        start = end
    return out


def subtitles(voice: str, audio: Path, duration: float, words: int) -> list[tuple[str, float, float]]:
    """Dùng mốc từng từ nếu có, không thì ước lượng theo số ký tự."""
    timing = audio.with_suffix(".words.json")
    marks = json.loads(timing.read_text(encoding="utf-8")) if timing.exists() else []
    if not marks:
        return captions(voice, duration, words)
    groups = phrases(marks, words)
    starts = [0.0] + [g[0][1] for g in groups[1:]]
    return [(" ".join(w[0] for w in g), round(start, 3), round(end, 3))
            for g, start, end in zip(groups, starts, starts[1:] + [duration])]


# Chạy nền theo lịch thì không được bật cửa sổ đen.
QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def ffmpeg(*args) -> None:
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", *map(str, args)], check=True,
                   creationflags=QUIET)


def run_ffmpeg(*args) -> str:
    """Trả về phần ffmpeg in ra stderr (thông tin file, kết quả các bộ dò)."""
    return subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", *map(str, args)], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", creationflags=QUIET).stderr


def duration_of(path: Path) -> float:
    info = run_ffmpeg("-i", path)
    found = re.search(r"Duration: (\d+):(\d+):([\d.]+)", info)
    if not found:
        raise RuntimeError("File giọng đọc hỏng")
    hours, minutes, seconds = found.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def scene_clip(scene: dict, folder: Path, i: int, voice, note: str, media: Path | None = None) -> Path:
    base, audio, part = folder / f"{i}.png", folder / f"{i}.mp3", folder / f"{i}.mov"
    footage = folder / f"{i}.footage"
    voice(scene["voice"], audio)
    length = duration_of(audio) + 0.25
    if media and media.suffix.lower() in (".mp4", ".mov"):
        footage, moving = media, True
    elif media:
        moving = False
        # Đặt cả ảnh sản phẩm lên nền mờ của chính nó, không cắt mất hàng.
        picture = ImageOps.exif_transpose(Image.open(media)).convert("RGB")
        canvas = ImageOps.fit(picture, SIZE).filter(ImageFilter.GaussianBlur(30))
        front = ImageOps.contain(picture, (1000, 1100))
        canvas.paste(front, ((SIZE[0] - front.width) // 2, 860 - front.height // 2))
        canvas.save(base)
    else:
        moving = stock_video(scene.get("image", ""), footage, length)
        if not moving:
            background().save(base)
    layers = [(folder / f"{i}-title.png", 0, length)]
    text_layer(scene["text"], layers[0][0], 72, 330)
    icon = folder / f"{i}-icon.png"
    if not moving and not media and emoji_layer(scene.get("emoji", ""), icon):
        layers.insert(0, (icon, 0, length))
    lit = karaoke(audio, length, 5)
    for n, (chunk, active, start, end) in enumerate(lit):
        layers.append((folder / f"{i}-cap{n}.png", start, end))
        highlight_layer(chunk, active, layers[-1][0], 66, 1350)
    if not lit:
        for n, (chunk, start, end) in enumerate(captions(scene["voice"], length, 5)):
            layers.append((folder / f"{i}-cap{n}.png", start, end))
            text_layer(chunk, layers[-1][0], 62, 1350, "#ffe14d")
    if note:
        layers.append((folder / f"{i}-note.png", 0, length))
        text_layer(note, layers[-1][0], 40, 1600)
    if moving:
        inputs = ["-stream_loop", "-1", "-i", footage, "-i", audio]
        graph = ["[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,eq=brightness=-0.08[v0]"]
    else:
        inputs = ["-loop", "1", "-framerate", "30", "-i", base, "-i", audio]
        zoom = "min(1+0.0007*on,1.2)" if i % 2 == 0 else "max(1.18-0.0007*on,1)"  # xen kẽ phóng vào, thu ra
        graph = [f"[0:v]scale=2160:3840,zoompan=z='{zoom}':d=1:x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':s=1080x1920:fps=30[v0]"]
    for n, (layer, start, end) in enumerate(layers):
        inputs += ["-i", layer]
        # Biểu tượng trượt lên lúc vào cảnh rồi nhấp nhô nhẹ.
        motion = ":y='160*max(0,1-t/0.35)+16*sin(2.5*t)':eval=frame" if layer == icon else ""
        if "-cap" in layer.name and (not lit or lit[int(layer.stem.split("-cap")[1])][1] == 0):  # cụm chữ mới hiện
            motion = f":y='40*max(0,1-(t-{start})/0.12)':eval=frame"
        graph.append(f"[v{n}][{n + 2}:v]overlay=enable='between(t,{start},{end})'{motion}[v{n + 1}]")
    ffmpeg(*inputs, "-filter_complex", ";".join(graph), "-map", f"[v{len(layers)}]", "-map", "1:a", "-af", "apad",
           "-t", f"{length:.3f}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", part)
    return part


def soundtrack(voice: Path, cuts: list[float], out: Path) -> Path:
    """Giọng đọc + tiếng vút ở chỗ chuyển cảnh (SFX=0 để tắt) + nhạc trong assets/music tự nhỏ khi có lời."""
    inputs, graph, mixed = ["-i", voice], [], ["[0:a]"]
    music = sorted((config.ROOT / "assets" / "music").glob("*.mp3"))
    if music:
        inputs += ["-stream_loop", "-1", "-i", random.choice(music)]
        graph += ["[0:a]asplit[say][key]", "[1:a]volume=0.25[bed]",
                  "[bed][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[duck]"]
        mixed = ["[say]", "[duck]"]
    if cuts and config.get("SFX", "1") != "0":
        whoosh = out.with_name("whoosh.wav")
        # Tự tổng hợp từ nhiễu nên không vướng bản quyền.
        ffmpeg("-f", "lavfi", "-i", "anoisesrc=d=0.35:c=pink:r=48000:a=0.5", "-af",
               "highpass=f=400,lowpass=f=3500,afade=t=in:d=0.22:curve=exp,afade=t=out:st=0.22:d=0.13", "-ac", "2", whoosh)
        first = 2 if music else 1
        inputs += ["-i", whoosh]
        graph.append(f"[{first}:a]volume=0.3,asplit={len(cuts)}" + "".join(f"[w{i}]" for i in range(len(cuts))))
        for i, at in enumerate(cuts):
            delay = max(0, round((at - 0.2) * 1000))
            graph.append(f"[w{i}]adelay={delay}|{delay}[s{i}]")
            mixed.append(f"[s{i}]")
    if len(mixed) == 1:
        return voice
    graph.append(f"{''.join(mixed)}amix=inputs={len(mixed)}:duration=first:normalize=0[a]")
    ffmpeg(*inputs, "-filter_complex", ";".join(graph), "-map", "[a]", "-ar", "48000", "-ac", "2", out)
    return out


def join(parts: list[Path], folder: Path) -> Path:
    """Ghép các cảnh, cân âm lượng, trộn nhạc; chỉ giữ video và tranh gốc."""
    playlist = folder / "parts.txt"
    playlist.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    output, joined = folder / "video.mp4", folder / "joined.mov"
    ffmpeg("-f", "concat", "-safe", "0", "-i", playlist, "-c", "copy", joined)
    cuts, clock = [], 0.0
    for part in parts[:-1]:
        clock += duration_of(part)
        cuts.append(clock)
    mix = soundtrack(joined, cuts, folder / "mix.wav")
    ffmpeg("-i", joined, "-i", mix, "-map", "0:v", "-map", "1:a", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000",
           "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", output)
    for leftover in folder.iterdir():
        if leftover != output and leftover.suffix != ".svg" and leftover.name != "thumbnail.jpg" and not re.fullmatch(r"art-\d+\.png", leftover.name):
            leftover.unlink()
    return output


def render(scenes: list[dict], folder: Path, voice=speak, note: str = "") -> Path:
    """`note` hiện ở cảnh cuối (ví dụ thông báo link tiếp thị)."""
    parts = [scene_clip(s, folder, i, voice, note if i == len(scenes) - 1 else "") for i, s in enumerate(scenes)]
    return join(parts, folder)
