import argparse
import sys

from . import config, explainer, llm, pipeline, publish, review, web, youtube_auth


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    config.load_env()
    parser = argparse.ArgumentParser(prog="studio")
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("make", help="tạo một video")
    make.add_argument("topic", nargs="?", default="")
    make.add_argument("--script", default="", help="dùng kịch bản JSON tự viết")
    make.add_argument("--style", choices=["short", "explainer", "review"], default="short",
                      help="short: dọc ngắn; explainer: ngang, vẽ minh họa; review: giới thiệu sản phẩm")
    make.add_argument("--minutes", type=float, default=1, help="độ dài video explainer")
    make.add_argument("--media", default="", help="thư mục ảnh/video và notes.txt cho review")
    sub.add_parser("prompt", help="in lời nhắc để dán vào AI bản web").add_argument("topic", nargs="?", default="")
    sub.add_parser("list")
    sub.add_parser("check", help="thử các nguồn AI (tốn một ít hạn mức)")
    sub.add_parser("web", help="trang duyệt video")
    for name in ("approve", "reject"):
        sub.add_parser(name).add_argument("id")
    sub.add_parser("publish", help="đăng video đã duyệt")
    sub.add_parser("run", help="tạo PER_RUN video rồi đăng video đã duyệt")
    sub.add_parser("auth-youtube")
    args = parser.parse_args()

    if args.command == "make":
        if args.style == "explainer":
            if not args.topic:
                sys.exit("Cần nêu chủ đề")
            meta = explainer.make(args.topic, minutes=args.minutes)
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
    else:
        failed = False
        if args.command == "run":
            try:
                pipeline.update_views()
            except Exception as error:  # thiếu lượt xem không chặn việc đăng
                print("Không lấy được lượt xem:", type(error).__name__)
            waiting = sum(m["status"] == "review" for m in pipeline.videos())
            # Chưa duyệt kịp thì không làm thêm, tránh tốn tiền AI cho video tồn đọng.
            for _ in range(max(0, int(config.get("PER_RUN", "1")) - waiting)):
                try:
                    print("Đã tạo:", pipeline.make()["title"])
                except Exception as error:  # vẫn đăng các video đã duyệt
                    print("Tạo video lỗi:", error)
                    failed = True
        if not publish.configured():
            print("Chưa cấu hình nền tảng nào trong .env")
        print("\n".join(pipeline.publish_approved()))
        sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
