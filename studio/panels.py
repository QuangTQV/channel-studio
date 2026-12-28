"""Tách trang truyện thành từng khung theo đường rãnh trắng hoặc đen (cắt đệ quy ngang rồi dọc).

Khung xếp lệch, tràn viền hay không có rãnh thì giữ nguyên cả mảng, không cắt bừa.
Cách chia này tham khảo ý tưởng XY-cut trong Quinntas/recaper.
"""

from PIL import Image

MIN_SIDE = 0.12  # khung nhỏ hơn tỉ lệ này so với trang coi là mảnh vụn


def _lines(mask: Image.Image, horizontal: bool) -> list[bool]:
    """Hàng (hoặc cột) nào gần như toàn màu rãnh."""
    size = (1, mask.height) if horizontal else (mask.width, 1)
    return [v >= 251 for v in mask.resize(size, Image.BOX).tobytes()]


def _segments(blank: list[bool], gap: int, smallest: int) -> list[tuple[int, int]]:
    """Các đoạn có nội dung, ngăn bởi rãnh rộng ít nhất `gap`."""
    out, start, empty = [], None, 0
    for i, is_blank in enumerate([*blank, *[True] * gap]):
        if not is_blank:
            start = i if start is None else start
            empty = 0
            continue
        empty += 1
        if start is not None and empty == gap:
            end = i - gap + 1
            if end - start >= smallest:
                out.append((start, end))
            start = None
    return out


def _cut(mask: Image.Image, box: tuple, page: tuple, right_to_left: bool, depth: int) -> list[tuple]:
    part = mask.crop(box)
    for horizontal in (True, False):
        length = part.height if horizontal else part.width
        total = page[1] if horizontal else page[0]
        found = _segments(_lines(part, horizontal), max(4, round(page[0] * 0.006)), round(total * MIN_SIDE))
        if not found:
            continue
        if len(found) > 1 and depth < 4:
            if not horizontal and right_to_left:
                found.reverse()
            out = []
            for a, b in found:
                inner = (box[0], box[1] + a, box[2], box[1] + b) if horizontal else (box[0] + a, box[1], box[0] + b, box[3])
                out += _cut(mask, inner, page, right_to_left, depth + 1)
            return out
        a, b = found[0]
        if b - a < length:  # chỉ xén lề
            box = (box[0], box[1] + a, box[2], box[1] + b) if horizontal else (box[0] + a, box[1], box[0] + b, box[3])
            part = mask.crop(box)
    return [box]


def split(picture: Image.Image, right_to_left: bool = True) -> list[Image.Image]:
    """Các khung theo thứ tự đọc (manga: phải sang trái)."""
    gray = picture.convert("L")
    masks = (gray.point(lambda v: 255 if v > 232 else 0), gray.point(lambda v: 255 if v < 22 else 0))
    page = picture.size
    results = [_cut(mask, (0, 0, *page), page, right_to_left, 0) for mask in masks]
    boxes = max(results, key=len)
    return [picture.crop(box) for box in boxes]
