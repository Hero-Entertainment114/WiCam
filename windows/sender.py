"""WiCam sender for Windows, macOS and Linux.

Speaks the authenticated WiCam protocol. Video and microphone use TLS, nonce-bound
visual challenges, and one-time pairing PINs.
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
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional

import net
from security_challenge import build_session_challenge

PORT = 8765
DISCOVERY_PORT = 8766
PIN_TTL = 600

PAIR_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>WiCam · Secure pairing</title>
<style>
:root{color-scheme:dark;--bg:#080d14;--card:#111b28;--line:#26364a;--text:#edf4fb;--muted:#9aacc0;--accent:#69e3bf}
*{box-sizing:border-box}body{margin:0;min-height:100vh;padding:28px 16px;background:radial-gradient(ellipse at 50% -20%,#1c3444 0,transparent 55%),var(--bg);color:var(--text);font:16px system-ui,sans-serif}
main{width:min(100%,520px);margin:5vh auto;background:var(--card);border:1px solid var(--line);border-radius:22px;padding:28px;box-shadow:0 22px 80px #0008}
.brand{font-size:30px;font-weight:800;letter-spacing:-1px;color:var(--accent)}.eyebrow{color:var(--muted);font-size:12px;font-weight:700;letter-spacing:1.4px;text-transform:uppercase}
h1{font-size:22px;margin:8px 0}p{color:var(--muted);line-height:1.55}label{display:block;margin:22px 0 7px;font-size:13px;font-weight:700}
input{width:100%;border:1px solid var(--line);background:#0b121c;color:var(--text);border-radius:12px;padding:14px;font:700 24px ui-monospace,monospace;letter-spacing:5px;text-align:center}
.code{margin:18px 0;padding:24px 12px;border:1px solid var(--line);background:#0a131e;border-radius:16px;text-align:center;font:800 28px ui-monospace,monospace;letter-spacing:2px}
button{width:100%;border:0;border-radius:12px;padding:14px 16px;margin-top:9px;font-weight:750;font-size:15px;cursor:pointer;background:#24364a;color:var(--text)}button.primary{background:var(--accent);color:#06130f}button:disabled{opacity:.45;cursor:not-allowed}#step{font-size:12px;font-weight:800;letter-spacing:1px;color:var(--accent)}#message{min-height:26px;margin-top:16px;font-size:13px}
</style><body><main><div class="brand">WiCam</div><div class="eyebrow">Secure device pairing</div><h1>Connect to this camera</h1>
<p>Enter the six-digit PIN shown on the sending device. Then compare each candidate code with the single verification code displayed there. Every candidate is shown once, for up to four checks.</p>
<label for="pin">6-digit PIN</label><input id="pin" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="••••••">
<button class="primary" id="begin">Start verification</button><div id="step"></div><div class="code" id="candidate">------</div>
<button class="primary" id="match" disabled>Codes match</button><button id="next" disabled>They do not match · Next</button>
<div id="message" role="status" aria-live="polite"></div></main>
<script>
let nonce='',options=[],index=0,verified=false;
const $=id=>document.getElementById(id),message=$('message');
function say(text){message.textContent=text;}
function showCandidate(){if(index>=options.length){$('candidate').textContent='—';$('step').textContent='';$('match').disabled=true;$('next').disabled=true;say('No matching code was found. Pairing has been cancelled.');return;}$('step').textContent='CHECK '+(index+1)+' OF 4';$('candidate').textContent=options[index];$('match').disabled=false;$('next').disabled=false;$('next').textContent=index===3?'No match · Finish':'No match · Next';}
$('begin').addEventListener('click',async()=>{try{if(!window.crypto?.getRandomValues)throw new Error('Secure random generation is unavailable in this browser.');const bytes=crypto.getRandomValues(new Uint8Array(16));nonce=Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');const response=await fetch('/challenge?nonce='+nonce,{cache:'no-store'});if(!response.ok)throw new Error('Could not create a verification session.');const data=await response.json();if(!Array.isArray(data.options)||data.options.length!==4)throw new Error('The device returned an invalid challenge.');options=data.options;index=0;verified=false;$('begin').disabled=true;showCandidate();say('Compare the code above with the code on the sending device.');}catch(error){say(error.message);$('begin').disabled=false;}});
$('next').addEventListener('click',()=>{if(!nonce||verified)return;index++;showCandidate();});
$('match').addEventListener('click',async()=>{try{if(!nonce||index>=4)throw new Error('Start a new verification first.');$('match').disabled=true;$('next').disabled=true;const response=await fetch('/challenge/verify?nonce='+nonce+'&choice='+index,{cache:'no-store'});if(!response.ok)throw new Error('The code did not match. Pairing was rejected.');verified=true;const pin=$('pin').value.replace(/[^0-9]/g,'');if(!/^[0-9]{6}$/.test(pin))throw new Error('Enter the six-digit PIN shown on the sending device.');const pair=await fetch('/pair?code='+pin+'&nonce='+nonce,{cache:'no-store'});if(!pair.ok)throw new Error('The PIN is invalid, expired, or already used.');const result=await pair.json();if(!result.browser_url)throw new Error('The device did not return a video stream.');location.href=result.browser_url;}catch(error){say(error.message);$('candidate').textContent='—';$('step').textContent='';$('match').disabled=true;$('next').disabled=true;$('begin').disabled=false;nonce='';options=[];index=0;verified=false;}});
</script></body></html>"""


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
        self.audio: deque[tuple[int, bytes]] = deque(maxlen=12)
        self.audio_sequence = 0
        self.audio_rate = 48000
        self.audio_active = False
        self.certificate_der: bytes = b""
        self.active_challenge: dict | None = None
        # role swap: the viewer polls /session, then offers itself as the new sender via /switch
        self.last_poll = 0.0
        self.swap_requested = False
        self.on_switch = None
        self.new_pin()

    def new_pin(self) -> None:
        self.pin = f"{secrets.randbelow(1_000_000):06d}"
        self.pin_expires = time.monotonic() + PIN_TTL

    def create_challenge(self, nonce: str) -> dict | None:
        with self.lock:
            try:
                challenge = build_session_challenge(self.certificate_der, nonce)
            except (ValueError, RuntimeError):
                return None
            self.active_challenge = {
                "nonce": nonce,
                "options": list(challenge.options),
                "answer_index": challenge.answer_index,
                "expires": time.monotonic() + 60.0,
                "verified": False,
            }
            return {"options": list(challenge.options), "expires_in": 60}

    def challenge_display(self) -> str:
        with self.lock:
            challenge = self.active_challenge
            if not challenge or challenge["expires"] < time.monotonic():
                return ""
            # Only the sender sees the target. The receiver walks through the
            # four candidate codes one at a time; it never sees a marked list.
            return str(challenge["options"][challenge["answer_index"]])

    def verify_challenge(self, nonce: str, choice: int) -> bool:
        with self.lock:
            challenge = self.active_challenge
            if not challenge or challenge["expires"] < time.monotonic() or challenge["nonce"] != nonce:
                self.active_challenge = None
                return False
            if challenge["verified"] or not 0 <= choice < 4 or choice != challenge["answer_index"]:
                self.active_challenge = None
                return False
            challenge["verified"] = True
            return True

    def consume(self, code: str, nonce: str = "") -> bool:
        with self.lock:
            now = time.monotonic()
            challenge = self.active_challenge
            if (not challenge or not challenge["verified"] or challenge["nonce"] != nonce
                    or challenge["expires"] < now):
                return False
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
            self.active_challenge = None
            self.new_pin()  # one-time PIN
            return True

    def publish_audio(self, pcm: bytes) -> None:
        with self.frame_ready:
            self.audio_sequence += 1
            self.audio.append((self.audio_sequence, pcm))
            self.frame_ready.notify_all()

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


