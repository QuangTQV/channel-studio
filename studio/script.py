"""Viết kịch bản video ngắn."""

import json
import re

from . import config, llm

SYSTEM = """Bạn viết kịch bản video dọc 30-60 giây bằng tiếng Việt.
Chỉ trả về JSON: {"title": "dưới 90 ký tự", "description": "2-3 câu", "hashtags": ["..."], "scenes": [{"text": "chữ trên màn hình, tối đa 8 từ", "voice": "lời đọc 1-2 câu, tối đa 25 từ", "image": "2-3 từ tiếng Anh tả cảnh quay", "emoji": "1 emoji đúng nội dung cảnh"}], "product": "tên sản phẩm đã chọn hoặc rỗng"}
5-7 cảnh, tổng lời đọc không quá 140 từ, mỗi video chỉ một ý chính. Cảnh đầu phải gây tò mò trong 2 giây. Cảnh cuối mời người xem theo dõi hoặc bình luận.
Chỉ chọn sản phẩm khi thật sự liên quan; không bịa công dụng, giá hay trải nghiệm dùng thử. Mỗi video có một ví dụ hoặc góc nhìn cụ thể, không chung chung.
Không bịa số liệu, không hứa lợi nhuận, không khuyên về y tế hay đầu tư cụ thể, không dùng nội dung có bản quyền."""


def parse(text: str) -> dict:
    found = re.search(r"\{.*\}", text, re.S)
    if not found:
        raise ValueError("Model không trả về JSON")
    data = json.loads(found.group())
    scenes = [{"text": str(s["text"]).strip(), "voice": str(s["voice"]).strip(), "image": str(s.get("image", "")).strip(),
               "emoji": str(s.get("emoji", "")).strip()[:8]}
              for s in data["scenes"]]
    if not data.get("title") or not 1 <= len(scenes) <= 12 or not all(s["text"] and s["voice"] for s in scenes):
        raise ValueError("Kịch bản thiếu tiêu đề hoặc cảnh")
    return {"title": str(data["title"]).strip()[:95], "description": str(data.get("description", "")).strip(),
            "hashtags": [str(h).lstrip("#").replace(" ", "") for h in data.get("hashtags", [])][:8], "scenes": scenes,
            "product": str(data.get("product") or "").strip()}


def request(topic: str, previous: list[str], best: list[str] = (), products: list[str] = ()) -> str:
    return (f"Chủ đề kênh: {config.get('NICHE', 'kiến thức đời sống')}\nVideo này: {topic or 'tự chọn một ý mới'}\n"
            f"Đã làm, không lặp lại: {'; '.join(previous[-30:])}\n"
            f"Video nhiều lượt xem nhất (học cách chọn góc nhìn, không chép lại): {'; '.join(best) or 'chưa có'}\n"
            f"Sản phẩm có thể gợi ý: {'; '.join(products) or 'không có'}")


def write(topic: str, previous: list[str], best: list[str] = (), products: list[str] = (), advice: str = "") -> dict:
    result = llm.complete(SYSTEM, f"{request(topic, previous, best, products)}\n{advice}")
    if not result:
        raise RuntimeError("Chưa gọi được AI. Đặt ANTHROPIC_API_KEY hoặc LOCAL_BASE_URL + LOCAL_MODEL, hoặc dùng --script file.json")
    return parse(result[0])
