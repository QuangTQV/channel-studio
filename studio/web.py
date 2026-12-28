"""Trang duyệt video trên máy của bạn: python -m studio web"""

import secrets
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from . import pipeline

TOKEN = secrets.token_urlsafe(16)  # chặn trang web khác bấm duyệt hộ


def page() -> str:
    cards = []
    for m in reversed(pipeline.videos()):
        buttons = "".join(
            f'<form method="post"><input type="hidden" name="token" value="{TOKEN}"><input type="hidden" name="id" value="{m["id"]}">'
            f'<button name="status" value="{value}">{label}</button></form>'
            for value, label in (("approved", "Duyệt"), ("rejected", "Bỏ"))) if m["status"] == "review" else ""
        scenes = "".join(f"<li>{escape(s['voice'])}</li>" for s in m["scenes"])
        cards.append(
            f'<article class="{m.get("style_name", "short")}"><video src="/video/{m["id"]}" controls preload="metadata"></video><div><h2>{escape(m["title"])}</h2>'
            f'<p>{m["status"]} · đã đăng: {", ".join(m["posted"]) or "chưa"} · lượt xem: {m.get("views", "-")}</p>{buttons}'
            f'<ol>{scenes}</ol><textarea readonly rows="6">{escape(pipeline.caption(m))}</textarea></div></article>')
    return ('<!doctype html><meta charset="utf-8"><title>Channel Studio</title><style>body{font:15px system-ui;max-width:900px;margin:auto;padding:16px}'
            'article{display:flex;gap:16px;border-bottom:1px solid #ccc;padding:16px 0}video{width:240px;height:427px;background:#000}.explainer{flex-direction:column}.explainer video{width:100%;height:auto}'
            'textarea{width:100%}form{display:inline}button{padding:8px 20px;margin-right:8px}</style><h1>Video</h1>'
            + ("".join(cards) or "<p>Chưa có video.</p>"))


class Handler(BaseHTTPRequestHandler):
    def _local(self) -> bool:
        # Chặn DNS rebinding: chỉ nhận yêu cầu gửi tới địa chỉ máy này.
        ok = self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")
        if not ok:
            self.send_error(403)
        return ok

    def _send(self, body: bytes, kind: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self._local():
            return
        if self.path == "/":
            return self._send(page().encode(), "text/html; charset=utf-8")
        ident = self.path.removeprefix("/video/")
        if ident in {m["id"] for m in pipeline.videos()}:
            return self._send((pipeline.folder() / ident / "video.mp4").read_bytes(), "video/mp4")
        self.send_error(404)

    def do_POST(self):
        if not self._local():
            return
        form = parse_qs(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 2000)).decode())
        ident, status = form.get("id", [""])[0], form.get("status", [""])[0]
        if form.get("token") != [TOKEN] or status not in ("approved", "rejected"):
            return self.send_error(403)
        if ident not in {m["id"] for m in pipeline.videos()}:
            return self.send_error(404)
        pipeline.set_status(ident, status)
        self.send_response(303)
        self.send_header("Location", "/")
        self.end_headers()

    def log_message(self, *args):
        pass


def serve(port: int = 8765) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Mở http://127.0.0.1:{port}  (Ctrl+C để dừng)")
    server.serve_forever()
