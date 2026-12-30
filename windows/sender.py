"""WiCam sender for Windows, macOS and Linux: share this computer's webcam.

Speaks the same protocol as the Android app, so WiCam receivers and browsers can connect.
Video only (no microphone).
"""
from __future__ import annotations

import hmac
import ipaddress
import json
import platform
import secrets
import socket
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional

PORT = 8765
DISCOVERY_PORT = 8766
PIN_TTL = 600

PAIR_PAGE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>WiCam</title><body style="background:#0b0f14;color:#f2f5f8;font:18px sans-serif;text-align:center;padding:40px">
<h1>WiCam</h1><p>Nhập PIN trên máy đang phát</p>
<input id="p" inputmode="numeric" maxlength="6" style="font-size:32px;width:7em;text-align:center">
<p><button onclick="go()" style="font-size:20px;padding:10px 24px">Xem hình</button></p><p id="m"></p>
<script>async function go(){var r=await fetch('/pair?code='+encodeURIComponent(p.value));
if(r.ok){location=(await r.json()).browser_url}else{m.textContent='PIN sai, hết hạn hoặc đang tạm khóa.'}}</script>"""


class SenderState:
    def __init__(self) -> None:
        self.token = secrets.token_hex(12)
        self.lock = threading.Lock()
        self.frame_ready = threading.Condition()
        self.jpeg: Optional[bytes] = None
        self.sequence = 0
        self.running = True
        self.attempts = 0
        self.locked_until = 0.0
        self.new_pin()

    def new_pin(self) -> None:
        self.pin = f"{secrets.randbelow(1_000_000):06d}"
        self.pin_expires = time.monotonic() + PIN_TTL

    def consume(self, code: str) -> bool:
        with self.lock:
            now = time.monotonic()
            if now > self.pin_expires:
                self.new_pin()
                return False
            if now < self.locked_until:
                return False
            if not hmac.compare_digest(self.pin.encode(), code.encode()):
                self.attempts += 1
                if self.attempts >= 5:
                    self.attempts, self.locked_until = 0, now + 30
                return False
            self.attempts = 0
            self.new_pin()  # one-time PIN
            return True

    def publish(self, jpeg: bytes) -> None:
        with self.frame_ready:
            self.jpeg = jpeg
            self.sequence += 1
            self.frame_ready.notify_all()


def safe_host(header: str) -> bool:
    """Accept only IP literals or localhost, which blocks DNS-rebinding pages."""
    try:
        name = urllib.parse.urlsplit(f"http://{header}").hostname or ""
        if name != "localhost":
            ipaddress.ip_address(name)
        return True
    except ValueError:
        return False


def make_server(state: SenderState, port: int = PORT, host: str = "0.0.0.0") -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def log_message(self, *_args: object) -> None:
            pass  # never log URLs: they carry tokens

        def reply(self, status: int, content_type: str = "text/plain", body: bytes = b"") -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            url = urllib.parse.urlsplit(self.path)
            query = urllib.parse.parse_qs(url.query)
            header = self.headers.get("Host", "")
            token = query.get("token", [""])[0]
            if not safe_host(header):
                self.reply(403)
            elif url.path == "/health":
                self.reply(200, "application/json", json.dumps({"app": "WiCam", "ready": True}).encode())
            elif url.path == "/pair":
                if not state.consume(query.get("code", [""])[0]):
                    self.reply(403)
                    return
                base = f"http://{header}"
                self.reply(200, "application/json", json.dumps({
                    "app": "WiCam", "paired": True, "device": platform.node(),
                    "video_url": f"{base}/video?token={state.token}",
                    "audio_url": f"{base}/audio?token={state.token}",
                    "browser_url": f"{base}/?token={state.token}",
                }).encode())
            elif url.path == "/" and not token:
                self.reply(200, "text/html; charset=utf-8", PAIR_PAGE.encode())
            elif not hmac.compare_digest(token.encode(), state.token.encode()):
                self.reply(401)
            elif url.path == "/":
                page = ('<!doctype html><meta name="viewport" content="width=device-width">'
                        '<body style="margin:0;background:#000">'
                        f'<img src="/video?token={state.token}" style="width:100%;height:100vh;object-fit:contain">')
                self.reply(200, "text/html; charset=utf-8", page.encode())
            elif url.path == "/snapshot.jpg" and state.jpeg:
                self.reply(200, "image/jpeg", state.jpeg)
            elif url.path == "/audio":
                self.reply(409)
            elif url.path == "/video":
                self.stream()
            else:
                self.reply(404)

        def stream(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            seen = -1
            try:
                while state.running:
                    with state.frame_ready:
                        state.frame_ready.wait_for(lambda: state.sequence != seen or not state.running, 1.0)
                        jpeg, current = state.jpeg, state.sequence
                    if jpeg is None or current == seen:
                        continue
                    seen = current
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(jpeg))
                    self.wfile.write(jpeg + b"\r\n")
            except OSError:
                pass  # viewer left

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server


def local_ip() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(("192.0.2.1", 9))  # no packet is sent for UDP connect
            return sock.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def discovery(state: SenderState) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("", DISCOVERY_PORT))
        except OSError:
            return
        sock.settimeout(1.0)
        while state.running:
            try:
                data, address = sock.recvfrom(256)
                if data.strip() == b"WICAM_DISCOVER_V1":
                    ip = local_ip()
                    sock.sendto(json.dumps({
                        "app": "WiCam", "name": f"WiCam · {platform.node()}", "ip": ip,
                        "port": PORT, "base_url": f"http://{ip}:{PORT}", "pairing_required": True,
                    }).encode(), address)
            except OSError:
                continue


def capture(state: SenderState, camera: int) -> str:
    """Publish frames until stopped. Returns an error message, or an empty string."""
    import cv2
    device = cv2.VideoCapture(camera, cv2.CAP_DSHOW) if sys.platform == "win32" else cv2.VideoCapture(camera)
    try:
        if not device.isOpened():
            return f"Không mở được camera {camera}. Kiểm tra quyền camera hoặc chọn số khác."
        device.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        device.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        failures = 0
        while state.running:
            started = time.monotonic()
            ok, frame = device.read()
            if ok:
                failures = 0
                ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                if ok:
                    state.publish(encoded.tobytes())
            else:
                failures += 1
                if failures > 50:
                    return "Camera ngừng trả hình."
                time.sleep(0.05)
            time.sleep(max(0.0, 1 / 24 - (time.monotonic() - started)))
        return ""
    finally:
        device.release()


def main() -> None:
    camera = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 0
    state = SenderState()
    try:
        server = make_server(state)
    except OSError as error:
        raise SystemExit(f"Cổng {PORT} đang bận ({error}). Đóng phiên WiCam khác rồi thử lại.")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=discovery, args=(state,), daemon=True).start()

    def show() -> None:
        print(f"Địa chỉ: http://{local_ip()}:{PORT}   PIN: {state.pin}", flush=True)

    def watch() -> None:
        pin = ""
        while state.running:
            if time.monotonic() > state.pin_expires:
                state.new_pin()
            if state.pin != pin:
                pin = state.pin
                show()
            time.sleep(1)

    print("WiCam đang gửi camera. Nhấn Ctrl+C để dừng.")
    threading.Thread(target=watch, daemon=True).start()
    try:
        error = capture(state, camera)  # main thread: macOS camera permission needs it
        if error:
            print(error)
    except KeyboardInterrupt:
        pass
    finally:
        state.running = False
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
