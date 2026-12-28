"""Lấy YOUTUBE_REFRESH_TOKEN một lần (OAuth client loại "Desktop app")."""

import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from . import config


def run() -> None:
    state, result = secrets.token_urlsafe(16), {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            query = parse_qs(urlparse(self.path).query)
            if query.get("state") == [state] and "code" in query:
                result["code"] = query["code"][0]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK. Quay lai cua so lenh.")

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    redirect = f"http://127.0.0.1:{server.server_port}"
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
        "client_id": config.get("YOUTUBE_CLIENT_ID"), "redirect_uri": redirect, "response_type": "code", "state": state,
        "scope": "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly", "access_type": "offline", "prompt": "consent"})
    print("Mở trình duyệt để cấp quyền:\n", url)
    webbrowser.open(url)
    while "code" not in result:
        server.handle_request()
    response = httpx.post("https://oauth2.googleapis.com/token", data={
        "client_id": config.get("YOUTUBE_CLIENT_ID"), "client_secret": config.get("YOUTUBE_CLIENT_SECRET"),
        "code": result["code"], "redirect_uri": redirect, "grant_type": "authorization_code"})
    response.raise_for_status()
    print("Thêm vào .env:\nYOUTUBE_REFRESH_TOKEN=" + response.json()["refresh_token"])
