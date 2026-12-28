import argparse
import os
import sys

from . import autopilot, config, explainer, llm, notify, pipeline, publish, recap, review, web, youtube_auth


def main() -> None:
    # pythonw (chạy theo lịch) không có màn hình để in.
    sys.stdout = sys.stdout or open(os.devnull, "w", encoding="utf-8")
    sys.stderr = sys.stderr or open(os.devnull, "w", encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    config.load_env()
    parser = argparse.ArgumentParser(prog="studio")
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("make", help="tạo một video")
    make.add_argument("topic", nargs="?", default="")
    make.add_argument("--script", default="", help="dùng kịch bản JSON tự viết")
    make.add_argument("--style", choices=["short", "explainer", "review", "recap"], default="short",
                      help="short: dọc ngắn; explainer: ngang, vẽ minh họa; review: giới thiệu sản phẩm; recap: review phim/anime/manga")
    make.add_argument("--kind", choices=["anime", "manga", "movie"], default="anime", help="loại tác phẩm cho recap")
    make.add_argument("--vertical", action="store_true", help="recap khung dọc")
    make.add_argument("--ltr", action="store_true", help="truyện đọc trái sang phải (manhwa, comic)")
    make.add_argument("--minutes", type=float, default=1, help="độ dài video explainer")
    make.add_argument("--media", default="", help="thư mục; với recap còn nhận .cbz, .zip, .pdf hoặc link tải thẳng")
    make.add_argument("--notes", default="", help="file ghi chú cho recap")
    sub.add_parser("prompt", help="in lời nhắc để dán vào AI bản web").add_argument("topic", nargs="?", default="")
    sub.add_parser("list")
    sub.add_parser("check", help="thử các nguồn AI (tốn một ít hạn mức)")
    sub.add_parser("web", help="trang duyệt video")
    for name in ("approve", "reject"):
        sub.add_parser(name).add_argument("id")
    sub.add_parser("publish", help="đăng video đã duyệt")
    sub.add_parser("auto", help="một nhịp tự vận hành (đặt lịch chạy mỗi giờ)")
    sub.add_parser("status", help="còn thiếu gì để tự chạy không cần canh")
    sub.add_parser("auth-youtube")
    args = parser.parse_args()

    if args.command == "make":
        if args.style == "explainer":
            if not args.topic:
                sys.exit("Cần nêu chủ đề")
            meta = explainer.make(args.topic, minutes=args.minutes)
        elif args.style == "recap":
            if not args.topic:
                sys.exit("Cần tên tác phẩm")
            meta = recap.make(args.topic, args.kind, args.media, args.vertical, args.minutes if args.minutes != 1 else 2,
                              right_to_left=not args.ltr, notes_file=args.notes)
        elif args.style == "review":
            if not args.topic or not args.media:
                sys.exit("Cần tên sản phẩm và --media")
            meta = review.make(args.topic, args.media)
        else:
            meta = pipeline.make(args.topic, args.script)
        print(meta["id"], meta["status"], meta["title"], "\n", pipeline.folder() / meta["id"] / "video.mp4")
    elif args.command == "prompt":
        print(pipeline.prompt(args.topic))
    elif args.command == "check":
        for name, status in llm.check():
            print(f"{name:12} {status}")
    elif args.command == "list":
        for m in pipeline.videos():
            print(m["id"], m["status"], ",".join(m["posted"]) or "-", m["title"])
    elif args.command in ("approve", "reject"):
        pipeline.set_status(args.id, "approved" if args.command == "approve" else "rejected")
    elif args.command == "web":
        web.serve()
    elif args.command == "auth-youtube":
        youtube_auth.run()
    elif args.command == "auto":
        autopilot.run()
    elif args.command == "status":
        for line in status():
            print(line)
    elif args.command == "publish":
        if not publish.configured():
            print("Chưa cấu hình nền tảng nào trong .env")
        print("\n".join(pipeline.publish_approved()))


def status() -> list[str]:
    def mark(ok: bool, text: str) -> str:
        return ("[x] " if ok else "[ ] ") + text

    state = autopilot.state()
    waiting = sum(m["status"] == "review" for m in pipeline.videos())
    lines = [
        mark(bool(config.get("NICHE")), "NICHE: ngách của kênh"),
        mark(notify.enabled(), "Telegram: nhận báo lỗi và duyệt từ điện thoại"),
        mark(bool(publish.configured()), f"Nền tảng đăng: {', '.join(publish.configured()) or 'chưa nối'}"),
        mark(bool(config.get("PEXELS_API_KEY")) or config.get("STYLE") == "explainer", "Hình ảnh: PEXELS_API_KEY hoặc STYLE=explainer"),
        mark(config.get("AUTO_APPROVE") == "1", "AUTO_APPROVE=1: đăng video đạt chuẩn mà không hỏi (tùy bạn)"),
        f"Đang chờ duyệt: {waiting}; lỗi liên tiếp: {state.get('failures', 0)}",
        "Thử nguồn AI: python -m studio check. Nhật ký: data/run.log",
    ]
    return lines


if __name__ == "__main__":
    main()
