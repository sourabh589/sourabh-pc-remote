🖥️ Sourabh PC Remote (v3.0.1)

A fast, minimal, local Wi-Fi PC Remote Control built with Python, FastAPI, Uvicorn, PyAutoGUI, Pycaw, MSS, and a responsive HTML5 / CSS3 / Vanilla JS PWA frontend. Control your Windows PC from Android Chrome, any desktop browser, or the companion Android WebView APK.

✨ Features

Modern Minimal Dashboard: Matte obsidian & indigo UI with live CPU, RAM, Disk, Battery, and quick volume/media controls.

Ultra-Smooth Live Screen Mirroring: Low-latency mss + MJPEG streaming with tap-to-click, double-click, right-click, and zoom.

Multi-Touch Touchpad: 1-finger cursor move & tap, 2-finger scroll & right-click, drag-lock, and mouse buttons.

Full Keyboard & Hotkeys: Text input, D-Pad, F1–F12, and one-tap shortcuts (Ctrl+C, Ctrl+V, Alt+Tab, Win+D, Ctrl+Shift+Esc).

Application Launcher: Clean SVG-badged shortcuts for WhatsApp, Chrome, YouTube, ChatGPT, Gemini, Claude, Canva, File Explorer, Notepad, Calculator, Task Manager, Settings, plus custom shortcuts.

File Manager: Upload files from phone to PC, download files from PC, create folders, and open files remotely inside ~/PCRemote.

System Monitor & Power Controls: Live telemetry plus Lock, Sleep, Restart, and Shutdown controls.

Master Volume & Media (Pycaw): Smooth 0–100% Windows master volume slider, mute toggle, and media playback transport.

Windows Desktop GUI (pc_app.py): Shows your local Wi-Fi URL, PIN, scannable QR code, Firewall helper, and System Tray support.

🛠️ PC Server Setup (Windows 11)

1. Install Python Dependencies

Open Command Prompt inside the sourabh_pc_remote folder and run:

pip install -r requirements.txt


2. Run the Server

With Windows GUI & QR Code:

python pc_app.py


Or Terminal Mode:

python -m uvicorn main:app --host 0.0.0.0 --port 8765


(Allow Private networks if Windows Firewall prompts for port 8765.)

3. Auto-Start on Windows Boot (No CMD Window)

Because Windows Smart App Control blocks unsigned local .exe files, use Python's signed pythonw.exe:

Press Win + R, type shell:startup, and press Enter.

Create a shortcut with:

Target: pythonw.exe "C:\path\to\sourabh_pc_remote\pc_app.py"

Start in: C:\path\to\sourabh_pc_remote

Double-click the shortcut to launch without a CMD window.

📱 Connect from Your Phone

Ensure your PC and Android phone are on the same Wi-Fi network.

Option A (PWA — Instant): Open http://<YOUR-PC-IP>:8765 in Android Chrome, enter the PIN shown on your PC, and tap ⋮ → Install app.

Option B (Android APK): Use the companion Android WebView repository (SourabhPCRemote_Android) with GitHub Actions to build and install app-debug.apk.

🛡️ Security & License

Designed strictly for trusted local Wi-Fi networks (do not port-forward 8765 to the public internet).

Protected by PIN authentication and brute-force rate limiting.

Licensed under the MIT License — see LICENSE. https://www.google.com/search?q=LICENSE
