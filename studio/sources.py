"""Lấy ảnh truyện từ thư mục, file .cbz/.zip/.pdf hoặc link tải thẳng tới file đó.

Cố ý không cào trang web đọc truyện: chỉ nhận file bạn có, link tải thẳng, hoặc webcomic mở Pepper&Carrot.
"""

import hashlib
import re
import shutil
import zipfile
from pathlib import Path

import httpx

from . import config

PHOTOS = (".jpg", ".jpeg", ".png", ".webp")
MAX_DOWNLOAD = 500 * 1024 * 1024
MAX_UNPACKED = 1024 * 1024 * 1024
MAX_PAGES = 400
# Webcomic của David Revoy, giấy phép CC BY 4.0: được dùng lại kể cả thương mại khi ghi tác giả.
PEPPER = "https://www.peppercarrot.com/0_sources"


def natural(name) -> list:
    """2.png đứng trước 10.png."""
    name = name.name if isinstance(name, Path) else name
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", name.lower())]


def download(url: str, path: Path, client: httpx.Client | None = None) -> None:
    http = client or httpx.Client(timeout=120, follow_redirects=True, headers={"User-Agent": "channel-studio"})
    size = 0
    with http.stream("GET", url) as response, path.open("wb") as handle:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            size += len(chunk)
            if size > MAX_DOWNLOAD:
                raise RuntimeError("File tải về quá 500 MB")
            handle.write(chunk)


def unpack_zip(source: Path, out: Path) -> None:
    with zipfile.ZipFile(source) as archive:
        pages = sorted((i for i in archive.infolist() if not i.is_dir() and Path(i.filename).suffix.lower() in PHOTOS
                        and not i.filename.startswith("__MACOSX")), key=lambda i: natural(i.filename))[:MAX_PAGES]
        if sum(i.file_size for i in pages) > MAX_UNPACKED:
            raise RuntimeError("File nén giải ra quá 1 GB")
        # Tự đặt tên theo số thứ tự, không dùng đường dẫn trong file nén.
        for number, item in enumerate(pages, 1):
            (out / f"{number:04d}{Path(item.filename).suffix.lower()}").write_bytes(archive.read(item))


def render_pdf(source: Path, out: Path) -> None:
    import pypdfium2

    document = pypdfium2.PdfDocument(source)
    try:
        for number in range(min(len(document), MAX_PAGES)):
            page = document[number]
            scale = 1600 / max(page.get_size())
            page.render(scale=scale).to_pil().convert("RGB").save(out / f"{number + 1:04d}.jpg", quality=92)
    finally:
        document.close()


def pepper_episode(media: str) -> int | None:
    found = re.fullmatch(r"pepper:(\d+)", media.strip().lower())
    return int(found.group(1)) if found else None


def pepper_pages(number: int, client: httpx.Client | None = None) -> tuple[list[Path], Path]:
    """Các trang truyện của một tập (bỏ bìa, trang tên và trang ghi công); ưu tiên bản tiếng Việt."""
    index = (client or httpx).get(f"{PEPPER}/episodes-v1.json", timeout=60, follow_redirects=True).raise_for_status().json()
    episode = next((e for e in index if e["name"].startswith(f"ep{number:02d}_")), None)
    if not episode:
        raise RuntimeError(f"Pepper&Carrot không có tập {number}")
    language = "vi" if "vi" in episode["translated_languages"] else "en"
    out = config.data_dir() / "sources" / f"pepper-{number}"
    out.mkdir(parents=True, exist_ok=True)
    numbered = sorted((int(k), v) for k, v in episode["pages"].items() if k.isdigit())
    for page, name in numbered[:MAX_PAGES]:
        path = out / f"{page:04d}.jpg"
        if not path.exists():
            partial = out / "download"
            download(f"{PEPPER}/{episode['name']}/low-res/{language}_{Path(name).name}", partial, client)
            partial.replace(path)
    return sorted(out.glob("*.jpg"), key=natural), out


def pages(media: str, client: httpx.Client | None = None) -> tuple[list[Path], Path | None]:
    """Trả (ảnh theo thứ tự đọc, thư mục tạm cần xóa sau khi dựng)."""
    if pepper_episode(media) is not None:
        return pepper_pages(pepper_episode(media), client)
    if not media.startswith(("http://", "https://")):
        source = Path(media)
        if source.is_dir():
            return sorted((p for p in source.glob("*") if p.suffix.lower() in PHOTOS), key=natural), None
        if not source.is_file():
            raise RuntimeError(f"Không thấy {media}")
    out = config.data_dir() / "sources" / hashlib.sha1(media.encode()).hexdigest()[:12]
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    if media.startswith(("http://", "https://")):
        source = out / "download"
        download(media, source, client)
    with source.open("rb") as handle:
        magic = handle.read(5)
    if magic.startswith(b"%PDF"):
        render_pdf(source, out)
    elif zipfile.is_zipfile(source):
        unpack_zip(source, out)
    else:
        shutil.rmtree(out, ignore_errors=True)
        raise RuntimeError("Chỉ nhận file .cbz, .zip, .pdf hoặc link tải thẳng tới file đó, không nhận trang web đọc truyện")
    found = sorted((p for p in out.glob("*") if p.suffix.lower() in PHOTOS), key=natural)
    return found, out
