"""The "send" tab of the desktop window."""
from __future__ import annotations

import queue
import time
import tkinter as tk
from tkinter import messagebox, ttk

import cv2
from PIL import Image, ImageTk

import platform

from sender import PORT, Sender, all_ips, open_firewall

BG, CARD, FIELD = "#0b0f14", "#151c26", "#222c3a"
TEXT, MUTED, ACCENT = "#f2f5f8", "#93a3b8", "#6ee7c0"


class SendPanel(tk.Frame):
    def __init__(self, parent: tk.Widget, on_switch) -> None:
        super().__init__(parent, bg=BG, padx=18, pady=16)
        self.sender: Sender | None = None
        self.on_switch = on_switch
        self.peer: queue.Queue = queue.Queue()
        self.photo = None
        self.camera = tk.StringVar(value="0")
        self.mic = tk.BooleanVar(value=True)
        self.info = tk.StringVar(value="Chưa phát.")
        heading = tk.Frame(self, bg=BG)
        heading.pack(fill="x", pady=(0, 12))
        tk.Label(heading, text="GỬI CAMERA TỪ MÁY TÍNH", bg=BG, fg=ACCENT,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        tk.Label(heading, text="Biến webcam và microphone của PC thành nguồn WiCam cho điện thoại.",
                 bg=BG, fg=MUTED, font=("Segoe UI", 10)).pack(anchor="w", pady=(3, 0))

        controls = tk.Frame(self, bg=CARD, padx=14, pady=12)
        controls.pack(fill="x", pady=(0, 12))
        tk.Label(controls, text="Camera", bg=CARD, fg=MUTED, font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Combobox(controls, textvariable=self.camera, values=["0", "1", "2", "3"], width=5,
                     state="readonly").grid(row=1, column=0, sticky="ew", pady=(5, 0), padx=(0, 12))
        ttk.Checkbutton(controls, text="Gửi microphone mặc định", variable=self.mic).grid(
            row=1, column=1, sticky="w", padx=6, pady=(5, 0))
        self.button = ttk.Button(controls, text="Bắt đầu gửi", style="Accent.TButton", command=self.toggle)
        self.button.grid(row=1, column=3, sticky="e", padx=(8, 0))
        ttk.Button(controls, text="⇄ Đảo chiều", command=self.request_swap).grid(row=1, column=2, sticky="e", padx=6)
        controls.grid_columnconfigure(1, weight=1)
        if platform.system() == "Windows":
            ttk.Button(controls, text="Thiết lập tường lửa", command=self.allow_firewall).grid(
                row=0, column=2, columnspan=2, sticky="e")

        info_card = tk.Frame(self, bg=CARD, padx=14, pady=10)
        info_card.pack(fill="x", pady=(0, 12))
        self.info_label = tk.Label(info_card, textvariable=self.info, bg=CARD, fg=ACCENT,
                                   font=("Segoe UI", 10), justify="left", anchor="w")
        self.info_label.pack(fill="x")
        self.view = tk.Label(self, bg="#05080c", fg=MUTED, text="CHƯA CÓ TÍN HIỆU",
                             font=("Segoe UI", 15, "bold"))
        self.view.pack(fill="both", expand=True)
        self.view.pack_propagate(False)

    def allow_firewall(self) -> None:
        try:
            open_firewall()
            self.info.set("Đã gửi lệnh mở tường lửa. Hãy thử lại từ máy khác.")
        except Exception as error:
            self.info.set(f"Không mở được tường lửa: {error}")

    def request_swap(self) -> None:
        if not self.sender or time.monotonic() - self.sender.state.last_poll > 4:
            self.info.set("Chưa có máy WiCam nào đang nhận (trình duyệt không đảo chiều được).")
            return
        self.sender.state.swap_requested = True

    def toggle(self) -> None:
        if self.sender:
            self.stop()
            return
        try:
            self.sender = Sender(int(self.camera.get()), self.mic.get())
        except Exception as error:
            detail = str(error)
            self.info.set(detail)
            if "cryptography" in detail.lower():
                messagebox.showerror(
                    "Thiếu thành phần mã hóa TLS",
                    detail + "\n\nSau khi cài đặt, mở lại WiCam bằng run.bat.",
                    parent=self.winfo_toplevel(),
                )
            else:
                messagebox.showerror("Không thể bắt đầu gửi", detail, parent=self.winfo_toplevel())
            return
        self.sender.state.on_switch = self.peer.put
        self.button.configure(text="Dừng gửi")
        self.refresh()

    def refresh(self) -> None:
        sender = self.sender
        if not sender:
            return
        if not self.peer.empty():
            self.on_switch(self.peer.get())
            return
        if not sender.thread.is_alive():
            message = sender.error or "Đã dừng."
            self.stop()
            self.info.set(message)
            return
        addresses = "\n".join(f"https://{ip}:{PORT}" for ip in all_ips())
        challenge_display = sender.state.challenge_display()
        challenge_text = (
            "\nMÃ PHIÊN · ◆ là mã khác biệt\n" + challenge_display
            if challenge_display else "\nMã phiên 4 lựa chọn sẽ xuất hiện khi thiết bị khác yêu cầu kết nối."
        )
        self.info.set(f"Mở trên máy khác (cùng mạng):\n{addresses}\nPIN: {sender.state.pin}"
                      f"{challenge_text}\n{sender.error}")
        if sender.preview is not None and self.view.winfo_ismapped():
            image = Image.fromarray(cv2.cvtColor(sender.preview, cv2.COLOR_BGR2RGB))
            image.thumbnail((max(320, self.view.winfo_width()), max(180, self.view.winfo_height())))
            self.photo = ImageTk.PhotoImage(image)
            self.view.configure(image=self.photo)
        self.after(66, self.refresh)

    def stop(self) -> None:
        sender, self.sender = self.sender, None
        if sender:
            sender.stop()
        self.button.configure(text="Bắt đầu gửi")
        self.view.configure(image="")
        self.info.set("Chưa phát.")
