"""The "send" tab of the desktop window."""
from __future__ import annotations

import queue
import time
import tkinter as tk
from tkinter import ttk

import cv2
from PIL import Image, ImageTk

import platform

from sender import PORT, Sender, all_ips, open_firewall

BG, TEXT, ACCENT = "#0b0f14", "#f2f5f8", "#6ee7c0"


class SendPanel(tk.Frame):
    def __init__(self, parent: tk.Widget, on_switch) -> None:
        super().__init__(parent, bg=BG, padx=14, pady=10)
        self.sender: Sender | None = None
        self.on_switch = on_switch
        self.peer: queue.Queue = queue.Queue()
        self.photo = None
        self.camera = tk.StringVar(value="0")
        self.mic = tk.BooleanVar(value=True)
        self.info = tk.StringVar(value="Chưa phát.")
        row = tk.Frame(self, bg=BG)
        row.pack(fill="x")
        tk.Label(row, text="Camera số", bg=BG, fg=TEXT).pack(side="left")
        ttk.Combobox(row, textvariable=self.camera, values=["0", "1", "2", "3"], width=4,
                     state="readonly").pack(side="left", padx=8)
        ttk.Checkbutton(row, text="Gửi microphone mặc định", variable=self.mic).pack(side="left")
        self.button = ttk.Button(row, text="Bắt đầu gửi", style="Accent.TButton", command=self.toggle)
        self.button.pack(side="right")
        ttk.Button(row, text="⇄ Đảo chiều (chuyển sang nhận)", command=self.request_swap).pack(side="right", padx=8)
        tk.Label(self, textvariable=self.info, bg=BG, fg=ACCENT, font=("Consolas", 14), justify="left").pack(fill="x", pady=8)
        if platform.system() == "Windows":
            ttk.Button(self, text="Máy khác không vào được? Mở tường lửa Windows",
                       command=self.allow_firewall).pack(anchor="w", pady=(0, 8))
        self.view = tk.Label(self, bg="#000000")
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
            self.info.set(str(error))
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
        self.info.set(f"Mở trên máy khác (cùng mạng):\n{addresses}\nPIN: {sender.state.pin}\n"
                      f"Mã bảo mật: {sender.code}\n{sender.error}")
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
