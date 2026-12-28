"""Trang duyệt video trên máy của bạn: python -m studio web"""

import hashlib
import json
import secrets
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from . import config, jobs, pipeline, sources

TOKEN = secrets.token_urlsafe(16)  # chặn trang web khác bấm duyệt hộ
UPLOADS = (".cbz", ".zip", ".pdf")

FORM = """<section><h2>Tạo video từ file truyện</h2>
<form id="new">
<p><input type="file" name="file" accept=".cbz,.zip,.pdf" required></p>
<p><input name="title" placeholder="Tên truyện" required size="40"></p>
<p><textarea name="notes" rows="3" placeholder="Nhận xét của bạn (không bắt buộc)"></textarea></p>
<p><label>Độ dài (phút) <input name="minutes" type="number" value="2" min="0.5" max="6" step="0.5"></label>
<label><input type="checkbox" name="vertical"> Khung dọc</label>
<label><input type="checkbox" name="ltr"> Đọc trái sang phải (manhwa, comic)</label></p>
<p><button id="go">Tạo video</button></p></form>
<p id="state"></p></section>
<script>
const form = document.getElementById("new"), state = document.getElementById("state"), go = document.getElementById("go");
let seen = false;
async function poll() {
  let s;
  try { s = await (await fetch("/status")).json(); } catch (e) { setTimeout(poll, 3000); return; }
  go.disabled = s.running;
  if (s.running) { seen = true; state.textContent = s.title + ": " + s.message + "…"; setTimeout(poll, 2000); }
  else if (s.error) { state.textContent = "Lỗi: " + s.error + " (bấm Tạo video lại sẽ làm tiếp từ chỗ dở)"; }
  else if (s.done && seen) { location.reload(); }
}
form.onsubmit = e => {
  e.preventDefault();
  const f = form.file.files[0];
  const q = new URLSearchParams({name: f.name, title: form.title.value, notes: form.notes.value,
    minutes: form.minutes.value, vertical: form.vertical.checked ? 1 : "", ltr: form.ltr.checked ? 1 : ""});
  const x = new XMLHttpRequest();
  x.open("POST", "/create?" + q);
  x.setRequestHeader("X-Token", "TOKEN_HERE");
  x.upload.onprogress = p => state.textContent = "Đang tải lên " + Math.round(100 * p.loaded / p.total) + "%";
  x.onload = () => { if (x.status === 202) { seen = true; poll(); } else { go.disabled = false; state.textContent = "Lỗi: " + decodeURIComponent(x.responseText); } };
  x.onerror = () => { go.disabled = false; state.textContent = "Lỗi: mất kết nối tới máy chủ"; };
  go.disabled = true;
  x.send(f);
};
poll();
</script>"""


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
            'textarea{width:100%}article form{display:inline}button{padding:8px 20px;margin-right:8px}</style>'
            + FORM.replace("TOKEN_HERE", TOKEN) + '<h1>Video</h1>'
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
        if self.path == "/status":
            return self._send(json.dumps(jobs.STATE).encode(), "application/json")
        ident = self.path.removeprefix("/video/")
        if ident in {m["id"] for m in pipeline.videos()}:
            return self._send((pipeline.folder() / ident / "video.mp4").read_bytes(), "video/mp4")
        self.send_error(404)

    def _reply(self, code: int, text: str) -> None:
        body = quote(text).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _refuse(self, code: int, text: str, length: int) -> None:
        # Đọc bỏ phần thân trước, nếu không trình duyệt chỉ thấy đứt kết nối.
        while length > 0 and (chunk := self.rfile.read(min(length, 1 << 20))):
            length -= len(chunk)
        self._reply(code, text)

    def _create(self, query: str) -> None:
        options = {k: v[0] for k, v in parse_qs(query).items()}
        length = int(self.headers.get("Content-Length", 0))
        suffix = Path(options.get("name", "")).suffix.lower()
        title = options.get("title", "").strip()
        if length > sources.MAX_DOWNLOAD:
            self.close_connection = True
            return self._reply(413, "File quá lớn (tối đa 500MB)")
        if self.headers.get("X-Token") != TOKEN:
            return self._refuse(403, "Hãy tải lại trang rồi thử lại", length)
        if suffix not in UPLOADS or not title or length <= 0:
            return self._refuse(400, "Cần tên truyện và file .cbz, .zip hoặc .pdf", length)
        try:
            minutes = min(6.0, max(0.5, float(options.get("minutes", 2))))
        except ValueError:
            return self._refuse(400, "Độ dài không hợp lệ", length)
        if not jobs.claim(title):
            return self._refuse(409, "Đang tạo video khác, chờ xong đã", length)
        started = False
        try:
            folder = config.data_dir() / "uploads"
            folder.mkdir(parents=True, exist_ok=True)
            partial, digest = folder / "incoming.part", hashlib.sha1()
            with partial.open("wb") as handle:
                left = length
                while left > 0:
                    chunk = self.rfile.read(min(left, 1 << 20))
                    if not chunk:
                        raise OSError("Tải lên bị ngắt giữa chừng")
                    digest.update(chunk)
                    handle.write(chunk)
                    left -= len(chunk)
            upload = folder / (digest.hexdigest()[:12] + suffix)
            partial.replace(upload)
            notes, notes_file = options.get("notes", "").strip(), ""
            if notes:
                notes_path = upload.with_suffix(".txt")
                notes_path.write_text(notes, encoding="utf-8")
                notes_file = str(notes_path)
            jobs.start(upload, vertical=bool(options.get("vertical")), minutes=minutes,
                       right_to_left=not options.get("ltr"), notes_file=notes_file)
            started = True
            self._reply(202, "Đã nhận")
        finally:
            if not started:
                jobs.release(error="Không nhận được file")

    def do_POST(self):
        if not self._local():
            return
        url = urlsplit(self.path)
        if url.path == "/create":
            return self._create(url.query)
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
