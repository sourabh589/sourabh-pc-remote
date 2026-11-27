# Sourabh PC Remote — Version 3.0.1 (Production Bundle)

Web-based local Wi-Fi PC remote control powered by **FastAPI**, **Uvicorn**, **PyAutoGUI**, **Pycaw**, and a responsive **HTML5 / CSS3 / Vanilla JS** PWA frontend, plus a **Windows Desktop Launcher (`pc_app.py`)** and **PyInstaller `.exe` builder (`build_windows_exe.bat`)**.

## 1. Run as Windows Desktop Software (or Build `.exe`)
- **Quick Run (GUI + QR Code + Tray):**
  1. Double-click `run_windows.bat` (for terminal server) **or** run `python pc_app.py` for the Windows Desktop GUI with QR Code pairing & System Tray.
- **Build Standalone `SourabhPCRemote.exe`:**
  1. Double-click `build_windows_exe.bat` on your Windows 11 PC.
  2. It installs dependencies + PyInstaller and outputs `dist\SourabhPCRemote.exe`.

## 2. Install as Mobile App (PWA on Android Chrome)
1. Open `http://<YOUR-PC-IP>:8765` in **Android Chrome** (or scan the QR code in `pc_app.py`).
2. Enter your PIN to connect.
3. Tap **Install App** (or Chrome Menu → **Add to Home screen**) to install it as a standalone app.

## Security Notes
- Designed for trusted home/local Wi-Fi networks only. Do not expose port `8765` to the public internet.
- Rate-limiting locks out repeated failed PIN attempts for 60 seconds.
- File manager operations are strictly sandboxed to `~/PCRemote`.
