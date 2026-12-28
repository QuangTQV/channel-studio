"""Video giải thích khung ngang 16:9 kiểu vẽ phẳng: AI viết lời và vẽ SVG ba lớp, mã dựng chuyển động."""

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from PIL import Image

from . import config, images, llm, pipeline, video

SIZE = (1920, 1080)
NS = "http://www.w3.org/2000/svg"
LAYERS = ("bg", "mid", "front")

SCRIPT = """Bạn là biên kịch video giải thích bằng tiếng Việt, kể chuyện cuốn hút.
Chỉ trả về JSON: {"title": "...", "description": "...", "hashtags": ["..."], "style": "bảng màu 5-6 mã hex và phong cách chung",
"scenes": [{"heading": "tối đa 6 từ", "voice": "lời đọc 2-3 câu", "visual": "mô tả cụ thể tranh: bối cảnh, vật thể giữa, nhân vật/vật chính phía trước"}]}
Mở đầu bằng một câu hỏi hoặc nghịch lý, các cảnh nối nhau thành câu chuyện, kết bằng điều đáng nhớ.
Chỉ nêu sự kiện bạn chắc chắn; không bịa số liệu hay lời nói của người thật."""

ART = """Bạn là họa sĩ vẽ vector phẳng cho video giải thích: hình khối rõ, có chiều sâu, đổ bóng bằng mảng màu, nhiều chi tiết.
Chỉ trả về một SVG viewBox="0 0 1920 1080" gồm <defs> (nếu cần) và đúng ba nhóm <g id="bg">, <g id="mid">, <g id="front">.
bg: bầu trời/nền phủ kín khung. mid: công trình, địa hình, đám đông ở xa. front: một hoặc hai nhân vật/vật chính thật lớn và kỹ.
Người có đầu, tóc, mắt, mũi, miệng, thân, tay chân và trang phục đúng thời đại. Chừa trống 180px dưới đáy cho phụ đề.
Không dùng <text>, <image>, <script>, <style> hay liên kết ngoài."""


def parse_script(text: str) -> dict:
    data = json.loads(re.search(r"\{.*\}", text, re.S).group())
    scenes = [{k: str(s[k]).strip() for k in ("heading", "voice", "visual")} for s in data["scenes"]]
    if not data.get("title") or not scenes:
        raise ValueError("Kịch bản thiếu tiêu đề hoặc cảnh")
    return {"title": str(data["title"])[:95], "description": str(data.get("description", "")),
            "hashtags": [str(h).lstrip("#") for h in data.get("hashtags", [])][:8],
            "style": str(data.get("style", "")), "scenes": scenes}


def split_layers(text: str) -> dict[str, str]:
    """Tách SVG thành từng lớp; bỏ mọi thứ có thể đọc file ngoài hoặc chạy mã."""
    found = re.search(r"<svg.*</svg>", text, re.S)
    if not found:
        raise ValueError("Không có SVG")
    root = ET.fromstring(found.group())
    for parent in root.iter():
        for child in list(parent):
            if child.tag.split("}")[-1] in ("image", "script", "style", "foreignObject", "text"):
                parent.remove(child)
        for key in [k for k in parent.attrib if k.split("}")[-1] == "href" and not parent.attrib[k].startswith("#")]:
            del parent.attrib[key]
    ET.register_namespace("", NS)
    defs = "".join(ET.tostring(d, encoding="unicode") for d in root.iter(f"{{{NS}}}defs"))
    out = {}
    for name in LAYERS:
        group = next((g for g in root.iter(f"{{{NS}}}g") if g.get("id") == name), None)
        if group is not None:
            out[name] = (f'<svg xmlns="{NS}" width="1920" height="1080" viewBox="0 0 1920 1080">{defs}'
                         f'{ET.tostring(group, encoding="unicode")}</svg>')
    if "bg" not in out:
        raise ValueError("SVG thiếu lớp nền")
    return out


def draw(scene: dict, style: str) -> dict[str, str]:
    error = None
    for _ in range(2):
        result = llm.complete(ART, f"Phong cách chung: {style}\nCảnh: {scene['heading']}. {scene['visual']}")
        if not result:
            raise RuntimeError("Chưa gọi được AI để vẽ")
        try:
            return split_layers(result[0])
        except (ValueError, ET.ParseError) as problem:
            error = problem
    raise RuntimeError(f"Vẽ cảnh thất bại: {error}")


def rasterize(svg: str | Path, path: Path) -> None:
    if isinstance(svg, Path):  # ảnh AI đã là PNG
        path.write_bytes(svg.read_bytes())
        return
    import resvg_py

    path.write_bytes(bytes(resvg_py.svg_to_bytes(svg_string=svg)))


