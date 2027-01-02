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
from video_utils import fit_frame, save_snapshot_frame
from ui_theme import BG, CARD, FIELD, TEXT, MUTED, ACCENT, ON, configure_ttk_theme, rounded_surface
from mjpeg_reader import MjpegStreamReader
from connection_utils import make_pair_url, normalize_pairing_code, parse_pair_response
from security_challenge import build_session_challenge
from connect_core import create_desktop_identity, create_invite, fingerprint_hex, make_qr_image
from device_trust import DeviceTrustStore
from security_monitor import PeerSecurityMonitor
from adb_transport import AdbError, AdbManager, ForwardHandle, download_platform_tools
from i18n import LANGUAGES, translate
from webrtc_receiver import AIORTC_AVAILABLE, LocalWebRtcReceiver
from update_checker import check_latest, CURRENT_VERSION, RELEASES_URL
from version_info import CURRENT_VERSION_CODE

try:
    import sounddevice as sd
except (ImportError, OSError):  # OSError: PortAudio missing
    sd = None


DISCOVERY_PORT = 8766
DISCOVERY_REQUEST = b"WICAM_DISCOVER_V1"
PHONE_AUDIO_RATE_FALLBACK = 16000
SETTINGS_PATH = Path.home() / ".wicam.json"
class WiCamClient:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(f"WiCam Receiver {CURRENT_VERSION} · {platform.system()}")
        screen_w = max(800, self.root.winfo_screenwidth())
        screen_h = max(600, self.root.winfo_screenheight())
        initial_w = min(1480, max(900, screen_w - 56))
        initial_h = min(940, max(660, screen_h - 92))
        self.root.geometry(f"{initial_w}x{initial_h}")
        self.root.minsize(min(920, initial_w), min(640, initial_h))
        self.root.configure(bg=BG)
        self.ui_font = "Segoe UI" if platform.system() == "Windows" else ("Helvetica Neue" if platform.system() == "Darwin" else "DejaVu Sans")
        self.mono_font = "Cascadia Code" if platform.system() == "Windows" else ("SF Mono" if platform.system() == "Darwin" else "DejaVu Sans Mono")
        self.style = configure_ttk_theme(self.root)
        st = self.style
        st.configure(".", background=CARD, foreground=TEXT, font=(self.ui_font, 10),
                     bordercolor=FIELD, lightcolor=FIELD, darkcolor=FIELD, troughcolor=BG)
        st.configure("Vertical.TScrollbar", background=FIELD, arrowcolor=MUTED, width=12)
        st.configure("TButton", background=FIELD, padding=(18, 13), borderwidth=0, focuscolor=ACCENT, font=(self.ui_font, 11))
        st.map("TButton", background=[("disabled", CARD), ("active", "#2e3b4d")], foreground=[("disabled", "#5d6b7e")])
        st.configure("Accent.TButton", background=ON, foreground=TEXT,
                     padding=(20, 14), font=(self.ui_font, 11, "bold"))
        st.map("Accent.TButton", background=[("disabled", CARD), ("active", "#278a71")])
        st.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(8, 5, 8, 0))
        st.configure("TNotebook.Tab", background=CARD, foreground=MUTED,
                     padding=(26, 14), font=(self.ui_font, 11, "bold"), borderwidth=0)
        st.map("TNotebook.Tab", background=[("selected", ON), ("active", FIELD)],
               foreground=[("selected", TEXT), ("active", TEXT)])
        st.configure("TCombobox", fieldbackground=FIELD, background=FIELD, arrowcolor=TEXT, padding=10, font=(self.ui_font, 11))
        st.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", TEXT)])
        st.configure("TEntry", fieldbackground=FIELD, insertcolor=TEXT, padding=10, font=(self.ui_font, 12))
        st.map("TCheckbutton", background=[("active", CARD)])
        for option, value in (("background", FIELD), ("foreground", TEXT), ("selectBackground", ON)):
            self.root.option_add(f"*TCombobox*Listbox.{option}", value)

        self.language_var = tk.StringVar(value="en")
        self.url_var = tk.StringVar(value="")
        self.device_var = tk.StringVar(value=self.t("device_none"))
        self.pairing_code_var = tk.StringVar(value="")
        self.transport_var = tk.StringVar(value=self.t("transport_auto"))
        self.audio_var = tk.BooleanVar(value=False)
        self.local_webrtc_var = tk.BooleanVar(value=False)
        self.audio_device_var = tk.StringVar(value=self.t("audio_none"))
        self.resolution_var = tk.StringVar(value="854 x 480")
        self.fps_var = tk.StringVar(value="15")
        self.status_var = tk.StringVar(value=self.t("status_ready"))
        self.pair_status_var = tk.StringVar(value=self.t("pair_not_ready"))
        self.metrics_var = tk.StringVar(value=self.t("metrics_wait"))
        self.connection_state_var = tk.StringVar(value=self.t("state_ready"))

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
        self.webrtc_receiver: Optional[LocalWebRtcReceiver] = None
        self.peer_security_monitor: Optional[PeerSecurityMonitor] = None
        self.device_trust_store = DeviceTrustStore()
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
        self.last_frame: Optional[np.ndarray] = None
        self.video_stream_config: Optional[tuple[str, int, int, int, threading.Event]] = None
        self._webrtc_fallback_started = False
        self._load_settings()
        self.device_var.set(self.t("device_none"))
        self.audio_device_var.set(self.t("audio_none"))
        self.status_var.set(self.t("status_ready"))
        self.pair_status_var.set(self.t("pair_not_ready"))
        self.connection_state_var.set(self.t("state_ready"))
        self._build_ui()
        self._load_audio_devices()
        # OBS cannot accept self-signed certificates: relay the video on this computer only.
        self.relay = SenderState()
        try:
            self.relay_server = make_server(self.relay, port=8770, host="127.0.0.1")
        except OSError:
            self.relay_server = make_server(self.relay, port=0, host="127.0.0.1")
        threading.Thread(target=self.relay_server.serve_forever, daemon=True).start()
        self.root.after(400, self.discover_devices)
        self.root.after(15000, self._auto_discover_devices)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(33, self._poll_queues)

    def t(self, key: str, **values: object) -> str:
        return translate(self.language_var.get() if hasattr(self, "language_var") else "en", key, **values)

    def change_language(self, _event: object = None) -> None:
        if self.running or self.connecting or getattr(getattr(self, "send_panel", None), "sender", None):
            messagebox.showinfo("WiCam", "Disconnect active media sessions before changing the interface language.")
            self.language_display_var.set(LANGUAGES.get(self.language_var.get(), "English"))
            return
        transport_id = self._transport_id()
        display = self.language_display_var.get()
        self.language_var.set(next((code for code, name in LANGUAGES.items() if name == display), "en"))
        self.transport_var.set({"auto": self.t("transport_auto"), "usb": self.t("transport_usb"), "wifi": self.t("transport_wifi")}.get(transport_id, self.t("transport_auto")))
        if not self.selected_device:
            self.device_var.set(self.t("device_none"))
        self.status_var.set(self.t("status_ready"))
        self.pair_status_var.set(self.t("pair_not_ready"))
        self.connection_state_var.set(self.t("state_ready"))
        self.metrics_var.set(self.t("metrics_wait"))
        self._save_settings()
        for child in self.root.winfo_children():
            child.destroy()
        self._build_ui()
        self._load_audio_devices()
        self._save_settings()

    def _build_ui(self) -> None:
        def card(parent: tk.Widget, **kwargs: Any) -> tk.Frame:
            return rounded_surface(parent, **kwargs)

        def heading(parent: tk.Widget, key: str, **kwargs: Any) -> tk.Label:
            return tk.Label(parent, text=self.t(key), bg=CARD, fg=ACCENT,
                            font=(self.ui_font, 10, "bold"), anchor="w", **kwargs)

        def label(parent: tk.Widget, text: str = "", color: str = MUTED, size: int = 9,
                  bold: bool = False, **kwargs: Any) -> tk.Label:
            readable_size = max(10, size)
            font = (self.ui_font, readable_size, "bold") if bold else (self.ui_font, readable_size)
            return tk.Label(parent, text=text, fg=color, bg=CARD, font=font,
                            justify="left", anchor="w", **kwargs)

        self.root.title(f"WiCam Studio {CURRENT_VERSION}")
        screen_w = max(800, self.root.winfo_screenwidth())
        screen_h = max(600, self.root.winfo_screenheight())
        width = min(1480, max(900, screen_w - 56))
        height = min(940, max(660, screen_h - 92))
        self.root.geometry(f"{width}x{height}")
        self.root.minsize(min(920, width), min(640, height))
        self.root.configure(bg=BG)

        header = tk.Frame(self.root, bg=BG, padx=22, pady=15)
        header.pack(fill="x")
        brand = tk.Frame(header, bg=BG)
        brand.pack(side="left", fill="y")
        tk.Label(brand, text="WiCam", bg=BG, fg=TEXT,
                 font=(self.ui_font, 28, "bold")).pack(anchor="w")
        tk.Label(brand, text=self.t("subtitle"), bg=BG, fg=MUTED,
                 font=(self.ui_font, 9, "bold")).pack(anchor="w", pady=(1, 0))

        actions = tk.Frame(header, bg=BG)
        actions.pack(side="right")
        state_chip = rounded_surface(actions, fill=CARD, padx=14, pady=9)
        state_chip.pack(side="left", padx=(0, 9))
        tk.Label(state_chip, textvariable=self.connection_state_var, bg=CARD, fg=ACCENT,
                 font=(self.ui_font, 10, "bold")).pack()
        language_values = list(LANGUAGES.values())
        self.language_display_var = tk.StringVar(value=LANGUAGES.get(self.language_var.get(), "English"))
        self.language_combo = ttk.Combobox(actions, textvariable=self.language_display_var,
                                            values=language_values, state="readonly", width=13)
        self.language_combo.pack(side="left", padx=(0, 8))
        self.language_combo.bind("<<ComboboxSelected>>", self.change_language)
        ttk.Button(actions, text=self.t("update"), command=self.check_for_updates).pack(side="left")

        footer = tk.Frame(self.root, bg=CARD, padx=18, pady=9,
                          highlightthickness=1, highlightbackground=FIELD)
        footer.pack(side="bottom", fill="x")
        tk.Label(footer, textvariable=self.status_var, bg=CARD, fg=TEXT,
                 font=(self.ui_font, 10), anchor="w").pack(fill="x")

        tabs = ttk.Notebook(self.root)
        tabs.pack(fill="both", expand=True, padx=18, pady=(0, 12))
        content = tk.Frame(tabs, bg=BG, padx=10, pady=10)
        self.tabs, self.receive_tab = tabs, content
        self.usb_serial = ""
        self.send_panel = SendPanel(tabs, self.become_receiver, language=self.language_var.get())
        tabs.add(content, text=self.t("receive"))
        tabs.add(self.send_panel, text=self.t("send"))

        # A flexible two-column studio layout replaces the old narrow fixed sidebar.
        sidebar_width = max(320, min(400, int(self.root.winfo_screenwidth() * 0.27)))
        content.grid_columnconfigure(0, weight=0, minsize=sidebar_width)
        content.grid_columnconfigure(1, weight=1, minsize=460)
        content.grid_rowconfigure(0, weight=1)
        side_shell = tk.Frame(content, bg=BG, width=sidebar_width)
        side_shell.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        side_shell.grid_propagate(False)
        side_canvas = tk.Canvas(side_shell, bg=BG, highlightthickness=0, borderwidth=0)
        side_scroll = ttk.Scrollbar(side_shell, orient="vertical", command=side_canvas.yview)
        side_canvas.configure(yscrollcommand=side_scroll.set)
        side_scroll.pack(side="right", fill="y")
        side_canvas.pack(side="left", fill="both", expand=True)
        body = tk.Frame(side_canvas, bg=BG)
        body_window = side_canvas.create_window((0, 0), window=body, anchor="nw")
        body.bind("<Configure>", lambda _event: side_canvas.configure(scrollregion=side_canvas.bbox("all")))
        side_canvas.bind("<Configure>", lambda event: side_canvas.itemconfigure(body_window, width=event.width))

        def wheel(event: tk.Event) -> None:
            if body.winfo_height() > side_canvas.winfo_height():
                delta = getattr(event, "delta", 0)
                side_canvas.yview_scroll(-1 if delta > 0 or getattr(event, "num", 0) == 4 else 1, "units")

        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            side_canvas.bind(sequence, wheel)
            body.bind(sequence, wheel)

        connect_card = card(body, padx=16, pady=15)
        connect_card.pack(fill="x", pady=(0, 10))
        heading(connect_card, "connect_phone").pack(fill="x", pady=(0, 10))
        label(connect_card, self.t("transport"), TEXT, 9, True).pack(fill="x", pady=(0, 5))
        self.transport_combo = ttk.Combobox(
            connect_card, textvariable=self.transport_var, state="readonly",
            values=[self.t("transport_auto"), self.t("transport_usb"), self.t("transport_wifi")],
        )
        self.transport_combo.pack(fill="x", pady=(0, 10))
        self.transport_combo.bind("<<ComboboxSelected>>", self._on_transport_changed)
        label(connect_card, self.t("device"), TEXT, 9, True).pack(fill="x", pady=(0, 5))
        self.device_combo = ttk.Combobox(connect_card, textvariable=self.device_var, state="readonly")
        self.device_combo.pack(fill="x", pady=(0, 9))
        self.device_combo.bind("<<ComboboxSelected>>", self._on_device_selected)
        ttk.Button(connect_card, text=self.t("find_phone"), command=self.discover_devices).pack(fill="x", pady=(0, 6))
        ttk.Button(connect_card, text=self.t("qr_connect"), style="Accent.TButton",
                   command=self.connect_by_qr).pack(fill="x")
        if platform.system() == "Windows":
            self.adb_button = ttk.Button(connect_card, text=self.t("adb_download"), command=self.install_adb)
            self.adb_button.pack(fill="x", pady=(7, 0))

        pair_card = card(body, padx=16, pady=15)
        pair_card.pack(fill="x", pady=(0, 10))
        heading(pair_card, "manual_pair").pack(fill="x", pady=(0, 9))
        label(pair_card, self.t("pin_hint"), TEXT, 9, True).pack(fill="x", pady=(0, 6))
        self.pairing_entry = ttk.Entry(pair_card, textvariable=self.pairing_code_var,
                                       font=(self.mono_font, 20, "bold"), justify="center")
        self.pairing_entry.pack(fill="x")
        self.pairing_entry.bind("<Return>", lambda _event: self.connect())
        label(pair_card, textvariable=self.pair_status_var, wraplength=320).pack(fill="x", pady=(8, 6))
        label(pair_card, self.t("usb_hint"), wraplength=320, size=8).pack(fill="x")

        audio_card = card(body, padx=16, pady=15)
        audio_card.pack(fill="x", pady=(0, 10))
        heading(audio_card, "audio").pack(fill="x", pady=(0, 9))
        self.audio_device_combo = ttk.Combobox(audio_card, textvariable=self.audio_device_var, state="readonly")
        self.audio_device_combo.pack(fill="x", pady=(0, 7))
        self.audio_check = ttk.Checkbutton(audio_card, text=self.t("phone_mic"), variable=self.audio_var)
        self.audio_check.pack(anchor="w")

        video_card = card(body, padx=16, pady=15)
        video_card.pack(fill="x", pady=(0, 10))
        heading(video_card, "video").pack(fill="x", pady=(0, 9))
        label(video_card, self.t("resolution"), TEXT, 9, True).pack(fill="x", pady=(0, 5))
        self.resolution_combo = ttk.Combobox(
            video_card, textvariable=self.resolution_var, state="readonly",
            values=["640 x 360", "854 x 480", "960 x 540", "1280 x 720", "1920 x 1080"],
        )
        self.resolution_combo.pack(fill="x", pady=(0, 9))
        label(video_card, self.t("fps"), TEXT, 9, True).pack(fill="x", pady=(0, 5))
        self.fps_combo = ttk.Combobox(video_card, textvariable=self.fps_var, state="readonly",
                                      values=["5", "10", "15", "20", "24", "30"])
        self.fps_combo.pack(fill="x")
        self.webrtc_check = ttk.Checkbutton(
            video_card, text=self.t("webrtc_local"), variable=self.local_webrtc_var
        )
        self.webrtc_check.pack(anchor="w", pady=(10, 0))
        if not AIORTC_AVAILABLE:
            self.webrtc_check.configure(state="disabled")
            label(video_card, self.t("webrtc_missing"), size=8, wraplength=320).pack(fill="x", pady=(4, 0))

        obs_card = card(body, padx=16, pady=15)
        obs_card.pack(fill="x", pady=(0, 10))
        heading(obs_card, "obs").pack(fill="x", pady=(0, 9))
        self.copy_url_button = ttk.Button(obs_card, text=self.t("copy_obs"),
                                          command=self.copy_obs_url, state="disabled")
        self.copy_url_button.pack(fill="x", pady=(0, 8))
        label(obs_card, self.t("manual_url"), TEXT, 9, True).pack(fill="x", pady=(0, 5))
        self.url_entry = ttk.Entry(obs_card, textvariable=self.url_var)
        self.url_entry.pack(fill="x")

        action_card = card(body, padx=12, pady=12)
        action_card.pack(fill="x", pady=(0, 12))
        self.connect_button = ttk.Button(action_card, text=self.t("connect"),
                                         style="Accent.TButton", command=self.connect)
        self.connect_button.pack(fill="x", pady=(0, 7))
        self.stop_button = ttk.Button(action_card, text=self.t("disconnect"),
                                      command=self.disconnect, state="disabled")
        self.stop_button.pack(fill="x", pady=(0, 7))
        ttk.Button(action_card, text=self.t("switch"), command=self.become_sender).pack(fill="x")

        right = tk.Frame(content, bg=BG)
        right.grid(row=0, column=1, sticky="nsew")
        preview_header = card(right, padx=14, pady=11)
        preview_header.pack(fill="x", pady=(0, 10))
        heading(preview_header, "preview").pack(side="left", padx=(0, 14))
        ttk.Button(preview_header, text=self.t("snapshot"), command=self.save_snapshot).pack(side="left")
        ttk.Button(preview_header, text=self.t("rotate"), command=self.rotate_preview).pack(side="left", padx=6)
        ttk.Checkbutton(preview_header, text=self.t("mirror"), variable=self.mirror_var).pack(side="left", padx=4)
        ttk.Button(preview_header, text=self.t("fullscreen"), command=self.toggle_fullscreen).pack(side="right")

        stage_shell = rounded_surface(right, fill="#080d13", padx=12, pady=12)
        stage_shell.pack(fill="both", expand=True)
        stage = tk.Frame(stage_shell, bg="#080d13", padx=12, pady=12)
        stage.pack(fill="both", expand=True)
        self.preview_label = tk.Label(stage, text=self.t("no_signal").upper(), bg="#080d13", fg=MUTED,
                                      font=(self.ui_font, 20, "bold"))
        self.preview_label.pack(fill="both", expand=True)
        self.preview_label.pack_propagate(False)

        metrics = card(right, padx=14, pady=11)
        metrics.pack(fill="x", pady=(10, 0))
        tk.Label(metrics, textvariable=self.metrics_var, bg=CARD, fg=ACCENT,
                 font=(self.ui_font, 10, "bold"), anchor="w").pack(fill="x")

        self.root.bind("<F11>", lambda _event: self.toggle_fullscreen())
        self.root.bind("<Escape>", lambda _event: self.root.attributes("-fullscreen", False))
        self.root.bind("<Control-s>", lambda _event: self.save_snapshot())

    def _show_session_challenge(self, payload: tuple[list[str], queue.Queue]) -> None:
        options, answer = payload
        language = self.language_var.get()
        dialog = tk.Toplevel(self.root)
        dialog.title(self.t("challenge_title"))
        dialog.configure(bg=BG)
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()
        current = {"index": 0}
        candidate = tk.StringVar(value=options[0] if options else "")
        step = tk.StringVar(value=self.t("challenge_step", current=1))

        def finish(value: Optional[int]) -> None:
            if not answer.empty():
                return
            answer.put(value)
            dialog.destroy()

        def render() -> None:
            index = current["index"]
            if index >= len(options):
                finish(None)
                return
            candidate.set(options[index])
            step.set(self.t("challenge_step", current=index + 1))
            code_label.configure(text=options[index])
            step_label.configure(text=step.get())
            next_button.configure(text=self.t("challenge_next"))

        dialog.protocol("WM_DELETE_WINDOW", lambda: finish(None))
        outer = tk.Frame(dialog, bg=CARD, padx=24, pady=22)
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        tk.Label(outer, text=self.t("challenge_title").upper(), bg=CARD, fg=ACCENT,
                 font=(self.ui_font, 15, "bold")).pack(anchor="w")
        tk.Label(outer, text=self.t("challenge_body"), bg=CARD, fg=MUTED,
                 justify="left", wraplength=420, font=(self.ui_font, 10)).pack(fill="x", pady=(8, 16))
        step_label = tk.Label(outer, text=step.get(), bg=CARD, fg=MUTED,
                              font=(self.ui_font, 10, "bold"))
        step_label.pack(anchor="w")
        code_label = tk.Label(outer, text=candidate.get(), bg=FIELD, fg=TEXT,
                              font=(self.mono_font, 25, "bold"), padx=28, pady=18)
        code_label.pack(fill="x", pady=(8, 18))
        ttk.Button(outer, text=self.t("challenge_match"), style="Accent.TButton",
                   command=lambda: finish(current["index"])).pack(fill="x", pady=(0, 7))
        next_button = ttk.Button(outer, text=self.t("challenge_next"), command=lambda: (current.__setitem__("index", current["index"] + 1), render()))
        next_button.pack(fill="x", pady=(0, 7))
        ttk.Button(outer, text=self.t("challenge_cancel"), command=lambda: finish(None)).pack(fill="x")
        render()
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
        if not self.running:
            self.status_var.set(self.t("snap_none"))
            return
        frame = self.last_frame
        jpeg = self.last_jpeg
        if jpeg:
            # Preserve the original MJPEG resolution instead of saving the
            # potentially downscaled preview canvas. WebRTC uses last_frame.
            try:
                with Image.open(io.BytesIO(jpeg)) as source:
                    frame = np.array(source.convert("RGB"), dtype=np.uint8)
            except (OSError, ValueError):
                frame = self.last_frame
        if frame is None:
            self.status_var.set(self.t("snap_none"))
            return
        try:
            path = save_snapshot_frame(
                frame,
                Path.home() / "Pictures" / "WiCam",
                rotation=self.rotation,
                mirror=self.mirror_var.get(),
            )
            self.status_var.set(self.t("snap_saved", path=path))
        except (OSError, ValueError) as error:
            self.status_var.set(self.t("snap_error", error=error))

    def install_adb(self) -> None:
        if not messagebox.askyesno(self.t("adb_title"), self.t("adb_body")):
            return
        self.adb_button.configure(state="disabled")
        self.status_var.set(self.t("status_loading_adb"))

        def worker() -> None:
            try:
                download_platform_tools()
                self.messages.put(("adb_ready", self.t("adb_installed")))
            except Exception as error:
                self.messages.put(("adb_ready", self.t("adb_failed", error=error)))
        threading.Thread(target=worker, daemon=True).start()

    def _load_settings(self) -> None:
        try:
            data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            for name in ("resolution", "fps", "audio_device", "audio", "mirror", "language", "local_webrtc"):
                variable = getattr(self, f"{name}_var")
                if name in data and (name != "audio_device" or data[name] in self.output_devices):
                    variable.set(data[name])
            saved_transport = data.get("transport", "auto")
            legacy_transport = {
                "Tự động (USB ưu tiên)": "auto", "Tự động (ưu tiên USB)": "auto", "USB · ADB": "usb", "Wi-Fi": "wifi"
            }
            transport_id = legacy_transport.get(saved_transport, saved_transport)
            self.transport_var.set({"auto": self.t("transport_auto"), "usb": self.t("transport_usb"), "wifi": self.t("transport_wifi")}.get(transport_id, self.t("transport_auto")))
            self.rotation = int(data.get("rotation", 0)) % 360
        except (OSError, ValueError, TypeError, AttributeError, tk.TclError):
            pass

    def _save_settings(self) -> None:
        data = {name: getattr(self, f"{name}_var").get()
                for name in ("resolution", "fps", "audio_device", "audio", "mirror", "language", "local_webrtc")}
        data["transport"] = self._transport_id()
        data["rotation"] = self.rotation
        try:
            SETTINGS_PATH.write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            pass

    def _load_audio_devices(self) -> None:
        if sd is None:
            self.audio_check.configure(state="disabled")
            self.audio_device_combo.configure(state="disabled")
            self.status_var.set(self.t("audio_install_missing"))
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
                self.audio_device_var.set(self.t("audio_select"))
            else:
                self.audio_device_var.set(self.t("audio_missing"))
                self.audio_check.configure(state="disabled")
        except Exception as error:
            self.audio_check.configure(state="disabled")
            self.status_var.set(self.t("audio_devices_error", error=error))

    def _transport_id(self) -> str:
        value = self.transport_var.get()
        mapping = {
            self.t("transport_auto"): "auto", self.t("transport_usb"): "usb", self.t("transport_wifi"): "wifi",
            "Tự động (USB ưu tiên)": "auto", "Tự động (ưu tiên USB)": "auto", "USB · ADB": "usb", "Wi-Fi": "wifi",
        }
        return mapping.get(value, "auto")

    def _on_transport_changed(self, _event: object = None) -> None:
        self.selected_device = None
        self.discovered = {}
        self.device_var.set(self.t("device_none"))
        self.device_combo.configure(values=[])
        self.pairing_code_var.set("")
        self.pair_status_var.set(self.t("pair_choose_scan"))

    def check_for_updates(self) -> None:
        self.status_var.set(self.t("status_checking_updates"))
        def worker() -> None:
            try:
                info = check_latest()
                self.messages.put(("update", info))
            except Exception as exc:
                self.messages.put(("update_error", str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def _auto_discover_devices(self) -> None:
        if self.closing.is_set():
            return
        if not self.running and not self.connecting:
            self.discover_devices(quiet=True)
        self.root.after(15000, self._auto_discover_devices)

    def discover_devices(self, *, quiet: bool = False) -> None:
        if getattr(self, "_discovering", False):
            return
        self._discovering = True
        mode = self._transport_id()
        if not quiet:
            self.device_var.set(self.t("discover_scanning"))
            self.device_combo.configure(values=[self.t("discover_scanning")])
        def run(selected: str, is_quiet: bool) -> None:
            try:
                self._discover_worker(selected, quiet=is_quiet)
            except Exception as error:
                self.messages.put(("devices", {"items": {}, "mode": selected, "problems": [str(error)], "quiet": is_quiet}))
            finally:
                self._discovering = False

        threading.Thread(
            target=run, args=(mode, quiet), daemon=True,
            name="WiCam-device-discovery",
        ).start()

    def _discover_worker(self, mode: str, *, quiet: bool = False) -> None:
        found: dict[str, dict[str, Any]] = {}
        problems: list[str] = []
        pending_usb: list[tuple[str, dict[str, Any]]] = []
        if mode in ("auto", "usb"):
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
                    if device.state == "device" or mode == "usb":
                        found[label] = item
                    else:
                        pending_usb.append((label, item))
            except AdbError as error:
                problems.append(str(error))

        if mode in ("auto", "wifi"):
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
        self.messages.put(("devices", {"items": found, "mode": mode, "problems": problems, "quiet": quiet}))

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
                    self.pair_status_var.set(self.t("selected_usb_ready"))
                    self.status_var.set(self.t("status_usb_ready"))
                else:
                    self.pair_status_var.set(self.t("selected_usb_waiting", state=device.get("state")))
                    self.status_var.set(self.t("status_usb_authorize"))
            else:
                self.pair_status_var.set(self.t("selected_wifi", name=device.get("name"), ip=device.get("ip")))
                self.status_var.set(self.t("selected_wifi", name=device.get("name"), ip=device.get("ip")))

    def connect_by_qr(self) -> None:
        if self.running or self.connecting:
            return
        device = self.selected_device
        if not device:
            messagebox.showinfo(self.t("no_phone_title"), self.t("no_phone_body"))
            return
        if device.get("transport") != "wifi":
            messagebox.showinfo(
                self.t("qr_wifi_title"), self.t("qr_wifi_body"),
            )
            return
        fingerprint = str(device.get("tls_fingerprint") or device.get("device_id") or "").lower()
        if not re.fullmatch(r"[0-9a-f]{64}", fingerprint):
            messagebox.showerror(
                self.t("qr_unsupported_title"), self.t("qr_unsupported_body"),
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
            messagebox.showerror(self.t("qr_create_title"), str(error))
            return

        dialog = tk.Toplevel(self.root)
        dialog.title(f"WiCam Connect · {self.t('qr_window_title')}")
        dialog.configure(bg=BG)
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()
        tk.Label(dialog, text=self.t("qr_title").upper(), bg=BG, fg=ACCENT,
                 font=(self.ui_font, 14, "bold")).pack(padx=20, pady=(18, 6))
        tk.Label(dialog, text=self.t("qr_window_instruction", device=device.get('name') or host),
                 bg=BG, fg=TEXT, justify="center", wraplength=340,
                 font=(self.ui_font, 10)).pack(padx=18, pady=(0, 10))
        qr_image = qr_image.resize((294, 294), Image.Resampling.NEAREST)
        self.qr_photo = ImageTk.PhotoImage(qr_image)
        tk.Label(dialog, image=self.qr_photo, bg="white", padx=8, pady=8).pack(padx=18, pady=4)
        state = tk.StringVar(value=self.t("qr_wait_status"))
        self.qr_status_var = state
        tk.Label(dialog, textvariable=state, bg=BG, fg=MUTED,
                 font=(self.ui_font, 10)).pack(padx=18, pady=8)
        ttk.Button(dialog, text=self.t("qr_cancel"), command=lambda: self._cancel_qr_pairing(dialog)).pack(fill="x", padx=18, pady=(0, 18))
        self.qr_dialog = dialog
        self.qr_cancel_event = threading.Event()
        dialog.protocol("WM_DELETE_WINDOW", lambda: self._cancel_qr_pairing(dialog))

        audio_device: Optional[int] = self.output_devices.get(self.audio_device_var.get())
        if audio_device is None and self.output_devices:
            audio_device = next(iter(self.output_devices.values()))
        self.connecting = True
        self.connection_state_var.set(self.t("qr_wait_state"))
        self.connect_button.configure(state="disabled", text=self.t("connect"))
        self.pair_status_var.set(self.t("qr_wait_pair"))
        self.status_var.set(self.t("qr_invite_status"))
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
            self.connect_button.configure(state="normal", text=self.t("button_pair_connect"))
            self.connection_state_var.set(self.t("state_ready"))
            self.pair_status_var.set(self.t("challenge_cancel"))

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
            messagebox.showinfo(self.t("no_camera_url_title"), self.t("no_camera_url_body"))
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(browser_url)
            self.root.update_idletasks()
            self.status_var.set(self.t("url_copied"))
        except tk.TclError as error:
            messagebox.showerror(self.t("url_copy_error_title"), str(error))

    def connect(self) -> None:
        if self.running or self.connecting:
            return
        try:
            width, height = (int(part.strip()) for part in self.resolution_var.get().split("x"))
            preview_fps = int(self.fps_var.get())
            if width <= 0 or height <= 0 or not 1 <= preview_fps <= 60:
                raise ValueError
        except (ValueError, AttributeError):
            messagebox.showerror(self.t("settings_invalid_title"), self.t("settings_invalid_body"))
            return

        audio_device: Optional[int] = self.output_devices.get(self.audio_device_var.get())
        if self.audio_var.get():
            if sd is None:
                messagebox.showerror(self.t("audio_component_missing_title"), self.t("audio_component_missing_body"))
                return
            if audio_device is None:
                messagebox.showerror(self.t("audio_output_missing_title"), self.t("audio_output_missing_body"))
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
                messagebox.showerror(self.t("no_phone_selected_title"), self.t("no_phone_selected_body"))
                return
            if device.get("transport") == "usb" and device.get("state") != "device":
                usb_state = str(device.get("state") or "unknown")
                if usb_state == "unauthorized":
                    detail = self.t("usb_unauthorized")
                elif usb_state == "offline":
                    detail = self.t("usb_offline")
                else:
                    detail = self.t("usb_state", state=usb_state)
                messagebox.showerror(self.t("usb_not_ready_title"), detail)
                return
            try:
                code = normalize_pairing_code(code_text)
            except ValueError as error:
                messagebox.showerror(self.t("pin_invalid_title"), str(error))
                return
            self.connecting = True
            self.connection_state_var.set(self.t("pairing_active"))
            self.connect_button.configure(state="disabled", text=self.t("pin_verifying"))
            self.pair_status_var.set(self.t("pairing_preparing"))
            transport_label = "USB · ADB" if device.get("transport") == "usb" else "Wi-Fi"
            self.status_var.set(self.t("pairing_through", transport=transport_label))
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
            messagebox.showerror(self.t("no_pairing_pin_title"), self.t("no_pairing_pin_body"))
            return
        browser_url = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "/", parsed.query, ""))
        video_url = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "/video", parsed.query, ""))
        audio_url = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "/audio", parsed.query, ""))
        messagebox.showwarning(
            self.t("legacy_url_disabled_title"), self.t("legacy_url_disabled_body"),
        )

    def _pair_worker(
        self, device: dict[str, Any], code: Optional[str], width: int, height: int,
        preview_fps: int, audio_device: Optional[int], *, qr_ticket: Optional[str] = None,
        expected_fingerprint: Optional[str] = None,
        qr_cancel_event: Optional[threading.Event] = None
    ) -> None:
        forward_handle: Optional[ForwardHandle] = None
        trust_decision = None
        trust_replace = False
        health: Optional[dict[str, Any]] = None
        certificate = b""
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
                headers={"User-Agent": "WiCam-Windows/1.6.6", "Cache-Control": "no-store"},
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
            actual_fingerprint = fingerprint_hex(certificate)
            reported_fingerprint = str(health.get("tls_fingerprint") or actual_fingerprint).lower()
            if reported_fingerprint != actual_fingerprint:
                raise RuntimeError("Danh tính TLS do điện thoại báo về không khớp chứng chỉ đã ghim. WiCam đã từ chối kết nối.")
            installation_id = str(health.get("installation_id") or actual_fingerprint).lower()
            peer_address = urllib.parse.urlsplit(base_url).hostname or ""
            trust_decision = self.device_trust_store.inspect(
                installation_id, actual_fingerprint,
                str(device.get("name") or health.get("device") or "WiCam Android"), peer_address,
            )
            if trust_decision.state == "identity_changed":
                answer: queue.Queue[bool] = queue.Queue(maxsize=1)
                self.messages.put(("security_reapproval", {
                    "device": trust_decision.display_name,
                    "old_fingerprint": trust_decision.previous_fingerprint,
                    "new_fingerprint": trust_decision.fingerprint,
                    "answer": answer,
                }))
                deadline = time.monotonic() + 45.0
                while answer.empty() and time.monotonic() < deadline and not self.closing.is_set():
                    self.closing.wait(0.1)
                if self.closing.is_set() or answer.empty() or not answer.get():
                    raise RuntimeError("WiCam blocked the connection because a previously trusted device changed its security identity.")
                trust_replace = True
            elif trust_decision.address_changed:
                self.messages.put(("security_notice", f"The trusted phone is now reachable at {peer_address}. Its cryptographic identity still matches."))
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
                    headers={"User-Agent": "WiCam-Windows/1.6.6", "Cache-Control": "no-store"},
                )
                approval_deadline = time.monotonic() + 120.0
                approved = False
                self.messages.put(("qr_wait", self.t("qr_waiting_phone")))
                while time.monotonic() < approval_deadline and not self.closing.is_set():
                    if qr_cancel_event is not None and qr_cancel_event.is_set():
                        raise RuntimeError(self.t("qr_cancelled"))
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
                    raise RuntimeError(self.t("qr_expired_pair"))
                self.messages.put(("qr_wait", self.t("qr_approved_status")))

            nonce = secrets.token_hex(16)
            local_challenge = build_session_challenge(certificate, nonce)
            challenge_url = base_url.rstrip("/") + "/challenge?" + urllib.parse.urlencode({"nonce": nonce})
            with net.open(challenge_url, timeout=6) as challenge_response:
                challenge_payload = json.loads(challenge_response.read(4096).decode("utf-8"))
            remote_options = challenge_payload.get("options")
            if remote_options != list(local_challenge.options):
                raise RuntimeError(
                    self.t("challenge_tls_error")
                )
            answer: queue.Queue[Optional[int]] = queue.Queue()
            self.messages.put(("security_challenge", (list(local_challenge.options), answer)))
            while answer.empty():
                if self.closing.wait(0.1):
                    return
            selected = answer.get()
            if selected is None:
                raise RuntimeError(self.t("challenge_cancelled"))
            verify_url = base_url.rstrip("/") + "/challenge/verify?" + urllib.parse.urlencode({
                "nonce": nonce, "choice": selected,
            })
            with net.open(verify_url, timeout=5) as verify_response:
                if verify_response.status != 200:
                    raise RuntimeError(self.t("challenge_wrong"))
            if qr_ticket:
                pair_url = base_url.rstrip("/") + "/pair/qr?" + urllib.parse.urlencode({"ticket": qr_ticket, "nonce": nonce})
            else:
                if code is None:
                    raise RuntimeError(self.t("pair_pin_missing"))
                pair_url = make_pair_url(base_url, code, nonce)

            request = urllib.request.Request(
                pair_url,
                headers={"User-Agent": "WiCam-Windows/1.6.6", "Cache-Control": "no-store"},
            )
            with net.open(request, timeout=6) as response:
                payload = json.loads(response.read(8192).decode("utf-8"))
            endpoints = parse_pair_response(payload, base_url)
            media_mode = endpoints.get("media_mode", "video_audio")
            if trust_decision is not None:
                self.device_trust_store.trust(
                    trust_decision, replace_identity=trust_replace,
                    transport="usb-adb" if device.get("transport") == "usb" else "wifi",
                )
            if media_mode == "audio_only" and audio_device is None:
                raise RuntimeError(self.t("audio_output_unavailable"))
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
                    "security_profile": {
                        "base_url": base_url,
                        "device_id": (trust_decision.device_id if trust_decision is not None else actual_fingerprint),
                        "fingerprint": actual_fingerprint,
                        "address": urllib.parse.urlsplit(base_url).hostname or "",
                    },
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
                    self.t("pair_error_expired")
                    if qr_ticket else
                    self.t("pair_error_pin")
                )
            else:
                message = f"Điện thoại trả về HTTP {error.code}."
            self.messages.put(("pair_error", message))
        except urllib.error.URLError as error:
            reason = getattr(error, "reason", error)
            if device.get("transport") == "usb":
                advice = self.t("pair_advice_usb")
            else:
                advice = self.t("pair_advice_wifi")
            self.messages.put(("pair_error", self.t("pair_error_generic", reason=reason, advice=advice)))
        except Exception as error:
            if qr_cancel_event is not None and qr_cancel_event.is_set():
                return
            self.messages.put(("pair_error", self.t("pair_error_detail", error=error)))
        finally:
            if forward_handle is not None:
                self.adb_manager.release_forward(forward_handle)

    def _start_streams(
        self, video_url: str, audio_url: str, browser_url: str,
        width: int, height: int, preview_fps: int, audio_device: Optional[int],
        connection_label: str = "Wi-Fi", media_mode: str = "video_audio",
        security_profile: Optional[dict[str, Any]] = None,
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
            self.t("pair_success_audio") if audio_only
            else self.t("pair_success_video")
        )
        video_stop_event = threading.Event()
        self.stop_event = video_stop_event
        self.last_frame = None
        self.last_jpeg = None
        self.video_stream_config = (video_url, width, height, preview_fps, video_stop_event) if video_url else None
        self._webrtc_fallback_started = False
        audio_stop_event = threading.Event()
        self.audio_stop_event = audio_stop_event
        self.running = True
        self.connection_state_var.set(self.t("state_audio") if audio_only else self.t("state_connecting"))
        self.connect_button.configure(state="disabled", text=self.t("button_receiving_audio") if audio_only else self.t("button_connecting"))
        self.stop_button.configure(state="normal")
        self.status_var.set(
            self.t("status_audio_receive", transport=connection_label)
            if audio_only else self.t("status_video_open", transport=connection_label)
        )
        self.metrics_var.set(self.t("metrics_audio_only") if audio_only else self.t("metrics_measuring"))
        if video_url:
            video_parts = urllib.parse.urlsplit(video_url)
            is_usb_transport = (
                self.active_adb_forward is not None
                or "usb" in connection_label.casefold()
                or (video_parts.hostname or "").casefold() in {"127.0.0.1", "localhost", "::1"}
            )
            if self.local_webrtc_var.get() and AIORTC_AVAILABLE and is_usb_transport:
                # ADB forwards TCP signaling, not the UDP media path required by ICE.
                # Use the reliable tunneled MJPEG transport immediately on USB/ADB.
                self.metrics_var.set(self.t("metrics_fallback"))
                self.status_var.set(self.t("webrtc_lan_only_usb"))
                self._start_mjpeg_stream(video_url, width, height, preview_fps, video_stop_event)
            elif self.local_webrtc_var.get() and AIORTC_AVAILABLE:
                try:
                    self.webrtc_receiver = LocalWebRtcReceiver(
                        video_url,
                        on_frame=self._queue_video_frame,
                        on_state=lambda state: self.messages.put(("webrtc_state", state)),
                        on_error=lambda error: self.messages.put(("webrtc_fallback", str(error))),
                    )
                    self.webrtc_receiver.start()
                except Exception as error:
                    self.messages.put(("webrtc_fallback", str(error)))
            else:
                self._start_mjpeg_stream(video_url, width, height, preview_fps, video_stop_event)
            parts = urllib.parse.urlsplit(video_url)
        else:
            parts = urllib.parse.urlsplit(audio_url)
            self.preview_label.configure(image="", text=self.t("preview_audio_only"), fg=ACCENT)
        self.peer = (f"https://{parts.netloc}", urllib.parse.parse_qs(parts.query)["token"][0])
        if self.peer_security_monitor is not None:
            self.peer_security_monitor.stop()
            self.peer_security_monitor = None
        if security_profile:
            self.peer_security_monitor = PeerSecurityMonitor(
                base_url=str(security_profile.get("base_url") or f"https://{parts.netloc}"),
                expected_device_id=str(security_profile.get("device_id") or ""),
                expected_fingerprint=str(security_profile.get("fingerprint") or ""),
                session_token=self.peer[1],
                on_incident=lambda incident: self.messages.put(("security_incident", incident)),
                interval=6.0,
            )
            self.peer_security_monitor.start()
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

    def _start_mjpeg_stream(
        self, video_url: str, width: int, height: int, preview_fps: int,
        stop_event: threading.Event,
    ) -> None:
        self.worker = threading.Thread(
            target=self._stream_worker,
            args=(video_url, width, height, preview_fps, stop_event),
            daemon=True,
            name="WiCam-video",
        )
        self.worker.start()

    def _start_webrtc_fallback(self, reason: str) -> None:
        if not self.running or self.stop_event.is_set() or self._webrtc_fallback_started:
            return
        config = self.video_stream_config
        if config is None:
            return
        self._webrtc_fallback_started = True
        # on_error stops the WebRTC worker; let its own thread close the peer.
        self.webrtc_receiver = None
        self.connection_state_var.set("● MJPEG")
        self.metrics_var.set(self.t("metrics_fallback"))
        self.status_var.set(self.t("webrtc_fallback", error=reason))
        self._start_mjpeg_stream(*config)

    def _stop_webrtc_receiver(self, receiver: LocalWebRtcReceiver, status: str) -> None:
        receiver.stop(timeout=20.0)
        self.messages.put(("stopped", status))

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
            self.status_var.set(self.t("swap_connect_first"))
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
            self.status_var.set(self.t("swap_failed", error=error))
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
                raise RuntimeError(self.t("certificate_mismatch"))
            net.pin(certificate)
            width, height = (int(v) for v in self.resolution_var.get().split("x"))
            device = self.output_devices.get(self.audio_device_var.get()) if self.audio_var.get() else None
            urls = [f"{base}/{path}?token={token}" for path in ("video", "audio", "")]
            self._start_streams(*urls, width, height, int(self.fps_var.get()), device)
        except Exception as error:
            self.status_var.set(self.t("switch_receive_failed", error=error))

    def disconnect(self) -> None:
        self.stop_event.set()
        self.audio_stop_event.set()
        if self.peer_security_monitor is not None:
            self.peer_security_monitor.stop()
            self.peer_security_monitor = None
        receiver = self.webrtc_receiver
        if receiver is not None:
            self.webrtc_receiver = None
            threading.Thread(
                target=self._stop_webrtc_receiver,
                args=(receiver, self.t("video_stopped")),
                daemon=True,
                name="WiCam-WebRTC-stop",
            ).start()
        else:
            # Audio-only sessions have no video worker to emit the usual
            # "stopped" event. Complete their UI/session teardown explicitly.
            video_worker = self.worker
            if video_worker is None or not video_worker.is_alive():
                self.messages.put(("stopped", self.t("video_stopped")))
        self._close_audio_response()
        self._release_stream_reader()
        self.connection_state_var.set(self.t("state_stopping"))
        self.status_var.set(self.t("disconnecting"))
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
                        self.t("mjpeg_connected"),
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
                        self.messages.put(("error", self.t("session_expired")))
                        break
                    forward = self.active_adb_forward
                    if forward is not None:
                        self.adb_manager.restore_forward(forward)
                    self.messages.put((
                        "status",
                        self.t("video_retry", error=error, seconds=retry_delay),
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
            self.messages.put(("stopped", self.t("video_stopped")))

    def _audio_worker(self, url: str, device_index: int, stop_event: threading.Event) -> None:
        """Keep the PC audio path alive and reconnect when the phone mic is toggled."""
        try:
            device_info = sd.query_devices(device_index)
            output_rate = int(round(float(device_info.get("default_samplerate", 48000))))
            output_rate = output_rate if output_rate > 0 else 48000
            output_channels = 2 if int(device_info.get("max_output_channels", 1)) >= 2 else 1
        except Exception as error:
            self.messages.put(("audio_error", self.t("audio_open_error", error=error)))
            return
        last_notice = ""

        while not stop_event.is_set():
            response = None
            try:
                request = urllib.request.Request(url, headers={"User-Agent": "WiCam-Windows/1.6.6"})
                response = net.open(request, timeout=3)
                with self.audio_response_lock:
                    self.audio_response = response

                audio_format = response.headers.get("X-WiCam-Audio-Format", "")
                rate_match = re.search(r"rate=(\d+)", audio_format)
                phone_audio_rate = int(rate_match.group(1)) if rate_match else PHONE_AUDIO_RATE_FALLBACK
                if not 8000 <= phone_audio_rate <= 96000:
                    raise RuntimeError(self.t("audio_rate_invalid", rate=phone_audio_rate))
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
                        self.messages.put(("audio_status", self.t("audio_sending_to", device=device_info["name"])))
                        pending = bytearray()
                        while not stop_event.is_set():
                            chunk = response.read(max(1024, block_bytes - len(pending)))
                            if not chunk:
                                raise RuntimeError(self.t("audio_stream_ended"))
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
                    notice = self.t("audio_wait_mic")
                else:
                    notice = self.t("audio_http_retry", code=error.code, reason=error.reason)
                if notice != last_notice:
                    self.messages.put(("audio_wait", notice))
                    last_notice = notice
                if stop_event.wait(1.5):
                    break
            except Exception as error:
                if stop_event.is_set():
                    break
                notice = self.t("audio_temp_lost", error=error)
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

    def _queue_video_frame(self, frame: np.ndarray) -> None:
        # aiortc/PyAV emits BGR arrays; Tk/Pillow expects RGB. Convert before
        # handing the latest frame to the UI queue to avoid a red/blue swap.
        try:
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        except (cv2.error, TypeError, ValueError):
            return
        try:
            self.frames.put_nowait(rgb)
        except queue.Full:
            try:
                self.frames.get_nowait()
            except queue.Empty:
                pass
            try:
                self.frames.put_nowait(rgb)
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
                        if messagebox.askyesno("WiCam Update", self.t("update_prompt", version=info.latest_version)):
                            webbrowser.open(info.release_url)
                        self.status_var.set(self.t("update_available", version=info.latest_version))
                    else:
                        self.status_var.set(self.t("update_current"))
                elif kind == "swap":
                    if message is self.stop_event and self.running:
                        self.become_sender()
                elif kind == "security_challenge":
                    self._show_session_challenge(message)
                elif kind == "security_reapproval":
                    answer = message["answer"]
                    accepted = messagebox.askyesno(
                        self.t("security_reapproval_title"),
                        self.t(
                            "security_reapproval_message",
                            device=message["device"],
                            old_fingerprint=message["old_fingerprint"][:24] + "…",
                            new_fingerprint=message["new_fingerprint"][:24] + "…",
                        ),
                        icon="warning",
                    )
                    try:
                        answer.put_nowait(accepted)
                    except queue.Full:
                        pass
                elif kind == "security_notice":
                    self.status_var.set(str(message))
                elif kind == "security_incident":
                    incident = message if isinstance(message, dict) else {"message": str(message)}
                    if self.peer_security_monitor is not None:
                        self.peer_security_monitor.stop()
                        self.peer_security_monitor = None
                    self.disconnect()
                    messagebox.showwarning(
                        self.t("security_stream_paused_title"),
                        self.t("security_stream_paused_message", detail=str(
                            incident.get("message") or "The paired device changed unexpectedly."
                        )) + "\n\n" + self.t("security_stream_paused_footer"),
                    )
                elif kind == "qr_wait":
                    self.pair_status_var.set(str(message))
                    if self.qr_status_var is not None:
                        self.qr_status_var.set(str(message))
                elif kind == "adb_ready":
                    self.status_var.set(str(message))
                elif kind == "webrtc_state":
                    state_text = str(message)
                    self.status_var.set(state_text)
                    if "receiving direct lan video" in state_text.lower():
                        self.connection_state_var.set("● WEBRTC · LAN")
                        self.metrics_var.set("LOCAL WEBRTC · LAN EXPERIMENTAL")
                elif kind == "webrtc_fallback":
                    self._start_webrtc_fallback(str(message))
                elif kind == "update_error":
                    self.status_var.set(self.t("update_error", error=message))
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
                        str(data.get("media_mode") or "video_audio"),
                        data.get("security_profile"),
                    )
                    self.pair_status_var.set(self.t("pair_status_done", device=data["device"], transport=data.get("transport_label", "Wi-Fi")))
                elif kind == "pair_error":
                    self._close_qr_dialog()
                    self.connecting = False
                    self.connection_state_var.set(self.t("state_ready"))
                    self.connect_button.configure(state="normal", text=self.t("button_pair_connect"))
                    self.pair_status_var.set(self.t("pair_failed_status"))
                    self.status_var.set(str(message))
                    messagebox.showerror(self.t("pair_failed_title"), str(message))
                elif kind == "metrics":
                    if self.running:
                        self.connect_button.configure(state="disabled", text=self.t("button_receiving"))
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
                    quiet = bool(result.get("quiet"))
                    previous_label = self.device_var.get()
                    previous_device = self.selected_device
                    previous_id = str((previous_device or {}).get("device_id") or (previous_device or {}).get("installation_id") or "")
                    previous_serial = str((previous_device or {}).get("serial") or "")
                    self.discovered = result["items"]
                    names = list(self.discovered)
                    self.device_combo.configure(values=names or [self.t("device_none")])
                    selected = previous_label if previous_label in self.discovered else None
                    if selected is None and previous_id:
                        selected = next((name for name, item in self.discovered.items()
                                         if str(item.get("device_id") or item.get("installation_id") or "") == previous_id), None)
                    if selected is None and previous_serial:
                        selected = next((name for name, item in self.discovered.items()
                                         if str(item.get("serial") or "") == previous_serial), None)
                    if selected is None and not previous_device and names:
                        selected = names[0]
                    if selected is not None:
                        self.device_var.set(selected)
                        self._on_device_selected()
                    elif previous_device is not None:
                        self.selected_device = None
                        self.device_var.set(self.t("device_none"))
                        if not quiet:
                            self.status_var.set(self.t("device_not_found"))
                    else:
                        self.device_var.set(self.t("device_none"))
                    if not quiet:
                        usb_count = sum(1 for item in self.discovered.values() if item.get("transport") == "usb" and item.get("state") == "device")
                        usb_waiting = sum(1 for item in self.discovered.values() if item.get("transport") == "usb" and item.get("state") != "device")
                        wifi_count = sum(1 for item in self.discovered.values() if item.get("transport") == "wifi")
                        status = self.t("devices_found", total=len(names), usb_ready=usb_count, usb_waiting=usb_waiting, wifi=wifi_count)
                        if result.get("problems") and usb_count == 0 and wifi_count:
                            status += " " + self.t("usb_not_ready_note")
                        if names:
                            self.status_var.set(status)
                        elif not previous_device:
                            extra = " | ".join(result.get("problems", []))
                            if result.get("mode") == "usb":
                                base_message = self.t("usb_not_found")
                            elif result.get("mode") == "wifi":
                                base_message = self.t("wifi_not_found")
                            else:
                                base_message = self.t("device_not_found")
                            self.status_var.set(base_message + (" · " + extra if extra else ""))
                elif kind == "stopped":
                    self.connection_state_var.set(self.t("state_ready"))
                    self.adb_manager.release_forward(self.active_adb_forward)
                    self.active_adb_forward = None
                    self.running = False
                    self.connecting = False
                    self.audio_stop_event.set()
                    self.connect_button.configure(state="normal", text=self.t("button_pair_connect"))
                    self.stop_button.configure(state="disabled")
                    self.metrics_var.set(self.t("metrics_stopped"))
                    self.photo = None
                    self.last_frame = None
                    self.last_jpeg = None
                    self.video_stream_config = None
                    self._webrtc_fallback_started = False
                    while True:
                        try:
                            self.frames.get_nowait()
                        except queue.Empty:
                            break
                    self.preview_label.configure(image="", text=self.t("preview_no_signal"))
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
            self.last_frame = np.ascontiguousarray(frame).copy()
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
            if self.peer_security_monitor is not None:
                self.peer_security_monitor.stop()
                self.peer_security_monitor = None
            if self.webrtc_receiver is not None:
                self.webrtc_receiver.stop()
                self.webrtc_receiver = None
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
            # Per-monitor v2 avoids blurry Tk widgets when moving between displays.
            try:
                ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
            except (AttributeError, OSError):
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    WiCamClient(root)
    root.mainloop()


if __name__ == "__main__":
    main()
