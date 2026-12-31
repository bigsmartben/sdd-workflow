"""Local, read-only review UI. Run with uv run python -m tools.review."""

import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from sdd_workflow.file_helper import FileHelper

from .model import GUIDE, ROOT, build

HOST = "127.0.0.1"
PORT = 8765
ASSETS = {
    "review.html": "text/html",
    "role-command.html": "text/html",
    "sdd-init.html": "text/html",
    "sdd-workflow.html": "text/html",
    "tools/review/frame.html": "text/html",
    "tools/review/review.css": "text/css",
    "tools/review/template-render.css": "text/css",
    "tools/review/template-render.js": "text/javascript",
    "tools/review/app.js": "text/javascript",
    "tools/review/boot.js": "text/javascript",
    GUIDE: "text/plain",
}
MERMAID_HASH = "3a93016a73dc82ba890d919f9bbb176f3da9d98341650c0b517f2595cc68fef8"


def mermaid_bundle():
    # Keep the browser offline. Only load the pinned, verified distribution file.
    cache = Path(sys.prefix) / "sdd-review-mermaid-11.6.0.min.js"
    if cache.is_file():
        data = cache.read_bytes()
        if hashlib.sha256(data).hexdigest() == MERMAID_HASH:
            return data
    npm = shutil.which("npm")
    if not npm:
        raise RuntimeError("首次渲染流程图需要 npm。")
    with tempfile.TemporaryDirectory() as folder:
        subprocess.run(
            [
                npm,
                "pack",
                "--ignore-scripts",
                "--prefer-offline",
                "--silent",
                "mermaid@11.6.0",
            ],
            cwd=folder,
            check=True,
            timeout=45,
        )
        with tarfile.open(Path(folder) / "mermaid-11.6.0.tgz") as package:
            data = package.extractfile("package/dist/mermaid.min.js").read()
    if hashlib.sha256(data).hexdigest() != MERMAID_HASH:
        raise ValueError("Mermaid bundle checksum mismatch")
    if sys.prefix != sys.base_prefix:
        cache.write_bytes(data)
    return data


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        port = self.server.server_port
        if self.headers.get("Host") != f"{HOST}:{port}":
            self.send_error(403)
            return
        path = urlsplit(self.path).path.removeprefix("/") or "review.html"
        if path == "ready.svg":
            self.reply(
                200,
                "image/svg+xml",
                b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>',
            )
            return
        if (
            self.headers.get("Sec-Fetch-Site") == "cross-site"
            and self.headers.get("Sec-Fetch-Mode") != "navigate"
        ):
            self.send_error(403)
            return
        try:
            if path == "api/review":
                body = json.dumps(build(self.server.root), ensure_ascii=False).encode()
                mime = "application/json"
            elif path == "mermaid.min.js" and self.server.mermaid:
                body = self.server.mermaid
                mime = "text/javascript"
            elif path in ASSETS:
                with FileHelper(self.server.root) as files:
                    body = files.read_text(path).encode()
                mime = ASSETS[path]
            else:
                self.send_error(404)
                return
        except Exception as exc:
            self.reply(500, "text/plain", f"{type(exc).__name__}: {exc}".encode())
            return
        self.reply(200, mime, body)

    def reply(self, status, mime, body):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; base-uri 'none'; object-src 'none'",
        )
        self.end_headers()
        self.wfile.write(body)


class ReviewServer(ThreadingHTTPServer):
    # On Windows, reusing a live port can send requests to a different service.
    allow_reuse_address = False


def main():
    with ReviewServer((HOST, PORT), Handler) as server:
        server.root = ROOT
        try:
            server.mermaid = mermaid_bundle()
        except (
            OSError,
            RuntimeError,
            ValueError,
            tarfile.TarError,
            subprocess.SubprocessError,
        ) as exc:
            print(f"Mermaid unavailable: {exc}", file=sys.stderr)
            server.mermaid = None
        print(f"http://{HOST}:{PORT}/review.html", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
