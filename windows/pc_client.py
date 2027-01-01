from __future__ import annotations

import io
import hashlib
import json
import ssl
import platform
import queue
import re
import secrets
import socket
import threading
import time
import tkinter as tk
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any, Optional

import cv2
import numpy as np
from PIL import Image, ImageTk

import net
from send_panel import SendPanel
from sender import SenderState, make_server
from video_utils import fit_frame
from mjpeg_reader import MjpegStreamReader
from connection_utils import make_pair_url, normalize_pairing_code, parse_pair_response
from security_challenge import build_session_challenge
from connect_core import create_desktop_identity, create_invite, fingerprint_hex, make_qr_image
from adb_transport import AdbError, AdbManager, ForwardHandle, download_platform_tools
from update_checker import check_latest, CURRENT_VERSION, RELEASES_URL

try:
    import sounddevice as sd
except (ImportError, OSError):  # OSError: PortAudio missing
    sd = None


DISCOVERY_PORT = 8766
DISCOVERY_REQUEST = b"WICAM_DISCOVER_V1"
PHONE_AUDIO_RATE_FALLBACK = 16000
SETTINGS_PATH = Path.home() / ".wicam.json"
BG, CARD, FIELD, TEXT, MUTED, ACCENT, ON = "#0b0f14", "#151c26", "#222c3a", "#f2f5f8", "#93a3b8", "#6ee7c0", "#1f6f5b"


