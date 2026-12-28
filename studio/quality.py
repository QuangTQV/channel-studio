"""Chốt chất lượng: chấm kịch bản trước khi dựng, kiểm tra file sau khi dựng."""

import difflib
import json
import logging
import re
from pathlib import Path

from . import config, llm, video

log = logging.getLogger("studio.quality")

CRITIC = """Bạn là biên tập viên khó tính của một kênh video. Chấm kịch bản theo: 2 giây đầu có khiến người xem dừng lại,
thông tin cụ thể và hữu ích, mạch kể, tiếng Việt tự nhiên, không lặp ý, lời hứa ở tiêu đề được trả lời trong video.
"risks" chỉ gồm lỗi NGHIÊM TRỌNG đủ để không được đăng: khẳng định sai hoặc bịa (số liệu, sự kiện, lời người thật),
lời khuyên y tế, tiền bạc, pháp lý có thể làm người xem thiệt hại, bôi nhọ người hay tổ chức có thật.
Ví dụ giả định đã nói rõ, cách diễn đạt nên chặt hơn hay gợi ý bổ sung thì ghi vào "problems", không phải "risks".
Không có lỗi nghiêm trọng thì "risks" là [].
Chỉ trả về JSON: {"score": 1-10, "problems": ["cách sửa cụ thể"], "risks": ["..."]}"""


def critique(data: dict) -> dict | None:
    """None nếu không chấm được; khi đó video không được tự duyệt."""
    lines = "\n".join(f"- {s['voice']}" for s in data["scenes"])
    result = llm.complete(CRITIC, f"Tiêu đề: {data['title']}\nLời đọc:\n{lines}")
    if not result:
        return None
    try:
        found = json.loads(re.search(r"\{.*\}", result[0], re.S).group())
        return {"score": float(found["score"]), "problems": [str(p) for p in found.get("problems", [])][:6],
                "risks": [str(r) for r in found.get("risks", [])][:6]}
    except (AttributeError, ValueError, KeyError, TypeError):
        return None


def min_score() -> float:
    return float(config.get("MIN_SCORE", "7"))


def improve(write) -> tuple[dict, dict | None]:
    """`write(góp ý)` trả về kịch bản. Điểm thấp thì viết lại một lần và giữ bản điểm cao hơn."""
    data = write("")
    verdict = critique(data)
    if verdict and verdict["score"] < min_score():
        log.info("Kịch bản %.0f điểm, viết lại", verdict["score"])
        try:
            second = write("Bản trước bị chê, hãy viết lại và sửa: " + "; ".join(verdict["problems"] + verdict["risks"]))
            judged = critique(second)
            if judged and judged["score"] > verdict["score"]:
                data, verdict = second, judged
        except (RuntimeError, ValueError, AttributeError) as error:
            log.warning("Viết lại thất bại: %s", error)
    return data, verdict


def too_similar(title: str, previous: list[str]) -> str:
    for other in previous:
        if difflib.SequenceMatcher(None, title.lower(), other.lower()).ratio() > 0.75:
            return other
    return ""


def inspect(path: Path, shortest: float = 15) -> list[str]:
    """Lỗi kỹ thuật nhìn thấy được bằng ffmpeg: quá ngắn/dài, mất tiếng, câm lâu, đen màn hình."""
    info = video.run_ffmpeg("-i", path, "-vf", "blackdetect=d=1.5:pix_th=0.04",
                            "-af", "volumedetect,silencedetect=n=-45dB:d=3.5", "-f", "null", "-")
    problems = []
    length = video.duration_of(path)
    if not shortest <= length <= 900:
        problems.append(f"độ dài {length:.0f} giây bất thường")
    loud = re.search(r"mean_volume: (-?[\d.]+) dB", info)
    if not loud or float(loud.group(1)) < -35:
        problems.append("tiếng quá nhỏ hoặc không có")
    if "silence_start" in info:
        problems.append("có đoạn câm trên 3 giây")
    if "black_start" in info:
        problems.append("có đoạn đen màn hình")
    return problems


def verdict_of(data: dict, judged: dict | None, path: Path, previous: list[str], shortest: float = 15) -> dict:
    """Tổng hợp. `passed` chỉ đúng khi mọi chốt đều ổn."""
    problems = inspect(path, shortest)
    twin = too_similar(data["title"], previous)
    if twin:
        problems.append(f"trùng ý với video cũ: {twin}")
    if not judged:
        problems.append("không chấm được kịch bản")
    elif judged["score"] < min_score():
        problems.append(f"kịch bản chỉ {judged['score']:.0f}/10")
    risks = judged["risks"] if judged else []
    return {"score": judged["score"] if judged else None, "problems": problems, "risks": risks,
            "passed": not problems and not risks}
