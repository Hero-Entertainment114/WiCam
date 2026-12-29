from __future__ import annotations

import json
import platform
import queue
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

try:
    import sounddevice as sd
except ImportError:
    sd = None


DISCOVERY_PORT = 8766
DISCOVERY_REQUEST = b"WICAM_DISCOVER_V1"
PHONE_AUDIO_RATE = 16000


class WiCamClient:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(f"WiCam 1.2.1 Receiver · {platform.system()}")
        self.root.geometry("980x780")
        self.root.minsize(780, 650)
        self.root.configure(bg="#111821")

        self.url_var = tk.StringVar(value="")
        self.device_var = tk.StringVar(value="Chưa tìm thấy điện thoại")
        self.pairing_code_var = tk.StringVar(value="")
        self.audio_var = tk.BooleanVar(value=False)
        self.audio_device_var = tk.StringVar(value="Chưa chọn thiết bị âm thanh")
        self.resolution_var = tk.StringVar(value="640 x 360")
        self.fps_var = tk.StringVar(value="15")
        self.status_var = tk.StringVar(value="Nhấn ‘Tìm điện thoại’, ghép đôi rồi kết nối. Chất lượng video được chọn trên điện thoại.")

        self.stop_event = threading.Event()
        self.audio_stop_event = threading.Event()
        self.worker: Optional[threading.Thread] = None
        self.audio_worker: Optional[threading.Thread] = None
        self.frames: queue.Queue[np.ndarray] = queue.Queue(maxsize=1)
        self.messages: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.photo: Optional[ImageTk.PhotoImage] = None
        self.running = False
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
        self.root.after(80, self._poll_queues)

    def _build_ui(self) -> None:
        header = tk.Frame(self.root, bg="#111821")
        header.pack(fill="x", padx=20, pady=(16, 8))
        tk.Label(header, text="WiCam", bg="#111821", fg="#f2f6fa", font=("Segoe UI", 22, "bold")).pack(anchor="w")
        tk.Label(
            header,
            text="Nhận camera + microphone điện thoại qua Wi-Fi · dùng OBS để chia sẻ tới ứng dụng họp/chat/stream",
            bg="#111821", fg="#aab7c5", font=("Segoe UI", 10)
        ).pack(anchor="w", pady=(2, 0))

        controls = tk.Frame(self.root, bg="#1b2734", padx=14, pady=12)
        controls.pack(fill="x", padx=20, pady=8)

        tk.Label(controls, text="URL camera / OBS (tự điền sau khi ghép đôi hoặc nhập thủ công)", bg="#1b2734", fg="#eaf0f6", font=("Segoe UI", 9, "bold")).grid(row=0, column=0, columnspan=4, sticky="w")
        self.url_entry = ttk.Entry(controls, textvariable=self.url_var)
        self.url_entry.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(5, 9))

        ttk.Button(controls, text="Tìm điện thoại trong Wi-Fi", command=self.discover_devices).grid(row=2, column=0, sticky="w", pady=(0, 10))
        self.device_combo = ttk.Combobox(controls, textvariable=self.device_var, state="readonly")
        self.device_combo.grid(row=2, column=1, columnspan=3, sticky="ew", padx=(10, 0), pady=(0, 10))
        self.device_combo.bind("<<ComboboxSelected>>", self._on_device_selected)

        tk.Label(controls, text="Mã ghép đôi trên điện thoại", bg="#1b2734", fg="#d5dee8").grid(row=3, column=0, columnspan=2, sticky="w")
        self.pairing_entry = ttk.Entry(controls, textvariable=self.pairing_code_var, width=12)
        self.pairing_entry.grid(row=4, column=0, columnspan=2, sticky="w", pady=(4, 8))

        tk.Label(controls, text="Kích thước preview PC", bg="#1b2734", fg="#d5dee8").grid(row=5, column=0, sticky="w")
        tk.Label(controls, text="Preview FPS (tối đa 15)", bg="#1b2734", fg="#d5dee8").grid(row=5, column=1, sticky="w", padx=(16, 0))
        tk.Label(controls, text="Thiết bị nhận microphone", bg="#1b2734", fg="#d5dee8").grid(row=5, column=2, columnspan=2, sticky="w", padx=(16, 0))

        resolution = ttk.Combobox(controls, textvariable=self.resolution_var, values=["640 x 360", "854 x 480", "960 x 540", "1280 x 720"], state="readonly", width=14)
        resolution.grid(row=6, column=0, sticky="w", pady=(4, 8))
        fps = ttk.Combobox(controls, textvariable=self.fps_var, values=["5", "10", "15"], state="readonly", width=7)
        fps.grid(row=6, column=1, sticky="w", padx=(16, 0), pady=(4, 8))
        self.audio_device_combo = ttk.Combobox(controls, textvariable=self.audio_device_var, state="readonly", width=42)
        self.audio_device_combo.grid(row=6, column=2, columnspan=2, sticky="ew", padx=(16, 0), pady=(4, 8))

        ttk.Button(controls, text="Sao chép URL cho OBS Browser Source", command=self.copy_obs_url).grid(row=7, column=0, columnspan=2, sticky="ew", pady=(2, 0))
        self.audio_check = ttk.Checkbutton(controls, text="Truyền microphone điện thoại tới PC", variable=self.audio_var)
        self.audio_check.grid(row=7, column=2, columnspan=2, sticky="w", padx=(16, 0), pady=(2, 0))
        for column in range(4):
            controls.columnconfigure(column, weight=1 if column in (0, 2) else 0)

        button_row = tk.Frame(self.root, bg="#111821")
        button_row.pack(fill="x", padx=20, pady=(2, 10))
        self.connect_button = ttk.Button(button_row, text="Kết nối", command=self.connect)
        self.connect_button.pack(side="left")
        self.stop_button = ttk.Button(button_row, text="Ngắt kết nối", command=self.disconnect, state="disabled")
        self.stop_button.pack(side="left", padx=8)

        preview_wrap = tk.Frame(self.root, bg="#05080c", highlightthickness=1, highlightbackground="#2b3948")
        preview_wrap.pack(fill="both", expand=True, padx=20, pady=(0, 10))
        self.preview_label = tk.Label(preview_wrap, text="CHƯA CÓ TÍN HIỆU", bg="#05080c", fg="#8292a4", font=("Segoe UI", 15, "bold"))
        self.preview_label.pack(fill="both", expand=True)

        footer = tk.Frame(self.root, bg="#111821")
        footer.pack(fill="x", padx=20, pady=(0, 15))
        self.status_label = tk.Label(footer, textvariable=self.status_var, bg="#111821", fg="#70d6b5", anchor="w", justify="left", wraplength=920, font=("Segoe UI", 9))
        self.status_label.pack(fill="x")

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
            self.url_var.set("")
            self.paired_audio_url = ""
            self.status_var.set(f"Đã chọn {device.get('name')} · {device.get('ip')}. Nhập mã đang hiển thị trên điện thoại rồi nhấn Kết nối.")

    def copy_obs_url(self) -> None:
        video_url = self.url_var.get().strip()
        parts = urllib.parse.urlsplit(video_url)
        if parts.scheme != "http" or not parts.netloc or parts.path not in ("/", "/index.html", "/video") or "token=" not in parts.query:
            messagebox.showinfo("Chưa có URL camera", "Hãy ghép đôi và kết nối điện thoại trước.")
            return
        browser_url = urllib.parse.urlunsplit((parts.scheme, parts.netloc, "/", parts.query, ""))
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(browser_url)
            self.root.update_idletasks()
            self.status_var.set("Đã sao chép URL OBS. Trong OBS: Sources → + → Browser → dán URL → Start Virtual Camera.")
        except tk.TclError as error:
            messagebox.showerror("Không sao chép được URL", str(error))

    def connect(self) -> None:
        if self.running:
            return
        url = self.url_var.get().strip()
        parsed_url = urllib.parse.urlsplit(url)
        has_manual_token_url = (
            parsed_url.scheme == "http"
            and bool(parsed_url.netloc)
            and "token=" in parsed_url.query
            and parsed_url.path in ("/", "/index.html", "/video")
        )
        if not has_manual_token_url:
            device = self.selected_device
            code = self.pairing_code_var.get().strip()
            if not device or not device.get("base_url"):
                messagebox.showerror("Chưa chọn điện thoại", "Nhấn ‘Tìm điện thoại trong Wi-Fi’ hoặc dán URL video có token.")
                return
            if len(code) != 6 or not code.isdigit():
                messagebox.showerror("Mã ghép đôi không hợp lệ", "Nhập đúng 6 chữ số đang hiển thị trong ứng dụng WiCam trên điện thoại.")
                return
            pair_url = str(device["base_url"]).rstrip("/") + "/pair?code=" + urllib.parse.quote(code)
            try:
                request = urllib.request.Request(pair_url, headers={"User-Agent": "WiCam-Windows/1.2.1"})
                with urllib.request.urlopen(request, timeout=3) as response:
                    paired = json.loads(response.read(4096).decode("utf-8"))
                url = str(paired.get("video_url", ""))
                self.paired_audio_url = str(paired.get("audio_url", ""))
                if not (url.startswith("http://") and "/video?token=" in url):
                    raise RuntimeError("Điện thoại trả về dữ liệu ghép đôi không hợp lệ.")
                self.url_var.set(url)
                self.pairing_code_var.set("")
                self.status_var.set("Ghép đôi thành công. Đang kết nối camera...")
            except urllib.error.HTTPError as error:
                if error.code == 403:
                    messagebox.showerror("Ghép đôi thất bại", "Mã sai, đã dùng hoặc hết hạn. Hãy tạo mã mới trên điện thoại.")
                else:
                    messagebox.showerror("Ghép đôi thất bại", f"Điện thoại trả về HTTP {error.code}.")
                return
            except (OSError, ValueError, RuntimeError) as error:
                messagebox.showerror("Không ghép đôi được", f"{error}\nKiểm tra cùng Wi-Fi và thử lại.")
                return
        else:
            self.selected_device = None
            self.paired_audio_url = ""
            parts = urllib.parse.urlsplit(url)
            video_url = urllib.parse.urlunsplit((parts.scheme, parts.netloc, "/video", parts.query, ""))
            url = video_url
            self.url_var.set(video_url)
            self.paired_audio_url = urllib.parse.urlunsplit((parts.scheme, parts.netloc, "/audio", parts.query, ""))
        try:
            width, height = (int(part.strip()) for part in self.resolution_var.get().split("x"))
            fps = int(self.fps_var.get())
        except (ValueError, AttributeError):
            messagebox.showerror("Thiết lập không hợp lệ", "Hãy chọn độ phân giải và FPS hợp lệ.")
            return

        audio_device: Optional[int] = None
        if self.audio_var.get():
            if sd is None:
                messagebox.showerror("Thiếu thành phần âm thanh", "Cài lại thư viện bằng install.bat.")
                return
            audio_device = self.output_devices.get(self.audio_device_var.get())
            if audio_device is None:
                messagebox.showerror("Chưa chọn thiết bị âm thanh", "Chọn một thiết bị output. Để dùng microphone trong Discord/Zoom, cài VB-CABLE rồi chọn ‘CABLE Input’ tại đây.")
                return

        # Each video connection gets its own cancellation token. An old reader
        # must never observe a cleared event belonging to a newer session.
        video_stop_event = threading.Event()
        self.stop_event = video_stop_event
        # Give each audio connection its own cancellation token as well.
        audio_stop_event = threading.Event()
        self.audio_stop_event = audio_stop_event
        self.running = True
        self.connect_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.status_var.set("Đang kết nối tới điện thoại...")
        self.worker = threading.Thread(
            target=self._stream_worker,
            args=(url, width, height, fps, video_stop_event),
            daemon=True,
            name="WiCam-video"
        )
        self.worker.start()

        if self.audio_var.get() and audio_device is not None:
            audio_url = self.paired_audio_url
            self.audio_worker = threading.Thread(
                target=self._audio_worker,
                args=(audio_url, audio_device, audio_stop_event),
                daemon=True,
                name="WiCam-audio"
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
                        # Browser Source receives the full stream directly. Decode only
                        # frames needed for the small Tk preview to avoid wasting CPU.
                        preview_interval = 1.0 / max(5, min(preview_fps, 15))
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

                with response:
                    with sd.OutputStream(
                        device=device_index,
                        samplerate=output_rate,
                        channels=output_channels,
                        dtype="int16",
                        blocksize=0,
                    ) as output:
                        last_notice = ""
                        self.messages.put(("audio_status", f"Audio đang truyền tới: {device_info['name']}"))
                        pending = bytearray()
                        while not stop_event.is_set():
                            chunk = response.read(640)
                            if not chunk:
                                raise RuntimeError("Luồng audio đã kết thúc, đang thử kết nối lại...")
                            pending.extend(chunk)
                            while len(pending) >= 640 and not stop_event.is_set():
                                block = bytes(pending[:640])
                                del pending[:640]
                                samples = np.frombuffer(block, dtype="<i2")
                                if samples.size == 0:
                                    continue
                                output_count = max(1, int(round(samples.size * output_rate / PHONE_AUDIO_RATE)))
                                positions = np.linspace(0, max(0, samples.size - 1), output_count)
                                resampled = np.interp(positions, np.arange(samples.size), samples).astype(np.int16)
                                if output_channels == 2:
                                    output.write(np.column_stack((resampled, resampled)))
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
                    self.audio_stop_event.set()
                    self.connect_button.configure(state="normal")
                    self.stop_button.configure(state="disabled")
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
        self.root.after(80, self._poll_queues)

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