class WiCamClient:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(f"WiCam Receiver {CURRENT_VERSION} · {platform.system()}")
        self.root.geometry("1320x820")
        self.root.minsize(1000, 650)
        self.root.configure(bg=BG)
        self.style = ttk.Style(self.root)
        try:
            self.style.theme_use("clam")
        except tk.TclError:
            pass
        st = self.style
        st.configure(".", background=CARD, foreground=TEXT, font=("Segoe UI", 10),
                     bordercolor=FIELD, lightcolor=FIELD, darkcolor=FIELD, troughcolor=BG)
        st.configure("Vertical.TScrollbar", background=FIELD, arrowcolor=MUTED)
        st.configure("TButton", background=FIELD, padding=(12, 9), borderwidth=0, focuscolor=ACCENT)
        st.map("TButton", background=[("disabled", CARD), ("active", "#2e3b4d")], foreground=[("disabled", "#5d6b7e")])
        st.configure("Accent.TButton", background=ON, foreground=TEXT,
                     padding=(14, 10), font=("Segoe UI", 10, "bold"))
        st.map("Accent.TButton", background=[("disabled", CARD), ("active", "#278a71")])
        st.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(8, 5, 8, 0))
        st.configure("TNotebook.Tab", background=CARD, foreground=MUTED,
                     padding=(26, 10), font=("Segoe UI", 10, "bold"), borderwidth=0)
        st.map("TNotebook.Tab", background=[("selected", ON), ("active", FIELD)],
               foreground=[("selected", TEXT), ("active", TEXT)])
        st.configure("TCombobox", fieldbackground=FIELD, background=FIELD, arrowcolor=TEXT, padding=5)
        st.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", TEXT)])
        st.configure("TEntry", fieldbackground=FIELD, insertcolor=TEXT, padding=6)
        st.map("TCheckbutton", background=[("active", CARD)])
        for option, value in (("background", FIELD), ("foreground", TEXT), ("selectBackground", ON)):
            self.root.option_add(f"*TCombobox*Listbox.{option}", value)

        self.url_var = tk.StringVar(value="")
        self.device_var = tk.StringVar(value="Chưa tìm thấy điện thoại")
        self.pairing_code_var = tk.StringVar(value="")
        self.transport_var = tk.StringVar(value="Tự động (USB ưu tiên)")
        self.audio_var = tk.BooleanVar(value=False)
        self.audio_device_var = tk.StringVar(value="Chưa chọn thiết bị âm thanh")
        self.resolution_var = tk.StringVar(value="854 x 480")
        self.fps_var = tk.StringVar(value="15")
        self.status_var = tk.StringVar(value="Sẵn sàng · Có thể kết nối bằng USB ADB hoặc Wi-Fi.")
        self.pair_status_var = tk.StringVar(value="Chưa ghép đôi · Nhập PIN đang hiển thị trên điện thoại.")
        self.metrics_var = tk.StringVar(value="FPS: --  ·  Bitrate: --  ·  Luồng: chờ kết nối")
        self.connection_state_var = tk.StringVar(value="● SẴN SÀNG")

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
        self.adb_manager = AdbManager()
        self.active_adb_forward: Optional[ForwardHandle] = None
        self.closing = threading.Event()
        self.lifecycle_lock = threading.RLock()
        self.qr_dialog: Optional[tk.Toplevel] = None
        self.qr_cancel_event: Optional[threading.Event] = None
        self.qr_photo: Optional[ImageTk.PhotoImage] = None
        self.qr_status_var: Optional[tk.StringVar] = None

        self.mirror_var = tk.BooleanVar(value=False)
        self.rotation = 0
        self.last_jpeg: Optional[bytes] = None
        self._build_ui()
        self._load_audio_devices()
        self._load_settings()
        # OBS cannot accept self-signed certificates: relay the video on this computer only.
        self.relay = SenderState()
        try:
            self.relay_server = make_server(self.relay, port=8770, host="127.0.0.1")
        except OSError:
            self.relay_server = make_server(self.relay, port=0, host="127.0.0.1")
        threading.Thread(target=self.relay_server.serve_forever, daemon=True).start()
        self.root.after(400, self.discover_devices)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(33, self._poll_queues)

    def _build_ui(self) -> None:
        def label(
            parent: tk.Widget, text: str = "", color: str = MUTED, size: int = 9,
            bold: bool = False, **kw: Any
        ) -> tk.Label:
            kw.setdefault("bg", CARD)
            font = kw.pop("font", ("Segoe UI", size, "bold") if bold else ("Segoe UI", size))
            return tk.Label(parent, text=text, fg=color, font=font, justify="left", anchor="w", **kw)

        def section(title: str) -> None:
            label(body, title, ACCENT, 9).pack(fill="x", pady=(14, 4))

        header = tk.Frame(self.root, bg=BG, padx=22, pady=14)
        header.pack(fill="x")
        brand = tk.Frame(header, bg=BG)
        brand.pack(side="left", fill="y")
        label(brand, "WiCam", TEXT, 22, bold=True, bg=BG).pack(anchor="w")
        label(brand, "CAMERA LINK  /  DESKTOP STUDIO", MUTED, 8, bg=BG).pack(anchor="w", pady=(1, 0))
        header_actions = tk.Frame(header, bg=BG)
        header_actions.pack(side="right")
        tk.Label(header_actions, textvariable=self.connection_state_var, bg=CARD, fg=ACCENT,
                 font=("Segoe UI", 9, "bold"), padx=13, pady=8).pack(side="left", padx=(0, 10))
        ttk.Button(header_actions, text="Kiểm tra cập nhật", command=self.check_for_updates).pack(side="left")

        footer = tk.Frame(self.root, bg=CARD, padx=18, pady=8)
        footer.pack(side="bottom", fill="x")
        label(footer, color=TEXT, textvariable=self.status_var, bg=CARD,
              wraplength=1200).pack(fill="x")

        tabs = ttk.Notebook(self.root)
        tabs.pack(fill="both", expand=True, padx=14, pady=(0, 10))
        content = tk.Frame(tabs, bg=BG, padx=8, pady=10)
        self.tabs, self.receive_tab = tabs, content
        self.usb_serial = ""
        self.send_panel = SendPanel(tabs, self.become_receiver)
        tabs.add(content, text="Nhận")
        tabs.add(self.send_panel, text="Gửi")
        side = tk.Frame(content, bg=CARD, width=350, highlightthickness=1, highlightbackground=FIELD)
        side.pack(side="left", fill="y", padx=(0, 14))
        side.pack_propagate(False)

        # Connect buttons stay pinned; settings above scroll on small or scaled screens.
        actions = tk.Frame(side, bg=CARD, padx=14, pady=10)
        actions.pack(side="bottom", fill="x")
        self.connect_button = ttk.Button(actions, text="Ghép đôi & kết nối", style="Accent.TButton", command=self.connect)
        self.connect_button.pack(fill="x", pady=(0, 6))
        self.stop_button = ttk.Button(actions, text="Ngắt kết nối", command=self.disconnect, state="disabled")
        self.stop_button.pack(fill="x")
        ttk.Button(actions, text="⇄ Đảo chiều (chuyển sang gửi)", command=self.become_sender).pack(fill="x", pady=(6, 0))

        width = int(self.root.winfo_fpixels("3.25i"))
        canvas = tk.Canvas(side, bg=CARD, width=width, highlightthickness=0)
        bar = ttk.Scrollbar(side, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        body = tk.Frame(canvas, bg=CARD, padx=14, pady=4)
        canvas.create_window((0, 0), window=body, anchor="nw", width=width)
        body.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))

        def wheel(event: tk.Event) -> None:
            if str(event.widget).startswith(str(side)) and body.winfo_height() > canvas.winfo_height():
                canvas.yview_scroll(-1 if event.delta > 0 or event.num == 4 else 1, "units")

        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.root.bind_all(sequence, wheel)

        section("1 · CHỌN ĐIỆN THOẠI")
        self.transport_combo = ttk.Combobox(body, textvariable=self.transport_var, state="readonly",
                                            values=["Tự động (USB ưu tiên)", "USB · ADB", "Wi-Fi"])
        self.transport_combo.pack(fill="x", pady=(0, 6))
        self.transport_combo.bind("<<ComboboxSelected>>", self._on_transport_changed)
        self.device_combo = ttk.Combobox(body, textvariable=self.device_var, state="readonly")
        self.device_combo.pack(fill="x", pady=(0, 6))
        self.device_combo.bind("<<ComboboxSelected>>", self._on_device_selected)
        ttk.Button(body, text="Tìm lại điện thoại", command=self.discover_devices).pack(fill="x")
        ttk.Button(body, text="Kết nối nhanh bằng QR", style="Accent.TButton", command=self.connect_by_qr).pack(fill="x", pady=(6, 0))
        if platform.system() == "Windows":
            self.adb_button = ttk.Button(body, text="Tải ADB cho USB (từ Google)", command=self.install_adb)
            self.adb_button.pack(fill="x", pady=(6, 0))

        section("2 · NHẬP PIN 6 SỐ TRÊN ĐIỆN THOẠI")
        self.pairing_entry = ttk.Entry(body, textvariable=self.pairing_code_var, font=("Consolas", 20, "bold"), justify="center")
        self.pairing_entry.pack(fill="x")
        self.pairing_entry.bind("<Return>", lambda _e: self.connect())
        wrap = width - 32
        label(body, textvariable=self.pair_status_var, wraplength=wrap).pack(fill="x", pady=4)
        label(body, "USB: bật USB debugging và bấm Cho phép trên điện thoại.", wraplength=wrap).pack(fill="x")

        section("ÂM THANH")
        self.audio_device_combo = ttk.Combobox(body, textvariable=self.audio_device_var, state="readonly")
        self.audio_device_combo.pack(fill="x", pady=(0, 4))
        self.audio_check = ttk.Checkbutton(body, text="Truyền mic điện thoại tới thiết bị này", variable=self.audio_var)
        self.audio_check.pack(anchor="w")

        section("XEM TRƯỚC (độ phân giải · FPS)")
        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x")
        self.resolution_combo = ttk.Combobox(row, textvariable=self.resolution_var, state="readonly", width=12,
                                             values=["640 x 360", "854 x 480", "960 x 540", "1280 x 720", "1920 x 1080"])
        self.resolution_combo.pack(side="left", fill="x", expand=True)
        self.fps_combo = ttk.Combobox(row, textvariable=self.fps_var, state="readonly", width=5,
                                      values=["5", "10", "15", "20", "24", "30"])
        self.fps_combo.pack(side="left", padx=(6, 0))

        section("OBS / THỦ CÔNG")
        self.copy_url_button = ttk.Button(body, text="Sao chép URL OBS (chỉ máy này)", command=self.copy_obs_url, state="disabled")
        self.copy_url_button.pack(fill="x")
        label(body, "Không tìm thấy? Nhập IP máy phát + PIN:").pack(fill="x", pady=(8, 2))
        self.url_entry = ttk.Entry(body, textvariable=self.url_var)
        self.url_entry.pack(fill="x", pady=(0, 10))

        right = tk.Frame(content, bg=BG)
        right.pack(side="left", fill="both", expand=True)
        tools = tk.Frame(right, bg=CARD, padx=12, pady=10,
                         highlightthickness=1, highlightbackground=FIELD)
        tools.pack(side="top", fill="x", pady=(0, 10))
        label(tools, "LIVE PREVIEW", ACCENT, 9, bg=CARD, bold=True).pack(side="left", padx=(0, 14))
        ttk.Button(tools, text="Chụp ảnh", command=self.save_snapshot).pack(side="left")
        ttk.Button(tools, text="Xoay 90°", command=self.rotate_preview).pack(side="left", padx=6)
        ttk.Checkbutton(tools, text="Lật gương", variable=self.mirror_var).pack(side="left", padx=4)
        ttk.Button(tools, text="Toàn màn hình · F11", command=self.toggle_fullscreen).pack(side="right")

        stage = tk.Frame(right, bg="#05080c", padx=10, pady=10,
                         highlightthickness=1, highlightbackground=FIELD)
        stage.pack(fill="both", expand=True)
        self.preview_label = tk.Label(stage, text="CHƯA CÓ TÍN HIỆU", bg="#05080c", fg=MUTED,
                                      font=("Segoe UI", 16, "bold"))
        self.preview_label.pack(fill="both", expand=True)
        self.preview_label.pack_propagate(False)
        metrics_card = tk.Frame(right, bg=CARD, padx=14, pady=9,
                                highlightthickness=1, highlightbackground=FIELD)
        metrics_card.pack(side="bottom", fill="x", pady=(10, 0))
        label(metrics_card, color=ACCENT, textvariable=self.metrics_var, bg=CARD, size=9).pack(fill="x")
        self.root.bind("<F11>", lambda _e: self.toggle_fullscreen())
        self.root.bind("<Escape>", lambda _e: self.root.attributes("-fullscreen", False))
        self.root.bind("<Control-s>", lambda _e: self.save_snapshot())

    def _show_session_challenge(self, payload: tuple[list[str], queue.Queue]) -> None:
        options, answer = payload
        dialog = tk.Toplevel(self.root)
        dialog.title("Xác minh phiên WiCam")
        dialog.configure(bg=BG)
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.protocol("WM_DELETE_WINDOW", lambda: (answer.put(None), dialog.destroy()))
        tk.Label(
            dialog,
            text="CHỌN MÃ KHÁC BIỆT",
            bg=BG, fg=ACCENT, font=("Segoe UI", 13, "bold"),
        ).pack(anchor="w", padx=18, pady=(18, 6))
        tk.Label(
            dialog,
            text=("Trên thiết bị phát, một trong bốn mã được đánh dấu ◆. "
                  "Đối chiếu cả bốn mã rồi chọn đúng mã được đánh dấu. "
                  "Nếu danh sách không trùng khớp, hãy Hủy."),
            bg=BG, fg=TEXT, justify="left", wraplength=390,
            font=("Segoe UI", 10),
        ).pack(fill="x", padx=18, pady=(0, 12))
        for index, value in enumerate(options):
            ttk.Button(
                dialog, text=value, style="Accent.TButton",
                command=lambda selected=index: (answer.put(selected), dialog.destroy()),
            ).pack(fill="x", padx=18, pady=4)
        ttk.Button(
            dialog, text="Hủy xác minh", command=lambda: (answer.put(None), dialog.destroy()),
        ).pack(fill="x", padx=18, pady=(10, 18))
        dialog.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - dialog.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{max(0, x)}+{max(0, y)}")

    def toggle_fullscreen(self) -> None:
        self.root.attributes("-fullscreen", not self.root.attributes("-fullscreen"))

    def rotate_preview(self) -> None:
        self.rotation = (self.rotation + 90) % 360

    def _transform(self, image: Image.Image) -> Image.Image:
        if self.rotation:
            image = image.rotate(-self.rotation, expand=True)
        if self.mirror_var.get():
            image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        return image

    def save_snapshot(self) -> None:
        jpeg = self.last_jpeg
        if not (self.running and jpeg):
            self.status_var.set("Chưa có hình để chụp.")
            return
        try:
            folder = Path.home() / "Pictures" / "WiCam"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"wicam-{time.strftime('%Y%m%d-%H%M%S')}.jpg"
            self._transform(Image.open(io.BytesIO(jpeg))).save(path, quality=95)
            self.status_var.set(f"Đã lưu ảnh: {path}")
        except OSError as error:
            self.status_var.set(f"Không lưu được ảnh: {error}")

    def install_adb(self) -> None:
        if not messagebox.askyesno("Tải ADB", "Tải Android SDK Platform-Tools từ dl.google.com vào thư mục WiCam?\n"
                                   "Tiếp tục nghĩa là bạn đồng ý với điều khoản Android SDK của Google."):
            return
        self.adb_button.configure(state="disabled")
        self.status_var.set("Đang tải ADB...")

        def worker() -> None:
            try:
                download_platform_tools()
                self.messages.put(("adb_ready", "Đã cài ADB."))
            except Exception as error:
                self.messages.put(("adb_ready", f"Không tải được ADB: {error}"))
        threading.Thread(target=worker, daemon=True).start()

    def _load_settings(self) -> None:
        try:
            data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            for name in ("transport", "resolution", "fps", "audio_device", "audio", "mirror"):
                variable = getattr(self, f"{name}_var")
                if name in data and (name != "audio_device" or data[name] in self.output_devices):
                    variable.set(data[name])
            self.rotation = int(data.get("rotation", 0)) % 360
        except (OSError, ValueError, TypeError, AttributeError, tk.TclError):
            pass

    def _save_settings(self) -> None:
        data = {name: getattr(self, f"{name}_var").get()
                for name in ("transport", "resolution", "fps", "audio_device", "audio", "mirror")}
        data["rotation"] = self.rotation
        try:
            SETTINGS_PATH.write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            pass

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

    def _on_transport_changed(self, _event: object = None) -> None:
        self.selected_device = None
        self.discovered = {}
        self.device_var.set("Hãy tìm thiết bị theo phương thức mới")
        self.device_combo.configure(values=[])
        self.pairing_code_var.set("")
        self.pair_status_var.set("Chọn Tìm điện thoại để quét theo phương thức vừa chọn.")

    def check_for_updates(self) -> None:
        self.status_var.set("Đang kiểm tra bản cập nhật...")
        def worker() -> None:
            try:
                info = check_latest()
                self.messages.put(("update", info))
            except Exception as exc:
                self.messages.put(("update_error", str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def discover_devices(self) -> None:
        if getattr(self, "_discovering", False):
            return
        self._discovering = True
        mode = self.transport_var.get()
        self.device_var.set("Đang tìm thiết bị...")
        self.device_combo.configure(values=["Đang tìm thiết bị..."])
        def run(selected: str) -> None:
            try:
                self._discover_worker(selected)
            except Exception as error:
                self.messages.put(("devices", {"items": {}, "mode": selected, "problems": [str(error)]}))
            finally:
                self._discovering = False

        threading.Thread(
            target=run, args=(mode,), daemon=True,
            name="WiCam-device-discovery",
        ).start()

    def _discover_worker(self, mode: str) -> None:
        found: dict[str, dict[str, Any]] = {}
        problems: list[str] = []
        pending_usb: list[tuple[str, dict[str, Any]]] = []
        if mode in ("Tự động (USB ưu tiên)", "USB · ADB"):
            try:
                usb_devices = self.adb_manager.list_usb_devices()
                # Prefer authorized USB devices. In Auto mode, defer unauthorized
                # entries until after Wi-Fi so a stale RSA prompt cannot hide Wi-Fi.
                usb_devices.sort(key=lambda item: (item.state != "device", item.label.casefold()))
                for device in usb_devices:
                    label = device.label
                    item = {
                        "transport": "usb",
                        "serial": device.serial,
                        "state": device.state,
                        "name": device.model or device.product or "Android USB",
                        "ip": "USB / ADB",
                    }
                    if device.state == "device" or mode == "USB · ADB":
                        found[label] = item
                    else:
                        pending_usb.append((label, item))
            except AdbError as error:
                problems.append(str(error))

        if mode in ("Tự động (USB ưu tiên)", "Wi-Fi"):
            sock: Optional[socket.socket] = None
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                sock.settimeout(0.25)
                sock.bind(("", 0))
                deadline = time.monotonic() + 2.5
                targets = {"255.255.255.255"}
                try:
                    for entry in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                        targets.add(entry[4][0].rsplit(".", 1)[0] + ".255")
                except OSError:
                    pass
                next_send = 0.0
                while time.monotonic() < deadline:
                    now = time.monotonic()
                    if now >= next_send:
                        for target in targets:
                            try:
                                sock.sendto(DISCOVERY_REQUEST, (target, DISCOVERY_PORT))
                            except OSError:
                                pass
                        next_send = now + 0.45
                    try:
                        payload, address = sock.recvfrom(4096)
                        data = json.loads(payload.decode("utf-8", errors="replace"))
                        if isinstance(data, dict) and data.get("app") == "WiCam" and data.get("base_url"):
                            data.setdefault("ip", address[0])
                            label = f"Wi-Fi · {data.get('name') or address[0]}"
                            data["transport"] = "wifi"
                            found[label] = data
                    except socket.timeout:
                        continue
                    except (ValueError, UnicodeDecodeError):
                        continue
            except OSError as error:
                problems.append(f"Wi-Fi discovery: {error}")
            finally:
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass

        for label, item in pending_usb:
            found[label] = item
        self.messages.put(("devices", {"items": found, "mode": mode, "problems": problems}))

    def _on_device_selected(self, _event: object = None) -> None:
        device = self.discovered.get(self.device_var.get())
        if device:
            self.selected_device = device
            self.pairing_code_var.set("")
            self.url_var.set("")
            self.browser_url = ""
            self.paired_audio_url = ""
            self.copy_url_button.configure(state="disabled")
            if device.get("transport") == "usb":
                if device.get("state") == "device":
                    self.pair_status_var.set("Đã nhận diện USB · ADB sẽ tạo cổng riêng khi ghép đôi.")
                    self.status_var.set("USB sẵn sàng. Nhập PIN trên điện thoại; không cần chung Wi-Fi.")
                else:
                    self.pair_status_var.set(f"Thiết bị USB chưa sẵn sàng: {device.get('state')}.")
                    self.status_var.set("Mở khóa điện thoại và chấp nhận hộp thoại USB debugging/RSA.")
            else:
                self.pair_status_var.set(f"Đã chọn {device.get('name')} · nhập PIN đang hiển thị trên điện thoại.")
                self.status_var.set(f"Đã chọn {device.get('name')} · {device.get('ip')}. PIN sẽ được xác thực trước khi nhận video.")

    def connect_by_qr(self) -> None:
        if self.running or self.connecting:
            return
        device = self.selected_device
        if not device:
            messagebox.showinfo("Chưa chọn điện thoại", "Hãy tìm và chọn điện thoại WiCam trước.")
            return
        if device.get("transport") != "wifi":
            messagebox.showinfo(
                "QR cần kết nối Wi-Fi",
                "QR Connect hiện dùng địa chỉ LAN. Với USB ADB, tiếp tục dùng PIN và bốn mã xác minh như trước.",
            )
            return
        fingerprint = str(device.get("tls_fingerprint") or device.get("device_id") or "").lower()
        if not re.fullmatch(r"[0-9a-f]{64}", fingerprint):
            messagebox.showerror(
                "Điện thoại chưa hỗ trợ QR Connect",
                "Thiết bị không cung cấp danh tính Connect Core. Hãy cập nhật APK WiCam Android tương ứng hoặc dùng ghép đôi PIN cũ.",
            )
            return
        try:
            width, height = (int(part.strip()) for part in self.resolution_var.get().split("x"))
            preview_fps = int(self.fps_var.get())
            if width <= 0 or height <= 0 or not 1 <= preview_fps <= 60:
                raise ValueError
            base_url = str(device.get("base_url") or "").rstrip("/")
            parsed = urllib.parse.urlsplit(base_url)
            host = str(device.get("ip") or parsed.hostname or "")
            port = int(device.get("port") or parsed.port or 8765)
            desktop = create_desktop_identity()
            invite = create_invite(host=host, port=port, tls_fingerprint=fingerprint, desktop_identity=desktop)
            qr_image = make_qr_image(invite, box_size=7)
        except Exception as error:
            messagebox.showerror("Không tạo được mã QR", str(error))
            return

        dialog = tk.Toplevel(self.root)
        dialog.title("WiCam Connect · Quét QR")
        dialog.configure(bg=BG)
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()
        tk.Label(dialog, text="QUÉT ĐỂ KẾT NỐI", bg=BG, fg=ACCENT,
                 font=("Segoe UI", 13, "bold")).pack(padx=20, pady=(18, 6))
        tk.Label(dialog, text=f"Mở WiCam trên điện thoại và chọn ‘Quét QR từ WiCam PC’.\nThiết bị: {device.get('name') or host}",
                 bg=BG, fg=TEXT, justify="center", wraplength=340,
                 font=("Segoe UI", 10)).pack(padx=18, pady=(0, 10))
        qr_image = qr_image.resize((294, 294), Image.Resampling.NEAREST)
        self.qr_photo = ImageTk.PhotoImage(qr_image)
        tk.Label(dialog, image=self.qr_photo, bg="white", padx=8, pady=8).pack(padx=18, pady=4)
        state = tk.StringVar(value="Đang chờ xác nhận từ điện thoại…")
        self.qr_status_var = state
        tk.Label(dialog, textvariable=state, bg=BG, fg=MUTED,
                 font=("Segoe UI", 9)).pack(padx=18, pady=8)
        ttk.Button(dialog, text="Hủy lời mời", command=lambda: self._cancel_qr_pairing(dialog)).pack(fill="x", padx=18, pady=(0, 18))
        self.qr_dialog = dialog
        self.qr_cancel_event = threading.Event()
        dialog.protocol("WM_DELETE_WINDOW", lambda: self._cancel_qr_pairing(dialog))

        audio_device: Optional[int] = self.output_devices.get(self.audio_device_var.get())
        if audio_device is None and self.output_devices:
            audio_device = next(iter(self.output_devices.values()))
        self.connecting = True
        self.connection_state_var.set("● CHỜ QUÉT QR")
        self.connect_button.configure(state="disabled", text="Đang ghép đôi QR…")
        self.pair_status_var.set("Quét mã QR bằng WiCam Android, xác nhận tên máy tính rồi đối chiếu bốn mã phiên.")
        self.status_var.set("Lời mời QR dùng một lần, hết hạn sau 120 giây. Chưa truyền media.")
        threading.Thread(
            target=self._pair_worker,
            args=(device.copy(), None, width, height, preview_fps, audio_device),
            kwargs={"qr_ticket": invite.ticket, "expected_fingerprint": invite.tls_fingerprint,
                    "qr_cancel_event": self.qr_cancel_event},
            daemon=True,
            name="WiCam-qr-pairing",
        ).start()

    def _cancel_qr_pairing(self, dialog: tk.Toplevel) -> None:
        if self.qr_cancel_event:
            self.qr_cancel_event.set()
        try:
            if dialog.winfo_exists():
                dialog.grab_release()
                dialog.destroy()
        except tk.TclError:
            pass
        if self.qr_dialog is dialog:
            self.qr_dialog = None
        self.qr_photo = None
        if self.connecting and not self.running:
            self.connecting = False
            self.connect_button.configure(state="normal", text="Ghép đôi & kết nối")
            self.connection_state_var.set("● SẴN SÀNG")
            self.pair_status_var.set("Đã hủy lời mời QR.")

    def _close_qr_dialog(self) -> None:
        dialog, self.qr_dialog = self.qr_dialog, None
        if dialog is not None:
            try:
                if dialog.winfo_exists():
                    dialog.grab_release()
                    dialog.destroy()
            except tk.TclError:
                pass
        self.qr_photo = None
        self.qr_status_var = None

    def copy_obs_url(self) -> None:
        browser_url = self.browser_url
        if not browser_url:
            video_url = self.url_var.get().strip()
            parts = urllib.parse.urlsplit(video_url)
            if parts.scheme == "https" and parts.netloc and "token=" in parts.query and parts.path in ("/", "/index.html", "/video"):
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

        audio_device: Optional[int] = self.output_devices.get(self.audio_device_var.get())
        if self.audio_var.get():
            if sd is None:
                messagebox.showerror("Thiếu thành phần âm thanh", "Cài lại thư viện bằng install.bat.")
                return
            if audio_device is None:
                messagebox.showerror("Chưa chọn thiết bị âm thanh", "Chọn CABLE Input nếu muốn đưa microphone điện thoại vào Discord/Zoom.")
                return
        elif audio_device is None and self.output_devices:
            # Keep a default output available for a phone that is already in Audio Only mode.
            audio_device = next(iter(self.output_devices.values()))

        code_text = self.pairing_code_var.get().strip()
        if code_text:
            device = self.selected_device
            typed = self.url_var.get().strip()
            address = re.fullmatch(r"(?:https?://)?((?:\d{1,3}\.){3}\d{1,3})(?::8765)?/?", typed)
            if address:  # typed IP wins over discovery
                device = {"transport": "wifi", "base_url": f"https://{address[1]}:8765", "name": address[1]}
            if not device:
                messagebox.showerror("Chưa chọn điện thoại", "Hãy tìm và chọn điện thoại USB hoặc Wi-Fi trước khi nhập PIN.")
                return
            if device.get("transport") == "usb" and device.get("state") != "device":
                usb_state = str(device.get("state") or "unknown")
                if usb_state == "unauthorized":
                    detail = "Mở khóa điện thoại, bật USB debugging và chấp nhận hộp thoại RSA. Sau đó tìm thiết bị lại."
                elif usb_state == "offline":
                    detail = "Thiết bị đang offline. Rút/cắm lại cáp, mở khóa điện thoại và chạy adb devices -l để kiểm tra."
                else:
                    detail = f"ADB đang báo trạng thái '{usb_state}'. Kiểm tra cáp, driver USB và USB debugging."
                messagebox.showerror("USB chưa sẵn sàng", detail)
                return
            try:
                code = normalize_pairing_code(code_text)
            except ValueError as error:
                messagebox.showerror("Mã ghép đôi không hợp lệ", str(error))
                return
            self.connecting = True
            self.connection_state_var.set("● ĐANG GHÉP ĐÔI")
            self.connect_button.configure(state="disabled", text="Đang xác thực PIN…")
            self.pair_status_var.set("Đang chuẩn bị kết nối và xác thực PIN…")
            transport_label = "USB · ADB" if device.get("transport") == "usb" else "Wi-Fi"
            self.status_var.set(f"Đang ghép đôi qua {transport_label}. Giao diện vẫn hoạt động.")
            threading.Thread(
                target=self._pair_worker,
                args=(device.copy(), code, width, height, preview_fps, audio_device),
                daemon=True,
                name="WiCam-pairing",
            ).start()
            return

        url = self.url_var.get().strip()
        parsed = urllib.parse.urlsplit(url)
        valid_manual = parsed.scheme == "https" and bool(parsed.netloc) and "token=" in parsed.query and parsed.path in ("/", "/index.html", "/video")
        if not valid_manual:
            messagebox.showerror("Chưa có mã ghép đôi", "Chọn thiết bị USB ADB hoặc Wi-Fi, nhập PIN 6 số và hoàn tất xác minh mã phiên.")
            return
        browser_url = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "/", parsed.query, ""))
        video_url = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "/video", parsed.query, ""))
        audio_url = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "/audio", parsed.query, ""))
        messagebox.showwarning(
            "Cần xác minh phiên mới",
            "Kết nối bằng URL token trực tiếp đã bị vô hiệu hóa trong 1.6.4. "
            "Hãy chọn thiết bị, nhập PIN và hoàn tất thử thách 4 mã để xác minh cả Wi-Fi lẫn USB.",
        )

    def _pair_worker(
        self, device: dict[str, Any], code: Optional[str], width: int, height: int,
        preview_fps: int, audio_device: Optional[int], *, qr_ticket: Optional[str] = None,
        expected_fingerprint: Optional[str] = None,
        qr_cancel_event: Optional[threading.Event] = None
    ) -> None:
        forward_handle: Optional[ForwardHandle] = None
        try:
            if device.get("transport") == "usb":
                serial = str(device.get("serial") or "")
                forward_handle = self.adb_manager.create_wicam_forward(serial)
                if self.closing.is_set():
                    self.adb_manager.release_forward(forward_handle)
                    forward_handle = None
                    return
                base_url = forward_handle.base_url
                transport_label = "USB · ADB"
            else:
                base_url = str(device.get("base_url") or "").rstrip("/")
                if not base_url:
                    raise RuntimeError("Thiết bị Wi-Fi không có địa chỉ máy chủ hợp lệ. Hãy tìm điện thoại lại.")
                transport_label = "Wi-Fi"

            certificate = net.fetch_cert(base_url)
            if expected_fingerprint and fingerprint_hex(certificate) != expected_fingerprint:
                raise RuntimeError("Dấu vân tay TLS không khớp mã QR. Hãy hủy kết nối và tạo QR mới từ đúng điện thoại.")
            net.pin(certificate)
            health_url = base_url.rstrip("/") + "/health"
            health_request = urllib.request.Request(
                health_url,
                headers={"User-Agent": "WiCam-Windows/1.6.4", "Cache-Control": "no-store"},
            )
            health: Optional[dict[str, Any]] = None
            health_last_error = "chưa có phản hồi"
            health_deadline = time.monotonic() + 8.0
            while time.monotonic() < health_deadline and not self.closing.is_set():
                try:
                    with net.open(health_request, timeout=1.5) as health_response:
                        candidate = json.loads(health_response.read(2048).decode("utf-8"))
                    if candidate.get("app") == "WiCam" and candidate.get("ready") is True:
                        health = candidate
                        break
                    health_last_error = "máy chủ Android chưa báo ready"
                except urllib.error.HTTPError as health_error:
                    if health_error.code == 404:
                        raise RuntimeError("APK Android chưa có endpoint /health. Hãy cài APK có hỗ trợ USB ADB và endpoint kiểm tra kết nối.") from health_error
                    health_last_error = f"HTTP {health_error.code}"
                except (urllib.error.URLError, TimeoutError, ValueError) as health_error:
                    health_last_error = str(getattr(health_error, "reason", health_error))
                if self.closing.wait(0.4):
                    return
            if self.closing.is_set():
                return
            if health is None:
                raise RuntimeError(
                    f"Không thấy máy chủ WiCam sẵn sàng sau 8 giây ({health_last_error}). "
                    "Giữ WiCam Android đang phát rồi thử lại."
                )
            preflight_media_mode = str(health.get("media_mode") or "video_audio")
            if preflight_media_mode == "audio_only" and audio_device is None:
                raise RuntimeError(
                    "Điện thoại đang ở chế độ chỉ âm thanh nhưng máy tính chưa có thiết bị output khả dụng. "
                    "Chọn/cài thiết bị phát âm thanh rồi kết nối lại; PIN chưa bị sử dụng."
                )

            if qr_ticket:
                approval_url = base_url.rstrip("/") + "/qr/status?" + urllib.parse.urlencode({"ticket": qr_ticket})
                approval_request = urllib.request.Request(
                    approval_url,
                    headers={"User-Agent": "WiCam-Windows/1.6.4", "Cache-Control": "no-store"},
                )
                approval_deadline = time.monotonic() + 120.0
                approved = False
                self.messages.put(("qr_wait", "Đang chờ bạn quét QR và xác nhận trên điện thoại…"))
                while time.monotonic() < approval_deadline and not self.closing.is_set():
                    if qr_cancel_event is not None and qr_cancel_event.is_set():
                        raise RuntimeError("Đã hủy lời mời QR.")
                    try:
                        with net.open(approval_request, timeout=2.0) as approval_response:
                            approval_data = json.loads(approval_response.read(1024).decode("utf-8"))
                        if approval_data.get("approved") is True:
                            approved = True
                            break
                    except (urllib.error.URLError, TimeoutError, ValueError):
                        # The service may be restarting; retry until the short invitation expires.
                        pass
                    if self.closing.wait(0.4):
                        return
                if not approved:
                    raise RuntimeError("QR chưa được xác nhận hoặc đã hết hạn. Hãy tạo mã mới và thử lại.")
                self.messages.put(("qr_wait", "Đã xác nhận QR. Đang kiểm tra danh tính và mã phiên…"))

            nonce = secrets.token_hex(16)
            local_challenge = build_session_challenge(certificate, nonce)
            challenge_url = base_url.rstrip("/") + "/challenge?" + urllib.parse.urlencode({"nonce": nonce})
            with net.open(challenge_url, timeout=6) as challenge_response:
                challenge_payload = json.loads(challenge_response.read(4096).decode("utf-8"))
            remote_options = challenge_payload.get("options")
            if remote_options != list(local_challenge.options):
                raise RuntimeError(
                    "Bộ mã phiên không trùng với chứng chỉ TLS đã nhận. Có thể bạn đang kết nối nhầm thiết bị "
                    "hoặc có người can thiệp đường truyền. Hãy hủy kết nối và thử lại."
                )
            answer: queue.Queue[Optional[int]] = queue.Queue()
            self.messages.put(("security_challenge", (list(local_challenge.options), answer)))
            while answer.empty():
                if self.closing.wait(0.1):
                    return
            selected = answer.get()
            if selected is None:
                raise RuntimeError("Đã hủy xác minh mã phiên.")
            verify_url = base_url.rstrip("/") + "/challenge/verify?" + urllib.parse.urlencode({
                "nonce": nonce, "choice": selected,
            })
            with net.open(verify_url, timeout=5) as verify_response:
                if verify_response.status != 200:
                    raise RuntimeError("Mã được chọn không khớp với mã đã đánh dấu trên thiết bị phát.")
            if qr_ticket:
                pair_url = base_url.rstrip("/") + "/pair/qr?" + urllib.parse.urlencode({"ticket": qr_ticket, "nonce": nonce})
            else:
                if code is None:
                    raise RuntimeError("Thiếu PIN ghép đôi.")
                pair_url = make_pair_url(base_url, code, nonce)

            request = urllib.request.Request(
                pair_url,
                headers={"User-Agent": "WiCam-Windows/1.6.4", "Cache-Control": "no-store"},
            )
            with net.open(request, timeout=6) as response:
                payload = json.loads(response.read(8192).decode("utf-8"))
            endpoints = parse_pair_response(payload, base_url)
            media_mode = endpoints.get("media_mode", "video_audio")
            if media_mode == "audio_only" and audio_device is None:
                raise RuntimeError("Không có thiết bị output để nhận Audio Only.")
            with self.lifecycle_lock:
                if self.closing.is_set():
                    return
                self.messages.put(("paired", {
                    **endpoints,
                    "device": str(payload.get("device") or device.get("name") or "Điện thoại WiCam"),
                    "width": width,
                    "height": height,
                    "preview_fps": preview_fps,
                    "audio_device": audio_device,
                    "media_mode": media_mode,
                    "adb_forward": forward_handle,
                    "transport_label": transport_label,
                }))
                # Ownership transfers to the UI/client until disconnect or app exit.
                forward_handle = None
        except urllib.error.HTTPError as error:
            try:
                error.close()
            except Exception:
                pass
            if qr_cancel_event is not None and qr_cancel_event.is_set():
                return
            if error.code == 403:
                message = (
                    "Lời mời QR đã hết hạn, đã dùng hoặc chưa được xác nhận. Hãy tạo mã mới."
                    if qr_ticket else
                    "PIN không hợp lệ, đã dùng, hết hạn hoặc đang tạm khóa. Kiểm tra PIN mới trên điện thoại."
                )
            else:
                message = f"Điện thoại trả về HTTP {error.code}."
            self.messages.put(("pair_error", message))
        except urllib.error.URLError as error:
            reason = getattr(error, "reason", error)
            if device.get("transport") == "usb":
                advice = "Kiểm tra APK đang phát, ADB USB debugging/RSA và thử rút/cắm lại cáp."
            else:
                advice = "Kiểm tra cùng Wi-Fi, IP và quyền mạng/firewall."
            self.messages.put(("pair_error", f"Không kết nối được tới điện thoại ({reason}). {advice}"))
        except Exception as error:
            if qr_cancel_event is not None and qr_cancel_event.is_set():
                return
            self.messages.put(("pair_error", f"Không ghép đôi được: {error}"))
        finally:
            if forward_handle is not None:
                self.adb_manager.release_forward(forward_handle)

    def _start_streams(
        self, video_url: str, audio_url: str, browser_url: str,
        width: int, height: int, preview_fps: int, audio_device: Optional[int],
        connection_label: str = "Wi-Fi", media_mode: str = "video_audio"
    ) -> None:
        audio_only = media_mode == "audio_only"
        self.url_var.set(video_url)
        self.browser_url = (
            f"http://127.0.0.1:{self.relay_server.server_address[1]}/?token={self.relay.token}"
            if video_url else ""
        )
        self.paired_audio_url = audio_url
        self.pairing_code_var.set("")
        self.copy_url_button.configure(state="normal" if video_url else "disabled")
        self.pair_status_var.set(
            "ĐÃ GHÉP ĐÔI · CHỈ ÂM THANH" if audio_only
            else "ĐÃ GHÉP ĐÔI · PIN đã được xác thực và sử dụng một lần."
        )
        video_stop_event = threading.Event()
        self.stop_event = video_stop_event
        audio_stop_event = threading.Event()
        self.audio_stop_event = audio_stop_event
        self.running = True
        self.connection_state_var.set("● ĐANG PHÁT ÂM THANH" if audio_only else "● ĐANG KẾT NỐI")
        self.connect_button.configure(state="disabled", text="Đang nhận âm thanh…" if audio_only else "Đang kết nối…")
        self.stop_button.configure(state="normal")
        self.status_var.set(
            f"Đang nhận microphone qua {connection_label}. Không truyền hình ảnh."
            if audio_only else f"PIN hợp lệ. Đang mở luồng video qua {connection_label}…"
        )
        self.metrics_var.set("AUDIO ONLY · Không có luồng hình ảnh" if audio_only else "FPS: đo trong 1 giây đầu  ·  Bitrate: đo trong 1 giây đầu")
        if video_url:
            self.worker = threading.Thread(
                target=self._stream_worker,
                args=(video_url, width, height, preview_fps, video_stop_event),
                daemon=True,
                name="WiCam-video",
            )
            self.worker.start()
            parts = urllib.parse.urlsplit(video_url)
        else:
            parts = urllib.parse.urlsplit(audio_url)
            self.preview_label.configure(image="", text="CHỈ CÓ ÂM THANH", fg=ACCENT)
        self.peer = (f"https://{parts.netloc}", urllib.parse.parse_qs(parts.query)["token"][0])
        if self.active_adb_forward is not None:
            self.usb_serial = self.active_adb_forward.serial
        threading.Thread(target=self._session_worker, args=(*self.peer, video_stop_event), daemon=True).start()
        if audio_device is not None and (self.audio_var.get() or audio_only):
            self.audio_worker = threading.Thread(
                target=self._audio_worker,
                args=(audio_url, audio_device, audio_stop_event),
                daemon=True,
                name="WiCam-audio",
            )
            self.audio_worker.start()

    def _session_worker(self, base: str, token: str, stop_event: threading.Event) -> None:
        """Notice when the sending device asks to swap roles."""
        while not stop_event.wait(1.0):
            try:
                with net.open(f"{base}/session?token={token}", timeout=3) as response:
                    if json.loads(response.read(256)).get("swap"):
                        self.messages.put(("swap", stop_event))
            except (OSError, ValueError, RuntimeError):
                pass

    def become_sender(self) -> None:
        if not self.running:
            self.status_var.set("Hãy kết nối trước, rồi mới đảo chiều được.")
            return
        base, token = self.peer
        self.send_panel.stop()
        self.tabs.select(self.send_panel)
        self.send_panel.toggle()
        sender = self.send_panel.sender
        if sender is None:  # camera failed: keep receiving
            return
        query = {"token": token, "peer": sender.state.token, "port": sender.server.server_address[1],
                 "fp": hashlib.sha256(ssl.PEM_cert_to_DER_cert(
                     (Path.home() / ".wicam-tls" / "cert.pem").read_text())).hexdigest()}
        try:
            if base.startswith("https://127.0.0.1:") and self.usb_serial:
                self.adb_manager.reverse(self.usb_serial, 8767, 8765)
                query.update(host="127.0.0.1", port=8767)
            net.open(f"{base}/switch?{urllib.parse.urlencode(query)}", timeout=5).close()
        except (OSError, RuntimeError, AdbError) as error:
            self.send_panel.stop()
            self.tabs.select(self.receive_tab)
            self.status_var.set(f"Không đảo chiều được (máy kia cần mở WiCam): {error}")
            return
        self.disconnect()

    def become_receiver(self, peer: tuple[str, str, str]) -> None:
        """The former viewer now sends; connect to it without a new PIN."""
        base, token, fingerprint = peer
        self.send_panel.stop()
        self.tabs.select(self.receive_tab)
        try:
            if base.startswith("https://127.0.0.1:") and self.usb_serial:
                self.active_adb_forward = self.adb_manager.create_wicam_forward(self.usb_serial)
                base = self.active_adb_forward.base_url
            certificate = net.fetch_cert(base)
            if hashlib.sha256(certificate).hexdigest() != fingerprint:
                raise RuntimeError("Chứng chỉ không khớp.")
            net.pin(certificate)
            width, height = (int(v) for v in self.resolution_var.get().split("x"))
            device = self.output_devices.get(self.audio_device_var.get()) if self.audio_var.get() else None
            urls = [f"{base}/{path}?token={token}" for path in ("video", "audio", "")]
            self._start_streams(*urls, width, height, int(self.fps_var.get()), device)
        except Exception as error:
            self.status_var.set(f"Không chuyển sang nhận được: {error}")

    def disconnect(self) -> None:
        self.stop_event.set()
        self.audio_stop_event.set()
        self._close_audio_response()
        self._release_stream_reader()
        self.connection_state_var.set("● ĐANG NGẮT")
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
                        self.last_jpeg = jpeg
                        self.relay.publish(jpeg)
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
                    if isinstance(error, urllib.error.HTTPError) and error.code == 401:
                        self.messages.put(("error", "Phiên ghép đôi đã hết hạn (app điện thoại khởi động lại). Hãy ghép đôi lại."))
                        break
                    forward = self.active_adb_forward
                    if forward is not None:
                        self.adb_manager.restore_forward(forward)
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
                request = urllib.request.Request(url, headers={"User-Agent": "WiCam-Windows/1.6.4"})
                response = net.open(request, timeout=3)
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
            self._process_queues()
        except Exception as error:
            self.status_var.set(f"Lỗi giao diện: {error}")
        finally:
            self.root.after(33, self._poll_queues)

    def _process_queues(self) -> None:
        try:
            while True:
                kind, message = self.messages.get_nowait()
                if kind == "update":
                    info = message
                    if info.available:
                        if messagebox.askyesno("WiCam Update", f"Có phiên bản {info.latest_version}. Mở trang tải chính thức?"):
                            webbrowser.open(info.release_url)
                        self.status_var.set(f"Có bản cập nhật: {info.latest_version}")
                    else:
                        self.status_var.set("WiCam đang ở phiên bản mới nhất.")
                elif kind == "swap":
                    if message is self.stop_event and self.running:
                        self.become_sender()
                elif kind == "security_challenge":
                    self._show_session_challenge(message)
                elif kind == "qr_wait":
                    self.pair_status_var.set(str(message))
                    if self.qr_status_var is not None:
                        self.qr_status_var.set(str(message))
                elif kind == "adb_ready":
                    self.status_var.set(str(message))
                    self.adb_button.configure(state="normal")
                    self.discover_devices()
                elif kind == "update_error":
                    self.status_var.set(f"Không kiểm tra được cập nhật: {message}")
                elif kind == "status":
                    text = str(message)
                    if "Đã nhận MJPEG" in text:
                        self.connection_state_var.set("● ĐANG PHÁT")
                    elif "Mất luồng video" in text:
                        self.connection_state_var.set("● ĐANG KẾT NỐI LẠI")
                    self.status_var.set(text)
                elif kind == "paired":
                    self._close_qr_dialog()
                    self.connecting = False
                    self.connect_button.configure(state="disabled", text="Đã ghép đôi · đang kết nối")
                    data = message
                    self.active_adb_forward = data.get("adb_forward")
                    if data.get("media_mode") == "audio_only":
                        self.audio_var.set(True)
                    self._start_streams(
                        data["video_url"], data["audio_url"], data["browser_url"],
                        int(data["width"]), int(data["height"]), int(data["preview_fps"]),
                        data["audio_device"], str(data.get("transport_label") or "Wi-Fi"),
                        str(data.get("media_mode") or "video_audio")
                    )
                    self.pair_status_var.set(f"ĐÃ GHÉP ĐÔI · {data['device']} · {data.get('transport_label', 'Wi-Fi')}.")
                elif kind == "pair_error":
                    self._close_qr_dialog()
                    self.connecting = False
                    self.connection_state_var.set("● SẴN SÀNG")
                    self.connect_button.configure(state="normal", text="Ghép đôi & kết nối")
                    self.pair_status_var.set("Ghép đôi thất bại · kiểm tra PIN, thiết bị và phương thức kết nối.")
                    self.status_var.set(str(message))
                    messagebox.showerror("Ghép đôi thất bại", str(message))
                elif kind == "metrics":
                    if self.running:
                        self.connect_button.configure(state="disabled", text="Đang nhận hình")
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
                    if self.running or self.connecting:
                        continue  # a late discovery result must not disturb a live session
                    result = message
                    self.discovered = result["items"]
                    names = list(self.discovered)
                    self.device_combo.configure(values=names)
                    if names:
                        self.device_var.set(names[0])
                        self._on_device_selected()
                        usb_count = sum(1 for item in self.discovered.values() if item.get("transport") == "usb" and item.get("state") == "device")
                        usb_waiting = sum(1 for item in self.discovered.values() if item.get("transport") == "usb" and item.get("state") != "device")
                        wifi_count = sum(1 for item in self.discovered.values() if item.get("transport") == "wifi")
                        status = f"Tìm thấy {len(names)} thiết bị · USB sẵn sàng: {usb_count} · cần cấp quyền: {usb_waiting} · Wi-Fi: {wifi_count}."
                        if result.get("problems") and usb_count == 0 and wifi_count:
                            status += " USB ADB chưa sẵn sàng; Wi-Fi vẫn dùng được."
                        self.status_var.set(status)
                    else:
                        self.device_var.set("Không tìm thấy điện thoại")
                        self.device_combo.configure(values=["Không tìm thấy điện thoại"])
                        extra = " | ".join(result.get("problems", []))
                        if result.get("mode") == "USB · ADB":
                            base_message = "Không tìm thấy thiết bị USB ADB. Bật USB debugging, mở khóa điện thoại và chấp nhận RSA."
                        elif result.get("mode") == "Wi-Fi":
                            base_message = "Không tìm thấy điện thoại Wi-Fi. Kiểm tra cùng mạng và AP/client isolation."
                        else:
                            base_message = "Không tìm thấy điện thoại USB hoặc Wi-Fi."
                        self.status_var.set(base_message + (" · " + extra if extra else ""))
                elif kind == "stopped":
                    self.connection_state_var.set("● SẴN SÀNG")
                    self.adb_manager.release_forward(self.active_adb_forward)
                    self.active_adb_forward = None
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
            image = self._transform(Image.fromarray(frame))
            max_width = max(320, self.preview_label.winfo_width() - 24)
            max_height = max(220, self.preview_label.winfo_height() - 24)
            image.thumbnail((max_width, max_height), Image.Resampling.BILINEAR)
            self.photo = ImageTk.PhotoImage(image)
            self.preview_label.configure(image=self.photo, text="")

    def close(self) -> None:
        self._save_settings()
        self.send_panel.stop()
        self.relay.running = False
        threading.Thread(target=self.relay_server.shutdown, daemon=True).start()
        with self.lifecycle_lock:
            self.closing.set()
            self.stop_event.set()
            self.audio_stop_event.set()
            self._close_audio_response()
            self._release_stream_reader()
            self.adb_manager.release_forward(self.active_adb_forward)
            self.active_adb_forward = None
            self.adb_manager.release_all()
        self.root.after(150, self.root.destroy)


def main() -> None:
    if platform.system() == "Windows":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # sharp text on scaled displays
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    WiCamClient(root)
    root.mainloop()


if __name__ == "__main__":
    main()
