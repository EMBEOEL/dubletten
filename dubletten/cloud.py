from __future__ import annotations

import json
import os
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

CONFIG_DIR = os.path.join(
    os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")), "dubletten"
)
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
TOKEN_PATH = os.path.join(CONFIG_DIR, "tokens.json")
REDIRECT_PORT = 53718
REDIRECT_URI = f"http://localhost:{REDIRECT_PORT}"


def load_config() -> dict:
    config = {}
    for key in (
        "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET",
        "PCLOUD_CLIENT_ID", "PCLOUD_CLIENT_SECRET",
    ):
        if os.environ.get(key):
            config[key] = os.environ[key]
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
            config.update(json.load(fh))
    return config


def load_tokens() -> dict:
    if os.path.exists(TOKEN_PATH):
        with open(TOKEN_PATH, "r", encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def save_tokens(tokens: dict) -> None:
    os.makedirs(CONFIG_DIR, exist_ok=True)
    fd = os.open(TOKEN_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(tokens, fh, indent=2)


def _wait_for_code(timeout: float = 300.0) -> str | None:
    result = {"code": None}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            code = query.get("code", [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            message = "Login erfolgreich. Sie können dieses Fenster schließen." if code \
                else "Login fehlgeschlagen. Bitte erneut versuchen."
            self.wfile.write(
                f"<html><body><h2>{message}</h2></body></html>".encode("utf-8")
            )
            if code:
                result["code"] = code

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", REDIRECT_PORT), Handler)
    thread = threading.Thread(target=server.handle_request, daemon=True)
    thread.start()
    thread.join(timeout)
    server.server_close()
    return result["code"]


def open_browser_auth(auth_url: str) -> str | None:
    webbrowser.open(auth_url)
    return _wait_for_code()
