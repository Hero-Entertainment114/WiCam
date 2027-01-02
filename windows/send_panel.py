"""The "send" tab of the desktop window."""
from __future__ import annotations

import queue
import time
import tkinter as tk
from tkinter import messagebox, ttk

import cv2
from PIL import Image, ImageTk

import platform
from i18n import translate
from ui_theme import RoundedSurface, BG, CARD, FIELD, TEXT, MUTED, ACCENT

from sender import PORT, Sender, all_ips, open_firewall

class SendPanel(tk.Frame):
    def __init__(self, parent: tk.Widget, on_switch, language: str = "en") -> None:
        super().__init__(parent, bg=BG, padx=22, pady=20)
        self.language = language
        self.sender: Sender | None = None
        self.on_switch = on_switch
        self.peer: queue.Queue = queue.Queue()
        self.photo = None
        self.camera = tk.StringVar(value="0")
        self.mic = tk.BooleanVar(value=True)
        self.info = tk.StringVar(value=self.t("send_idle"))
        heading = tk.Frame(self, bg=BG)
        heading.pack(fill="x", pady=(0, 12))
        tk.Label(heading, text=self.t("send_title").upper(), bg=BG, fg=ACCENT,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w")
        tk.Label(heading, text=self.t("send_caption"), bg=BG, fg=MUTED,
                 font=("Segoe UI", 10), wraplength=820, justify="left").pack(anchor="w", pady=(4, 0))

        controls = RoundedSurface(self, fill=CARD, padx=14, pady=12)
        controls.pack(fill="x", pady=(0, 12))
        tk.Label(controls, text=self.t("camera"), bg=CARD, fg=MUTED, font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Combobox(controls, textvariable=self.camera, values=["0", "1", "2", "3"], width=5,
                     state="readonly").grid(row=1, column=0, sticky="ew", pady=(5, 0), padx=(0, 12))
        ttk.Checkbutton(controls, text=self.t("send_mic"), variable=self.mic).grid(
            row=1, column=1, sticky="w", padx=6, pady=(5, 0))
        self.button = ttk.Button(controls, text=self.t("start_send"), style="Accent.TButton", command=self.toggle)
        self.button.grid(row=1, column=3, sticky="e", padx=(8, 0))
        ttk.Button(controls, text=self.t("switch"), command=self.request_swap).grid(row=1, column=2, sticky="e", padx=6)
        controls.grid_columnconfigure(1, weight=1)
        if platform.system() == "Windows":
            ttk.Button(controls, text=self.t("firewall"), command=self.allow_firewall).grid(
                row=0, column=2, columnspan=2, sticky="e")

        info_card = RoundedSurface(self, fill=CARD, padx=14, pady=10)
        info_card.pack(fill="x", pady=(0, 12))
        self.info_label = tk.Label(info_card, textvariable=self.info, bg=CARD, fg=ACCENT,
                                   font=("Segoe UI", 10), justify="left", anchor="w")
        self.info_label.pack(fill="x")
        view_surface = RoundedSurface(self, fill="#05080c", padx=10, pady=10)
        view_surface.pack(fill="both", expand=True)
        self.view = tk.Label(view_surface, bg="#05080c", fg=MUTED, text=self.t("no_signal").upper(),
                             font=("Segoe UI", 15, "bold"))
        self.view.pack(fill="both", expand=True)
        view_surface.pack_propagate(False)

    def t(self, key: str, **values: object) -> str:
        return translate(self.language, key, **values)

    def set_language(self, language: str) -> None:
        self.language = language

    def allow_firewall(self) -> None:
        try:
            open_firewall()
            self.info.set(self.t("send_firewall"))
        except Exception as error:
            self.info.set(self.t("firewall_error", error=error))

    def request_swap(self) -> None:
        if not self.sender or time.monotonic() - self.sender.state.last_poll > 4:
            self.info.set(self.t("send_no_receiver"))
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
                    self.t("tls_missing_title"),
                    detail + "\n\n" + self.t("restart_run_bat"),
                    parent=self.winfo_toplevel(),
                )
            else:
                messagebox.showerror(self.t("send_start_error_title"), detail, parent=self.winfo_toplevel())
            return
        self.sender.state.on_switch = self.peer.put
        self.button.configure(text=self.t("stop_send"))
        self.refresh()

    def refresh(self) -> None:
        sender = self.sender
        if not sender:
            return
        if not self.peer.empty():
            self.on_switch(self.peer.get())
            return
        if not sender.thread.is_alive():
            message = sender.error or self.t("send_stopped")
            self.stop()
            self.info.set(message)
            return
        addresses = "\n".join(f"https://{ip}:{PORT}" for ip in all_ips())
        challenge_display = sender.state.challenge_display()
        challenge_text = (
            "\n" + self.t("send_code_label") + "\n" + challenge_display
            if challenge_display else "\n" + self.t("send_code_wait")
        )
        self.info.set(f"{self.t('send_open')}\n{addresses}\n{self.t('send_code')} {sender.state.pin}"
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
        self.button.configure(text=self.t("start_send"))
        self.view.configure(image="")
        self.info.set(self.t("send_idle"))
