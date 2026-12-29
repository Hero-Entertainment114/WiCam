from __future__ import annotations

import json
import platform
import queue
import re
import socket
import threading
import time
import tkinter as tk
import urllib.error
import urllib.parse
import urllib.request
from tkinter import messagebox, ttk
from typing import Any, Optional

import cv2
import numpy as np
from PIL import Image, ImageTk

from video_utils import fit_frame
from mjpeg_reader import MjpegStreamReader
from connection_utils import make_pair_url, normalize_pairing_code, parse_pair_response

try:
    import sounddevice as sd
except ImportError:
    sd = None


DISCOVERY_PORT = 8766
DISCOVERY_REQUEST = b"WICAM_DISCOVER_V1"
PHONE_AUDIO_RATE_FALLBACK = 16000


class WiCamClient:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(f"WiCam Receiver 1.2.1 · {platform.system()}")
        self.root.geometry("1120x760")
        self.root.minsize(900, 640)
        self.root.configure(bg="#0b1220")
        self.style = ttk.Style(self.root)
        try:
            self.style.theme_use("clam")
        except tk.TclError:
            pass
        self.style.configure("TFrame", background="#111b2a")
        self.style.configure("Card.TFrame", background="#152235")
        self.style.configure("TLabel", background="#152235", foreground="#e6edf5", font=("Segoe UI", 9))
        self.style.configure("Title.TLabel", background="#0b1220", foreground="#f4f7fb", font=("Segoe UI", 22, "bold"))
        self.style.configure("Muted.TLabel", background="#0b1220", foreground="#9aacc0", font=("Segoe UI", 9))
        self.style.configure("Metric.TLabel", background="#0b1220", foreground="#72dfbd", font=("Segoe UI", 10, "bold"))
        self.style.configure("TButton", font=("Segoe UI", 9, "bold"), padding=(10, 7))
        self.style.configure("TCheckbutton", background="#152235", foreground="#e6edf5")
        self.style.configure("TCombobox", padding=5)

        self.url_var = tk.StringVar(value="")
        self.device_var = tk.StringVar(value="Chưa tìm thấy điện thoại")
        self.pairing_code_var = tk.StringVar(value="")
        self.audio_var = tk.BooleanVar(value=False)
        self.audio_device_var = tk.StringVar(value="Chưa chọn thiết bị âm thanh")
        self.resolution_var = tk.StringVar(value="854 x 480")
        self.fps_var = tk.StringVar(value="15")
        self.status_var = tk.StringVar(value="Sẵn sàng · Hai thiết bị cần cùng mạng Wi-Fi.")
        self.pair_status_var = tk.StringVar(value="Chưa ghép đôi · Nhập PIN đang hiển thị trên điện thoại.")
        self.metrics_var = tk.StringVar(value="FPS: --  ·  Bitrate: --  ·  Luồng: chờ kết nối")

        self.stop_event = threading.Event()
        self.audio_stop_event = threading.Event()
        self.worker: Optional[threading.Thread] = None
        self.audio_worker: Optional[threading.Thread] = None
        self.frames: queue.Queue[np.ndarray] = queue.Queue(maxsize=1)
        self.messages: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.photo: Optional[ImageTk.PhotoImage] = None
        self.running = False
        self.connecting = False
        self.browser_url = ""
        self.discovered: dict[str, dict[str, Any]] = {}
        self.selected_device: Optional[dict[str, Any]] = None
        self.paired_audio_url = ""
        self.output_devices: dict[str, int] = {}
        self.audio_response: Any = None
        self.audio_response_lock = threading.Lock()
        self.stream_reader: Optional[MjpegStreamReader] = None
        self.stream_reader_lock = threading.Lock()

        self._build_ui()
        self._load_audio_devices()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(33, self._poll_queues)

    def _build_ui(self) -> None:
        outer = tk.Frame(self.root, bg="#0b1220")
        outer.pack(fill="both", expand=True, padx=18, pady=16)

        header = tk.Frame(outer, bg="#0b1220")
        header.pack(fill="x", pady=(0, 14))
        ttk.Label(header, text="WiCam", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header,
            text="ANDROID CAMERA  →  WI-FI  →  OBS / VIRTUAL CAMERA",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(2, 0))

        content = tk.Frame(outer, bg="#0b1220")
        content.pack(fill="both", expand=True)
        left = tk.Frame(content, bg="#152235", width=340, padx=16, pady=14)
        left.pack(side="left", fill="y", padx=(0, 12))
        left.pack_propagate(False)
        right = tk.Frame(content, bg="#05090f", highlightthickness=1, highlightbackground="#26384d")
        right.pack(side="left", fill="both", expand=True)

        tk.Label(left, text="KẾT NỐI ĐIỆN THOẠI", bg="#152235", fg="#f4f7fb", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        ttk.Button(left, text="⌕  Tìm điện thoại trong Wi-Fi", command=self.discover_devices).pack(fill="x", pady=(10, 7))
        self.device_combo = ttk.Combobox(left, textvariable=self.device_var, state="readonly")
        self.device_combo.pack(fill="x", pady=(0, 12))
        self.device_combo.bind("<<ComboboxSelected>>", self._on_device_selected)

        tk.Label(left, text="MÃ GHÉP ĐÔI  ·  6 CHỮ SỐ", bg="#152235", fg="#a9bbce", font=("Segoe UI", 8, "bold")).pack(anchor="w")
        self.pairing_entry = ttk.Entry(left, textvariable=self.pairing_code_var, font=("Consolas", 18, "bold"), justify="center")
        self.pairing_entry.configure(foreground="#135f55")
        self.pairing_entry.pack(fill="x", pady=(6, 4))
        ttk.Label(left, textvariable=self.pair_status_var, wraplength=300).pack(anchor="w", pady=(0, 12))

        ttk.Separator(left).pack(fill="x", pady=7)
        tk.Label(left, text="KẾT NỐI THỦ CÔNG (TÙY CHỌN)", bg="#152235", fg="#a9bbce", font=("Segoe UI", 8, "bold")).pack(anchor="w")
        self.url_entry = ttk.Entry(left, textvariable=self.url_var)
        self.url_entry.pack(fill="x", pady=(6, 12))

        tk.Label(left, text="PREVIEW PC", bg="#152235", fg="#a9bbce", font=("Segoe UI", 8, "bold")).pack(anchor="w")
        settings_row = tk.Frame(left, bg="#152235")
        settings_row.pack(fill="x", pady=(6, 10))
        self.resolution_combo = ttk.Combobox(settings_row, textvariable=self.resolution_var, values=["640 x 360", "854 x 480", "960 x 540", "1280 x 720", "1920 x 1080"], state="readonly", width=13)
        self.resolution_combo.pack(side="left", fill="x", expand=True)
        self.fps_combo = ttk.Combobox(settings_row, textvariable=self.fps_var, values=["5", "10", "15", "20", "24", "30"], state="readonly", width=6)
        self.fps_combo.pack(side="left", padx=(7, 0))

        ttk.Label(left, text="ĐẦU RA MICROPHONE", wraplength=300).pack(anchor="w")
        self.audio_device_combo = ttk.Combobox(left, textvariable=self.audio_device_var, state="readonly")
        self.audio_device_combo.pack(fill="x", pady=(6, 6))
        self.audio_check = ttk.Checkbutton(left, text="Truyền mic điện thoại tới thiết bị đã chọn", variable=self.audio_var)
        self.audio_check.pack(anchor="w", pady=(0, 12))

        self.connect_button = ttk.Button(left, text="Ghép đôi & kết nối", command=self.connect)
        self.connect_button.pack(fill="x", pady=(2, 6))
        self.stop_button = ttk.Button(left, text="Ngắt kết nối", command=self.disconnect, state="disabled")
        self.stop_button.pack(fill="x", pady=3)
        self.copy_url_button = ttk.Button(left, text="Sao chép URL OBS Browser Source", command=self.copy_obs_url, state="disabled")
        self.copy_url_button.pack(fill="x", pady=3)

        tk.Label(right, text="CAMERA PREVIEW", bg="#05090f", fg="#8397ad", font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=14, pady=(12, 4))
        self.preview_label = tk.Label(right, text="CHƯA CÓ TÍN HIỆU", bg="#05090f", fg="#8292a4", font=("Segoe UI", 16, "bold"))
        self.preview_label.pack(fill="both", expand=True, padx=10, pady=8)
        tk.Label(right, textvariable=self.metrics_var, bg="#101c2c", fg="#72dfbd", anchor="w", padx=12, pady=9, font=("Consolas", 10, "bold")).pack(fill="x", side="bottom")

        footer = tk.Frame(outer, bg="#0b1220")
        footer.pack(fill="x", pady=(12, 0))
        tk.Label(footer, textvariable=self.status_var, bg="#0b1220", fg="#c2cfdd", anchor="w", justify="left", wraplength=1080, font=("Segoe UI", 9)).pack(fill="x")

    def _load_audio_devices(self) -> None:
        if sd is None:
            self.audio_check.configure(state="disabled")
            self.audio_device_combo.configure(state="disabled")
            self.status_var.set("Chưa có sounddevice. Chạy install.bat để cài thành phần âm thanh.")
            return
        try:
            devices = sd.query_devices()
            for index, info in enumerate(devices):
                if int(info.get("max_output_channels", 0)) > 0:
                    label = f"{info['name']} [#{index}]"
                    self.output_devices[label] = index
            labels = list(self.output_devices)
            self.audio_device_combo.configure(values=labels)
            cable = next((label for label in labels if "cable input" in label.lower()), None)
            if cable:
                self.audio_device_var.set(cable)
            elif labels:
                self.audio_device_var.set("Chọn thiết bị âm thanh...")
            else:
                self.audio_device_var.set("Không tìm thấy thiết bị output")
                self.audio_check.configure(state="disabled")
        except Exception as error:
            self.audio_check.configure(state="disabled")
            self.status_var.set(f"Không liệt kê được thiết bị âm thanh: {error}")

    def discover_devices(self) -> None:
        if getattr(self, "_discovering", False):
            return
        self._discovering = True
        self.device_var.set("Đang tìm WiCam...")
        self.device_combo.configure(values=["Đang tìm WiCam..."])
        threading.Thread(target=self._discover_worker, daemon=True, name="WiCam-discovery-client").start()

    def _discover_worker(self) -> None:
        found: dict[str, dict[str, Any]] = {}
        discovery_error: Optional[str] = None
        sock: Optional[socket.socket] = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.settimeout(0.25)
            sock.bind(("", 0))
            # Send repeatedly because phone Wi-Fi chipsets may briefly sleep.
            deadline = time.monotonic() + 2.5
            next_send = 0.0
            while time.monotonic() < deadline:
                now = time.monotonic()
                if now >= next_send:
                    sock.sendto(DISCOVERY_REQUEST, ("255.255.255.255", DISCOVERY_PORT))
                    next_send = now + 0.45
                try:
                    payload, address = sock.recvfrom(4096)
                    data = json.loads(payload.decode("utf-8", errors="replace"))
                    if data.get("app") == "WiCam" and data.get("base_url"):
                        data.setdefault("ip", address[0])
                        label = str(data.get("name") or f"WiCam · {data['ip']}")
                        found[label] = data
                except socket.timeout:
                    continue
                except (ValueError, UnicodeDecodeError):
                    continue
        except OSError as error:
            discovery_error = f"Không tìm được điện thoại: {error}"
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
            self._discovering = False
            self.messages.put(("devices", found))
            if discovery_error:
                self.messages.put(("error", discovery_error))

    def _on_device_selected(self, _event: object = None) -> None:
        device = self.discovered.get(self.device_var.get())
        if device:
            self.selected_device = device
            self.pairing_code_var.set("")
            self.url_var.set("")
            self.browser_url = ""
            self.paired_audio_url = ""
            self.pair_status_var.set(f"Đã chọn {device.get('name')} · nhập PIN mới trên điện thoại.")
            self.copy_url_button.configure(state="disabled")
            self.status_var.set(f"Đã chọn {device.get('name')} · {device.get('ip')}. PIN sẽ được xác thực trước khi nhận video.")

    def copy_obs_url(self) -> None:
        browser_url = self.browser_url
        if not browser_url:
            video_url = self.url_var.get().strip()
            parts = urllib.parse.urlsplit(video_url)
            if parts.scheme == "http" and parts.netloc and "token=" in parts.query and parts.path in ("/", "/index.html", "/video"):
                browser_url = urllib.parse.urlunsplit((parts.scheme, parts.netloc, "/", parts.query, ""))
        if not browser_url:
            messagebox.showinfo("Chưa có URL camera", "Hãy ghép đôi điện thoại trước.")
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(browser_url)
            self.root.update_idletasks()
            self.status_var.set("Đã sao chép URL. OBS → Sources → + → Browser → dán URL → Start Virtual Camera.")
        except tk.TclError as error:
            messagebox.showerror("Không sao chép được URL", str(error))

    def connect(self) -> None:
        if self.running or self.connecting:
            return
        try:
            width, height = (int(part.strip()) for part in self.resolution_var.get().split("x"))
            preview_fps = int(self.fps_var.get())
            if width <= 0 or height <= 0 or not 1 <= preview_fps <= 60:
                raise ValueError
        except (ValueError, AttributeError):
            messagebox.showerror("Thiết lập không hợp lệ", "Hãy chọn độ phân giải và FPS preview hợp lệ.")
            return

        audio_device: Optional[int] = None
        if self.audio_var.get():
            if sd is None:
                messagebox.showerror("Thiếu thành phần âm thanh", "Cài lại thư viện bằng install.bat.")
                return
            audio_device = self.output_devices.get(self.audio_device_var.get())
            if audio_device is None:
                messagebox.showerror("Chưa chọn thiết bị âm thanh", "Chọn CABLE Input nếu muốn đưa microphone điện thoại vào Discord/Zoom.")
                return

        code_text = self.pairing_code_var.get().strip()
        if code_text:
            device = self.selected_device
            if not device or not device.get("base_url"):
                messagebox.showerror("Chưa chọn điện thoại", "Hãy tìm và chọn điện thoại trước khi nhập PIN.")
                return
            try:
                code = normalize_pairing_code(code_text)
                pair_url = make_pair_url(str(device["base_url"]), code)
            except ValueError as error:
                messagebox.showerror("Mã ghép đôi không hợp lệ", str(error))
                return
            self.connecting = True
            self.connect_button.configure(state="disabled", text="Đang xác thực PIN…")
            self.pair_status_var.set("Đang gửi PIN tới điện thoại để xác thực…")
            self.status_var.set("Đang ghép đôi. Giao diện vẫn hoạt động, vui lòng chờ phản hồi từ điện thoại.")
            threading.Thread(
                target=self._pair_worker,
                args=(pair_url, str(device["base_url"]), width, height, preview_fps, audio_device),
                daemon=True,
                name="WiCam-pairing",
            ).start()
            return

        url = self.url_var.get().strip()
        parsed = urllib.parse.urlsplit(url)
        valid_manual = parsed.scheme == "http" and bool(parsed.netloc) and "token=" in parsed.query and parsed.path in ("/", "/index.html", "/video")
        if not valid_manual:
            messagebox.showerror("Chưa có mã ghép đôi", "Chọn điện thoại và nhập PIN 6 số, hoặc dán URL có token để kết nối thủ công.")
            return
        browser_url = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "/", parsed.query, ""))
        video_url = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "/video", parsed.query, ""))
        audio_url = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "/audio", parsed.query, ""))
        self._start_streams(video_url, audio_url, browser_url, width, height, preview_fps, audio_device)

    def _pair_worker(
        self, pair_url: str, base_url: str, width: int, height: int,
        preview_fps: int, audio_device: Optional[int]
    ) -> None:
        try:
            health_url = base_url.rstrip("/") + "/health"
            health_request = urllib.request.Request(
                health_url,
                headers={"User-Agent": "WiCam-Windows/1.2.1", "Cache-Control": "no-store"},
            )
            try:
                with urllib.request.urlopen(health_request, timeout=3) as health_response:
                    health = json.loads(health_response.read(2048).decode("utf-8"))
            except urllib.error.HTTPError as health_error:
                if health_error.code == 404:
                    raise RuntimeError("Ứng dụng Android chưa có endpoint kiểm tra kết nối. Hãy cập nhật APK WiCam cùng bản source này.") from health_error
                raise
            if health.get("app") != "WiCam" or health.get("ready") is not True:
                raise RuntimeError("Điện thoại có phản hồi nhưng máy chủ WiCam chưa sẵn sàng. Mở WiCam và bật Bắt đầu phát.")

            request = urllib.request.Request(
                pair_url,
                headers={"User-Agent": "WiCam-Windows/1.2.1", "Cache-Control": "no-store"},
            )
            with urllib.request.urlopen(request, timeout=6) as response:
                payload = json.loads(response.read(8192).decode("utf-8"))
            endpoints = parse_pair_response(payload, base_url)
            if payload.get("paired") is not True:
                raise RuntimeError("Điện thoại chưa xác nhận ghép đôi.")
            self.messages.put(("paired", {
                **endpoints,
                "device": str(payload.get("device") or "Điện thoại WiCam"),
                "width": width,
                "height": height,
                "preview_fps": preview_fps,
                "audio_device": audio_device,
            }))
        except urllib.error.HTTPError as error:
            try:
                error.close()
            except Exception:
                pass
            if error.code == 403:
                message = "Điện thoại đã nhận yêu cầu nhưng PIN không hợp lệ, đã dùng, hết hạn hoặc đang tạm khóa. Kiểm tra PIN đang hiển thị trên đúng điện thoại rồi thử lại."
            else:
                message = f"Điện thoại trả về HTTP {error.code}."
            self.messages.put(("pair_error", message))
        except urllib.error.URLError as error:
            reason = getattr(error, "reason", error)
            self.messages.put(("pair_error", f"Không kết nối được tới điện thoại ({reason}). Kiểm tra cùng Wi-Fi, IP và quyền mạng/firewall."))
        except Exception as error:
            self.messages.put(("pair_error", f"Không ghép đôi được: {error}"))

    def _start_streams(
        self, video_url: str, audio_url: str, browser_url: str,
        width: int, height: int, preview_fps: int, audio_device: Optional[int]
    ) -> None:
        self.url_var.set(video_url)
        self.browser_url = browser_url
        self.paired_audio_url = audio_url
        self.pairing_code_var.set("")
        self.copy_url_button.configure(state="normal")
        self.pair_status_var.set("ĐÃ GHÉP ĐÔI · PIN đã được xác thực và sử dụng một lần.")
        video_stop_event = threading.Event()
        self.stop_event = video_stop_event
        audio_stop_event = threading.Event()
        self.audio_stop_event = audio_stop_event
        self.running = True
        self.connect_button.configure(state="disabled", text="Đang kết nối…")
        self.stop_button.configure(state="normal")
        self.status_var.set("PIN hợp lệ. Đang mở luồng video qua Wi-Fi…")
        self.metrics_var.set("FPS: đo trong 1 giây đầu  ·  Bitrate: đo trong 1 giây đầu")
        self.worker = threading.Thread(
            target=self._stream_worker,
            args=(video_url, width, height, preview_fps, video_stop_event),
            daemon=True,
            name="WiCam-video",
        )
        self.worker.start()
        if audio_device is not None and self.audio_var.get():
            self.audio_worker = threading.Thread(
                target=self._audio_worker,
                args=(audio_url, audio_device, audio_stop_event),
                daemon=True,
                name="WiCam-audio",
            )
            self.audio_worker.start()

    def disconnect(self) -> None:
        self.stop_event.set()
        self.audio_stop_event.set()
        self._close_audio_response()
        self._release_stream_reader()
        self.status_var.set("Đang ngắt kết nối...")
        self.stop_button.configure(state="disabled")

    def _close_audio_response(self) -> None:
        with self.audio_response_lock:
            response = self.audio_response
            self.audio_response = None
        if response is not None:
            try:
                response.close()
            except Exception:
                pass

    def _release_stream_reader(self) -> None:
        with self.stream_reader_lock:
            reader = self.stream_reader
            self.stream_reader = None
        if reader is not None:
            reader.close()

    def _stream_worker(
        self, url: str, width: int, height: int, preview_fps: int, stop_event: threading.Event
    ) -> None:
        """Read only the newest available MJPEG part and reconnect on Wi-Fi drops.

        OBS connects to the phone's MJPEG page directly through a Browser Source;
        this avoids trying to write into OBS's own virtual-camera driver from Python.
        """
        reader: Optional[MjpegStreamReader] = None
        retry_delay = 0.75
        last_preview_at = 0.0
        metric_window_start = time.monotonic()
        metric_frames = 0
        metric_bytes = 0
        try:
            while not stop_event.is_set():
                try:
                    reader = MjpegStreamReader(url, timeout=4.0)
                    with self.stream_reader_lock:
                        self.stream_reader = reader
                    self.messages.put((
                        "status",
                        "Đã nhận MJPEG. OBS: thêm Browser Source bằng URL đã sao chép, sau đó Start Virtual Camera.",
                    ))

                    while not stop_event.is_set():
                        jpeg = reader.read_jpeg()
                        retry_delay = 0.75
                        now = time.monotonic()
                        metric_frames += 1
                        metric_bytes += len(jpeg)
                        metric_elapsed = now - metric_window_start
                        if metric_elapsed >= 1.0:
                            measured_fps = metric_frames / metric_elapsed
                            bitrate_kbps = metric_bytes * 8.0 / metric_elapsed / 1000.0
                            self.messages.put(("metrics", (measured_fps, bitrate_kbps)))
                            metric_window_start = now
                            metric_frames = 0
                            metric_bytes = 0
                        # Browser Source receives the full stream directly. Decode only
                        # frames needed for the small Tk preview to avoid wasting CPU.
                        preview_interval = 1.0 / max(5, min(preview_fps, 30))
                        if now - last_preview_at < preview_interval:
                            continue
                        last_preview_at = now
                        encoded = np.frombuffer(jpeg, dtype=np.uint8)
                        frame = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
                        if frame is None or frame.size == 0:
                            continue
                        if frame.shape[1] != width or frame.shape[0] != height:
                            frame = fit_frame(frame, width, height)
                        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                        self._push_frame(rgb)

                    break
                except Exception as error:
                    if stop_event.is_set():
                        break
                    self.messages.put((
                        "status",
                        f"Mất luồng video ({error}). Đang tự kết nối lại sau {retry_delay:.1f}s…",
                    ))
                    if stop_event.wait(retry_delay):
                        break
                    retry_delay = min(4.0, retry_delay * 1.6)
                finally:
                    if reader is not None:
                        reader.close()
                        with self.stream_reader_lock:
                            if self.stream_reader is reader:
                                self.stream_reader = None
                        reader = None
        finally:
            if reader is not None:
                reader.close()
            with self.stream_reader_lock:
                self.stream_reader = None
            self.messages.put(("stopped", "Đã ngắt kết nối video."))

    def _audio_worker(self, url: str, device_index: int, stop_event: threading.Event) -> None:
        """Keep the PC audio path alive and reconnect when the phone mic is toggled."""
        try:
            device_info = sd.query_devices(device_index)
            output_rate = int(round(float(device_info.get("default_samplerate", 48000))))
            output_rate = output_rate if output_rate > 0 else 48000
            output_channels = 2 if int(device_info.get("max_output_channels", 1)) >= 2 else 1
        except Exception as error:
            self.messages.put(("audio_error", f"Audio: Không mở được thiết bị âm thanh: {error}"))
            return
        last_notice = ""

        while not stop_event.is_set():
            response = None
            try:
                request = urllib.request.Request(url, headers={"User-Agent": "WiCam-Windows/1.2.1"})
                response = urllib.request.urlopen(request, timeout=3)
                with self.audio_response_lock:
                    self.audio_response = response

                audio_format = response.headers.get("X-WiCam-Audio-Format", "")
                rate_match = re.search(r"rate=(\d+)", audio_format)
                phone_audio_rate = int(rate_match.group(1)) if rate_match else PHONE_AUDIO_RATE_FALLBACK
                if not 8000 <= phone_audio_rate <= 96000:
                    raise RuntimeError(f"Sample rate microphone không hợp lệ: {phone_audio_rate}")
                samples_per_block = max(1, phone_audio_rate // 50)  # 20 ms
                block_bytes = samples_per_block * 2  # mono PCM16
                with response:
                    with sd.OutputStream(
                        device=device_index,
                        samplerate=output_rate,
                        channels=output_channels,
                        dtype="int16",
                        blocksize=0,
                        latency="low",
                    ) as output:
                        last_notice = ""
                        self.messages.put(("audio_status", f"Audio đang truyền tới: {device_info['name']}"))
                        pending = bytearray()
                        while not stop_event.is_set():
                            chunk = response.read(max(1024, block_bytes - len(pending)))
                            if not chunk:
                                raise RuntimeError("Luồng audio đã kết thúc, đang thử kết nối lại...")
                            pending.extend(chunk)
                            while len(pending) >= block_bytes and not stop_event.is_set():
                                block = bytes(pending[:block_bytes])
                                del pending[:block_bytes]
                                samples = np.frombuffer(block, dtype="<i2")
                                if samples.size == 0:
                                    continue
                                if output_rate == phone_audio_rate:
                                    resampled = samples
                                else:
                                    output_count = max(1, int(round(samples.size * output_rate / phone_audio_rate)))
                                    positions = np.linspace(0, max(0, samples.size - 1), output_count)
                                    resampled = np.interp(positions, np.arange(samples.size), samples).astype(np.int16)
                                if output_channels == 2:
                                    output.write(np.repeat(resampled.reshape(-1, 1), 2, axis=1))
                                else:
                                    output.write(resampled.reshape(-1, 1))
            except urllib.error.HTTPError as error:
                try:
                    error.close()
                except Exception:
                    pass
                if stop_event.is_set():
                    break
                if error.code == 409:
                    notice = "Đang chờ microphone điện thoại. Bật mic trong WiCam Android để tự kết nối lại."
                else:
                    notice = f"Audio HTTP {error.code}: {error.reason} · đang thử lại."
                if notice != last_notice:
                    self.messages.put(("audio_wait", notice))
                    last_notice = notice
                if stop_event.wait(1.5):
                    break
            except Exception as error:
                if stop_event.is_set():
                    break
                notice = f"Audio tạm mất kết nối ({error}); đang thử lại."
                if notice != last_notice:
                    self.messages.put(("audio_wait", notice))
                    last_notice = notice
                if stop_event.wait(2.0):
                    break
            finally:
                with self.audio_response_lock:
                    if self.audio_response is response:
                        self.audio_response = None
                if response is not None:
                    try:
                        response.close()
                    except Exception:
                        pass

    def _push_frame(self, frame: np.ndarray) -> None:
        try:
            self.frames.put_nowait(frame)
        except queue.Full:
            try:
                self.frames.get_nowait()
            except queue.Empty:
                pass
            try:
                self.frames.put_nowait(frame)
            except queue.Full:
                pass

    def _poll_queues(self) -> None:
        try:
            while True:
                kind, message = self.messages.get_nowait()
                if kind == "status":
                    self.status_var.set(str(message))
                elif kind == "paired":
                    self.connecting = False
                    self.connect_button.configure(state="disabled", text="Đã ghép đôi · đang kết nối")
                    data = message
                    self._start_streams(
                        data["video_url"], data["audio_url"], data["browser_url"],
                        int(data["width"]), int(data["height"]), int(data["preview_fps"]), data["audio_device"]
                    )
                    self.pair_status_var.set(f"ĐÃ GHÉP ĐÔI · {data['device']} · PIN đã được xác thực.")
                elif kind == "pair_error":
                    self.connecting = False
                    self.connect_button.configure(state="normal", text="Ghép đôi & kết nối")
                    self.pair_status_var.set("Ghép đôi thất bại · kiểm tra PIN và mạng Wi-Fi.")
                    self.status_var.set(str(message))
                    messagebox.showerror("Ghép đôi thất bại", str(message))
                elif kind == "metrics":
                    fps_value, bitrate_value = message
                    self.metrics_var.set(f"FPS nhận: {fps_value:.1f}  ·  Bitrate: {bitrate_value:.0f} kbps  ·  Preview: {self.fps_var.get()} FPS")
                elif kind == "audio_status":
                    self.status_var.set(f"{self.status_var.get()} · {message}")
                elif kind == "audio_wait":
                    self.status_var.set(str(message) + " · Video vẫn tiếp tục.")
                elif kind == "error":
                    self.status_var.set("Lỗi: " + str(message))
                elif kind == "audio_error":
                    self.status_var.set(str(message) + " · Video vẫn tiếp tục.")
                elif kind == "devices":
                    self.discovered = message
                    names = list(self.discovered)
                    self.device_combo.configure(values=names)
                    if names:
                        self.device_var.set(names[0])
                        self._on_device_selected()
                        self.status_var.set(f"Tìm thấy {len(names)} điện thoại WiCam. Đã chọn thiết bị đầu tiên.")
                    else:
                        self.device_var.set("Không tìm thấy điện thoại")
                        self.device_combo.configure(values=["Không tìm thấy điện thoại"])
                        self.status_var.set("Không tìm thấy điện thoại. Hai thiết bị phải cùng Wi-Fi và không bật AP/client isolation.")
                elif kind == "stopped":
                    self.running = False
                    self.connecting = False
                    self.audio_stop_event.set()
                    self.connect_button.configure(state="normal", text="Ghép đôi & kết nối")
                    self.stop_button.configure(state="disabled")
                    self.metrics_var.set("FPS: --  ·  Bitrate: --  ·  Luồng đã dừng")
                    self.photo = None
                    while True:
                        try:
                            self.frames.get_nowait()
                        except queue.Empty:
                            break
                    self.preview_label.configure(image="", text="CHƯA CÓ TÍN HIỆU")
                    if not self.status_var.get().startswith(("Lỗi:", "Audio:")):
                        self.status_var.set(str(message))
        except queue.Empty:
            pass

        frame = None
        try:
            while True:
                frame = self.frames.get_nowait()
        except queue.Empty:
            pass
        if frame is not None:
            image = Image.fromarray(frame)
            max_width = max(320, self.preview_label.winfo_width() - 24)
            max_height = max(220, self.preview_label.winfo_height() - 24)
            image.thumbnail((max_width, max_height), Image.Resampling.BILINEAR)
            self.photo = ImageTk.PhotoImage(image)
            self.preview_label.configure(image=self.photo, text="")
        self.root.after(33, self._poll_queues)

    def close(self) -> None:
        self.stop_event.set()
        self.audio_stop_event.set()
        self._close_audio_response()
        self._release_stream_reader()
        self.root.after(150, self.root.destroy)


def main() -> None:
    root = tk.Tk()
    WiCamClient(root)
    root.mainloop()


if __name__ == "__main__":
    main()
