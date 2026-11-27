"""
SOURABH PC REMOTE v3.0.1 — Windows Desktop Software & Tray Launcher
Runs the FastAPI/Uvicorn server in a background thread and provides a
production Windows GUI with QR code pairing, PIN management, and System Tray support.
"""
from __future__ import annotations

import logging
import os
import socket
import subprocess
import sys
import threading
import tkinter as tk
from logging.handlers import RotatingFileHandler
from pathlib import Path
from tkinter import messagebox
import webbrowser

import uvicorn

try:
    import qrcode
    from PIL import ImageTk
    QR_AVAILABLE = True
except Exception:
    qrcode = None
    ImageTk = None
    QR_AVAILABLE = False

try:
    import pystray
    from PIL import Image
    TRAY_AVAILABLE = True
except Exception:
    pystray = None
    TRAY_AVAILABLE = False

# Ensure bundled PyInstaller resources resolve correctly
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys._MEIPASS)
else:
    BASE_DIR = Path(__file__).parent

sys.path.insert(0, str(BASE_DIR))
import main as server_mod  # noqa: E402

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

LOG_DIR = Path.home() / "PCRemote" / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        RotatingFileHandler(LOG_DIR / "server.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger("SourabhPCRemote")


def get_wifi_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


class PCRemoteDesktopApp:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title(f"{server_mod.APP_TITLE} v{server_mod.APP_VERSION}")
        self.root.geometry("430x560")
        self.root.resizable(False, False)
        self.root.configure(bg="#090d16")

        self.server: uvicorn.Server | None = None
        self.server_thread: threading.Thread | None = None
        self.tray_icon = None
        self.qr_photo = None

        self.ip = get_wifi_ip()
        self.url = f"http://{self.ip}:{server_mod.PORT}"

        self._build_ui()
        self.start_server()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def _build_ui(self) -> None:
        bg = "#0b0d11"
        card = "#12151c"
        fg = "#f1f5f9"
        muted = "#94a3b8"
        accent = "#6366f1"

        tk.Label(self.root, text="SOURABH PC REMOTE", font=("Segoe UI", 16, "bold"), bg=bg, fg=fg).pack(pady=(18, 2))
        tk.Label(self.root, text=f"Version {server_mod.APP_VERSION} · Windows Server", font=("Segoe UI", 10), bg=bg, fg=muted).pack()

        self.status_lbl = tk.Label(self.root, text="● Starting Server...", font=("Segoe UI", 10, "bold"), bg=bg, fg="#34d399")
        self.status_lbl.pack(pady=(8, 12))

        frame = tk.Frame(self.root, bg=card, bd=1, relief="solid", padx=16, pady=14)
        frame.pack(fill="x", padx=22)

        tk.Label(frame, text="Open on Android Chrome / Browser:", font=("Segoe UI", 9), bg=card, fg=muted).pack(anchor="w")
        self.url_lbl = tk.Label(frame, text=self.url, font=("Consolas", 13, "bold"), bg=card, fg="#93c5fd")
        self.url_lbl.pack(anchor="w", pady=(2, 8))

        tk.Label(frame, text="Pairing PIN:", font=("Segoe UI", 9), bg=card, fg=muted).pack(anchor="w")
        self.pin_lbl = tk.Label(frame, text=server_mod.PIN, font=("Consolas", 16, "bold"), bg=card, fg=fg)
        self.pin_lbl.pack(anchor="w", pady=(2, 4))

        self.qr_label = tk.Label(self.root, bg=bg)
        self.qr_label.pack(pady=14)
        self._render_qr()

        btn_row = tk.Frame(self.root, bg=bg)
        btn_row.pack(fill="x", padx=22, pady=4)
        tk.Button(btn_row, text="Copy URL", command=self.copy_url, bg=accent, fg="white", relief="flat", padx=12, pady=8).pack(side="left", expand=True, fill="x", padx=(0, 6))
        tk.Button(btn_row, text="Open Folder", command=self.open_share_dir, bg="#1e293b", fg=fg, relief="flat", padx=12, pady=8).pack(side="left", expand=True, fill="x", padx=(6, 0))

        btn_row2 = tk.Frame(self.root, bg=bg)
        btn_row2.pack(fill="x", padx=22, pady=6)
        tk.Button(btn_row2, text="Allow Firewall (Port 8765)", command=self.allow_firewall, bg="#1e293b", fg=fg, relief="flat", padx=12, pady=8).pack(side="left", expand=True, fill="x", padx=(0, 6))
        tk.Button(btn_row2, text="Quit Server", command=self.quit_app, bg="#7f1d1d", fg="white", relief="flat", padx=12, pady=8).pack(side="left", expand=True, fill="x", padx=(6, 0))

    def _render_qr(self) -> None:
        if not QR_AVAILABLE:
            self.qr_label.configure(text="Install 'qrcode' to display QR pairing code", fg="#94a3b8", font=("Segoe UI", 9))
            return
        qr = qrcode.QRCode(box_size=5, border=2)
        qr.add_data(self.url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
        self.qr_photo = ImageTk.PhotoImage(img)
        self.qr_label.configure(image=self.qr_photo)

    def start_server(self) -> None:
        config = uvicorn.Config(server_mod.app, host="0.0.0.0", port=server_mod.PORT, log_config=None)
        self.server = uvicorn.Server(config)
        self.server_thread = threading.Thread(target=self.server.run, daemon=True)
        self.server_thread.start()
        self.status_lbl.configure(text=f"● Running on Port {server_mod.PORT}", fg="#34d399")
        logger.info("Server started at %s", self.url)

    def copy_url(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(self.url)
        messagebox.showinfo("Copied", f"Copied {self.url} to clipboard.")

    def open_share_dir(self) -> None:
        path = str(server_mod.SHARE_DIR)
        if os.name == "nt":
            os.startfile(path)
        else:
            webbrowser.open(f"file://{path}")

    def allow_firewall(self) -> None:
        if os.name != "nt":
            messagebox.showinfo("Firewall", "Windows Firewall rule applies on Windows only.")
            return
        cmd = [
            "netsh", "advfirewall", "firewall", "add", "rule",
            "name=Sourabh PC Remote 8765", "dir=in", "action=allow",
            "protocol=TCP", f"localport={server_mod.PORT}", "profile=private",
        ]
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True)
            messagebox.showinfo("Firewall", f"Allowed TCP port {server_mod.PORT} on Private Wi-Fi networks.")
        except Exception:
            messagebox.showwarning("Admin Required", "Run as Administrator once to add the Windows Firewall rule.")

    def on_close(self) -> None:
        if TRAY_AVAILABLE and self.tray_icon is None:
            self.root.withdraw()
            self._start_tray()
        else:
            self.quit_app()

    def _start_tray(self) -> None:
        icon_img = Image.new("RGB", (64, 64), "#2563eb")
        menu = pystray.Menu(
            pystray.MenuItem("Open Control Panel", lambda: self.root.after(0, self.root.deiconify)),
            pystray.MenuItem("Quit", lambda: self.root.after(0, self.quit_app)),
        )
        self.tray_icon = pystray.Icon("SourabhPCRemote", icon_img, "Sourabh PC Remote", menu)
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def quit_app(self) -> None:
        if self.server:
            self.server.should_exit = True
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    PCRemoteDesktopApp().run()