def switch_target(query: dict, client_ip: str) -> tuple[str, str, str]:
    """(base_url, token, certificate SHA-256) of the peer that now sends. Only the caller or loopback."""
    token, fingerprint = query["peer"][0], query["fp"][0].lower()
    port = int(query["port"][0])
    host = "127.0.0.1" if query.get("host", [""])[0] == "127.0.0.1" else client_ip
    if not (token.isalnum() and len(fingerprint) == 64 and 0 < port < 65536):
        raise ValueError("bad switch request")
    return f"https://{host}:{port}", token, fingerprint


def make_server(state: SenderState, port: int = PORT, host: str = "0.0.0.0", context=None) -> ThreadingHTTPServer:
    scheme = "https" if context else "http"  # plain HTTP is only for the loopback OBS relay
    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def log_message(self, *_args: object) -> None:
            pass  # never log URLs: they carry tokens

        def reply(self, status: int, content_type: str = "text/plain", body: bytes = b"") -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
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
            elif url.path == "/challenge":
                challenge = state.create_challenge(query.get("nonce", [""])[0])
                if challenge is None:
                    self.reply(400)
                else:
                    self.reply(200, "application/json", json.dumps(challenge).encode())
            elif url.path == "/challenge/verify":
                try:
                    choice = int(query.get("choice", ["-1"])[0])
                except ValueError:
                    choice = -1
                accepted = state.verify_challenge(query.get("nonce", [""])[0], choice)
                self.reply(200 if accepted else 403)
            elif url.path == "/pair":
                if not state.consume(query.get("code", [""])[0], query.get("nonce", [""])[0]):
                    self.reply(403)
                    return
                base = f"{scheme}://{header}"
                self.reply(200, "application/json", json.dumps({
                    "app": "WiCam", "paired": True, "device": platform.node(),
                    "video_url": f"{base}/video?token={state.token}",
                    "audio_url": f"{base}/audio?token={state.token}",
                    "browser_url": f"{base}/?token={state.token}",
                    "media_mode": "video_audio",
                }).encode())
            elif url.path == "/" and not token:
                self.reply(200, "text/html; charset=utf-8", PAIR_PAGE.encode())
            elif not hmac.compare_digest(token.encode(), state.token.encode()):
                self.reply(401)
            elif url.path == "/session":
                state.last_poll = time.monotonic()
                self.reply(200, "application/json", json.dumps({"swap": state.swap_requested}).encode())
                state.swap_requested = False
            elif url.path == "/switch":
                try:
                    peer = switch_target(query, self.client_address[0])
                except (KeyError, ValueError):
                    self.reply(400)
                    return
                if state.on_switch is None:
                    self.reply(409)
                    return
                state.swap_requested = False
                self.reply(200)
                state.on_switch(peer)
            elif url.path == "/":
                page = ('<!doctype html><meta name="viewport" content="width=device-width">'
                        '<body style="margin:0;background:#000">'
                        f'<img src="/video?token={state.token}" style="width:100%;height:100vh;object-fit:contain">')
                self.reply(200, "text/html; charset=utf-8", page.encode())
            elif url.path == "/snapshot.jpg" and state.jpeg:
                self.reply(200, "image/jpeg", state.jpeg)
            elif url.path == "/audio":
                if state.audio_active:
                    self.stream_audio()
                else:
                    self.reply(409)
            elif url.path == "/video":
                self.stream()
            else:
                self.reply(404)

        def stream_audio(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("X-WiCam-Audio-Format", f"pcm_s16le; rate={state.audio_rate}; channels=1")
            self.end_headers()
            seen = state.audio_sequence
            try:
                while state.running and state.audio_active:
                    with state.frame_ready:
                        state.frame_ready.wait_for(lambda: state.audio_sequence != seen or not state.running, 0.5)
                        chunks = [item for item in state.audio if item[0] > seen]
                    for seen, pcm in chunks:
                        self.wfile.write(pcm)
            except OSError:
                pass

        def stream(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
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

    class Server(ThreadingHTTPServer):
        def finish_request(self, request, client_address) -> None:
            if context is None:
                super().finish_request(request, client_address)
                return
            request.settimeout(10)  # handshake runs in the client thread, never in accept()
            if request.recv(1, socket.MSG_PEEK) != b"\x16":  # browser typed http://
                request.recv(4096)
                target = f"https://{request.getsockname()[0]}:{request.getsockname()[1]}/"
                request.sendall(f"HTTP/1.1 301 Moved Permanently\r\nLocation: {target}\r\n"
                                "Content-Length: 0\r\nConnection: close\r\n\r\n".encode())
                return
            with context.wrap_socket(request, server_side=True) as secured:
                super().finish_request(secured, client_address)

        def handle_error(self, request, client_address) -> None:
            pass  # failed handshakes and dropped viewers are expected

    server = Server((host, port), Handler)
    server.daemon_threads = True
    return server


def local_ip() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(("192.0.2.1", 9))  # no packet is sent for UDP connect
            return sock.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def all_ips() -> list[str]:
    found = [local_ip()]
    try:
        found += [entry[4][0] for entry in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    return [ip for ip in dict.fromkeys(found) if not ip.startswith("127.")] or ["127.0.0.1"]


def open_firewall() -> None:
    """Windows: allow other devices on this network to reach the sender (asks for administrator)."""
    import ctypes
    netsh = []
    for program in {sys.executable, getattr(sys, "_base_executable", sys.executable)}:
        for exe in (program, program.replace("python.exe", "pythonw.exe")):
            # an earlier "Cancel" on the firewall prompt leaves a block rule that overrides allow rules
            netsh.append(f'netsh advfirewall firewall delete rule name=all dir=in program="{exe}"')
    netsh.append('netsh advfirewall firewall delete rule name="WiCam"')
    for protocol, port in (("TCP", PORT), ("UDP", DISCOVERY_PORT)):
        netsh.append(f'netsh advfirewall firewall add rule name="WiCam" dir=in action=allow '
                     f'protocol={protocol} localport={port} remoteip=localsubnet profile=any')
    result = ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", "/c " + " & ".join(netsh), None, 0)
    if result <= 32:
        raise RuntimeError("Chưa được cấp quyền quản trị.")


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
                    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                        probe.connect(address)
                        ip = probe.getsockname()[0]  # the address that reaches this viewer
                    sock.sendto(json.dumps({
                        "app": "WiCam", "name": f"WiCam · {platform.node()}", "ip": ip,
                        "port": PORT, "base_url": f"https://{ip}:{PORT}", "pairing_required": True,
                    }).encode(), address)
            except OSError:
                continue


class Sender:
    """One sending session. start() must run on the main thread (macOS camera permission)."""

    def __init__(self, camera: int = 0, mic: bool = True, mic_device: Optional[int] = None) -> None:
        import cv2
        self.error = ""
        self.preview = None
        self.mic_stream = None
        context, _certificate_fingerprint = net.server_context()
        self.device = cv2.VideoCapture(camera, cv2.CAP_DSHOW) if sys.platform == "win32" else cv2.VideoCapture(camera)
        if not self.device.isOpened():
            self.device.release()
            raise RuntimeError(f"Không mở được camera {camera}. Kiểm tra quyền camera hoặc chọn số khác.")
        self.device.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        self.device.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        self.state = SenderState()
        self.state.certificate_der = net.load_certificate_der()
        try:
            self.server = make_server(self.state, context=context)
        except OSError as error:
            self.device.release()
            raise RuntimeError(f"Cổng {PORT} đang bận ({error}).") from error
        if mic:
            self._start_mic(mic_device)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        threading.Thread(target=discovery, args=(self.state,), daemon=True).start()
        self.thread = threading.Thread(target=self._capture, daemon=True)
        self.thread.start()

    def _start_mic(self, mic_device: Optional[int]) -> None:
        try:
            import sounddevice as sd
            rate = int(sd.query_devices(mic_device, "input")["default_samplerate"])
            self.state.audio_rate = rate
            self.mic_stream = sd.RawInputStream(
                device=mic_device, samplerate=rate, channels=1, dtype="int16", blocksize=rate // 50,
                callback=lambda data, *_: self.state.publish_audio(bytes(data)))
            self.mic_stream.start()
            self.state.audio_active = True
        except Exception as error:  # video must keep working without a microphone
            self.error = f"Không mở được microphone: {error}"

    def _capture(self) -> None:
        import cv2
        failures = 0
        try:
            while self.state.running:
                started = time.monotonic()
                ok, frame = self.device.read()
                if ok:
                    failures = 0
                    self.preview = frame
                    ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                    if ok:
                        self.state.publish(encoded.tobytes())
                else:
                    failures += 1
                    if failures > 50:
                        self.error = "Camera ngừng trả hình."
                        break
                    time.sleep(0.05)
                if time.monotonic() > self.state.pin_expires:
                    self.state.new_pin()
                time.sleep(max(0.0, 1 / 24 - (time.monotonic() - started)))
        finally:
            self.device.release()

    def stop(self) -> None:
        self.state.running = False
        if self.mic_stream is not None:
            self.mic_stream.close()
        self.thread.join(timeout=3)
        self.server.shutdown()
        self.server.server_close()


def main() -> None:
    camera = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 0
    try:
        sender = Sender(camera)
    except RuntimeError as error:
        raise SystemExit(str(error))
    print(f"WiCam đang phát. {sender.error}\nNhấn Ctrl+C để dừng.")
    pin = ""
    shown_challenge = ""
    try:
        while sender.thread.is_alive():
            if sender.state.pin != pin:
                pin = sender.state.pin
                print(f"Địa chỉ: https://{local_ip()}:{PORT}   PIN dùng một lần: {pin}", flush=True)
            challenge_display = sender.state.challenge_display()
            if challenge_display and challenge_display != shown_challenge:
                shown_challenge = challenge_display
                print(f"Mã phiên mới (◆ là mã khác biệt): {challenge_display}", flush=True)
            if not challenge_display:
                shown_challenge = ""
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        sender.stop()


if __name__ == "__main__":
    main()