def clip(scene: dict, art: dict, folder: Path, i: int, voice) -> Path:
    audio, part = folder / f"{i}.mp3", folder / f"{i}.mov"
    voice(scene["voice"], audio)
    length = video.duration_of(audio) + 0.5
    for name, svg in art.items():
        rasterize(svg, folder / f"{i}-{name}.png")

    def text(name: str, content: str, size: int, center: int) -> Path:
        path = folder / f"{i}-{name}.png"
        video.text_layer(content, path, size, center, canvas=SIZE)
        return path

    # (ảnh, vị trí theo thời gian, hiện từ, đến)
    layers = []
    if "mid" in art:
        layers.append((folder / f"{i}-mid.png", "x='-14*t/3':y='140*pow(max(0,1-t/0.8),3)'", 0, length))
    if "front" in art:
        layers.append((folder / f"{i}-front.png", "x='900*pow(max(0,1-t/0.9),3)':y='6*sin(2*t)'", 0.2, length))
    words = []
    words.append((text("head", scene["heading"], 68, 100), "x=0:y=0", 0.4, min(length, 4)))
    for n, (chunk, start, end) in enumerate(video.subtitles(scene["voice"], audio, length - 0.3, 9)):
        words.append((text(f"cap{n}", chunk, 48, 990), "x=0:y=0", start, end))
    inputs = ["-loop", "1", "-framerate", "30", "-i", folder / f"{i}-bg.png", "-i", audio]
    graph = ["[0:v]scale=3840:2160,zoompan=z='min(1+0.0004*on,1.15)':d=1:x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':s=1920x1080:fps=30[v0]"]
    def stack(items, first: int, label: str) -> str:
        for n, (path, position, start, end) in enumerate(items):
            inputs.extend(["-loop", "1", "-framerate", "30", "-i", path])
            graph.append(f"[{label}][{first + n}:v]overlay={position}:eval=frame:enable='between(t,{start},{end})'[s{first + n}]")
            label = f"s{first + n}"
        return label

    last = stack(layers, 2, "v0")
    if length > 7:
        graph.append(f"[{last}]split[wide][near];[near]crop=1536:864:192:60,scale=1920:1080[zoomed];"
                     f"[wide][zoomed]overlay=0:0:enable='gte(t,{length / 2:.2f})'[cut]")
        last = "cut"
    last = stack(words, 2 + len(layers), last)
    graph.append(f"[{last}]fade=in:d=0.3,fade=out:st={length - 0.3:.3f}:d=0.3[out]")
    video.ffmpeg(*inputs, "-filter_complex", ";".join(graph), "-map", "[out]", "-map", "1:a", "-af", "apad",
                 "-t", f"{length:.3f}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", "-ar", "48000",
                 "-ac", "2", part)
    return part


def thumbnail(title: str, folder: Path) -> None:
    """Ảnh bìa 1280x720 từ tranh cảnh đầu và tiêu đề."""
    image = Image.open(folder / "cover-bg.png").convert("RGBA")
    for name in ("cover-mid.png", "cover-front.png"):
        if (folder / name).exists():
            image.alpha_composite(Image.open(folder / name).convert("RGBA"))
    video.text_layer(title, folder / "cover-text.png", 130, 250, "#ffe14d", canvas=SIZE)
    image.alpha_composite(Image.open(folder / "cover-text.png"))
    image.convert("RGB").resize((1280, 720)).save(folder / "thumbnail.jpg", quality=88)
    for temporary in folder.glob("cover-*.png"):
        temporary.unlink()


def make(topic: str, voice=video.speak, minutes: float = 1) -> dict:
    """Làm trong data/drafts; lỗi giữa chừng thì chạy lại cùng chủ đề sẽ dùng tiếp kịch bản, tranh và tiếng đã có."""
    scenes = max(4, min(40, round(minutes * 5)))
    folder = config.data_dir() / "drafts" / hashlib.sha1(f"{topic}|{scenes}".encode()).hexdigest()[:12]
    folder.mkdir(parents=True, exist_ok=True)
    plan = folder / "script.json"
    if plan.exists():
        data = json.loads(plan.read_text(encoding="utf-8"))
    else:
        structure = " Chia thành các chương rõ ràng, mỗi chương kết bằng một câu kéo sang chương sau." if scenes > 10 else ""
        result = llm.complete(SCRIPT, f"Chủ đề: {topic}\nĐộ dài: đúng {scenes} cảnh.{structure}")
        if not result:
            raise RuntimeError("Chưa gọi được AI viết kịch bản")
        data = parse_script(result[0])
        plan.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def art_of(numbered) -> dict[str, str]:
        i, scene = numbered
        saved = {name: folder / f"art-{i}-{name}.svg" for name in LAYERS}
        if saved["bg"].exists():
            return {name: path.read_text(encoding="utf-8") for name, path in saved.items() if path.exists()}
        art = draw(scene, data["style"])
        for name in sorted(art, key=lambda n: n == "bg"):  # ghi nền sau cùng: có nền nghĩa là đủ lớp
            saved[name].write_text(art[name], encoding="utf-8")
        return art

    def picture_of(numbered) -> dict[str, Path]:
        i, scene = numbered
        path = folder / f"art-{i}.png"
        if not path.exists():
            partial = folder / f"partial-art-{i}.png"
            images.generate(f"{scene['visual']}. Phong cách: {data['style']}. Không có chữ, không logo, "
                            "chừa trống mép dưới.", partial)
            partial.replace(path)
        return {"bg": path}

    if images.enabled():
        arts = [picture_of(n) for n in enumerate(data["scenes"])]  # lần lượt, tránh vượt giới hạn gói miễn phí
    else:
        with ThreadPoolExecutor(3) as pool:
            arts = list(pool.map(art_of, enumerate(data["scenes"])))

    def cached_voice(text: str, path: Path) -> None:
        if not path.exists():
            partial = path.with_name("partial-" + path.name)
            voice(text, partial)
            timing = partial.with_suffix(".words.json")
            if timing.exists():
                timing.replace(path.with_suffix(".words.json"))
            partial.replace(path)

    for name, svg in arts[0].items():
        rasterize(svg, folder / f"cover-{name}.png")
    thumbnail(data["title"], folder)
    parts = [clip(s, a, folder, i, cached_voice) for i, (s, a) in enumerate(zip(data["scenes"], arts))]
    video.join(parts, folder)
    plan.unlink(missing_ok=True)
    ident = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder.rename(pipeline.folder() / ident)
    meta = {"id": ident, "topic": topic, "style_name": "explainer", **data, "posted": {}, "errors": {}, "status": "review"}
    pipeline.save(meta)
    return meta
