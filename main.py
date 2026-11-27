"""
SOURABH PC REMOTE - Version 3.0.1
Local Wi-Fi Web-Based PC Remote Control Server
Stack: Python, FastAPI, Uvicorn, PyAutoGUI, Pycaw
"""
from __future__ import annotations

import io
import json
import os
import platform
import random
import secrets
import shutil
import socket
import subprocess
import time
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from fastapi import FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

try:
    import pyautogui
    pyautogui.FAILSAFE = False
    pyautogui.PAUSE = 0
except Exception:
    pyautogui = None

try:
    import mss
except Exception:
    mss = None

try:
    import psutil
except Exception:
    psutil = None

try:
    from PIL import Image, ImageDraw
except Exception:
    Image = None
    ImageDraw = None

try:
    from ctypes import POINTER, cast
    from comtypes import CLSCTX_ALL
    import comtypes
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    PYCAW_AVAILABLE = True
except Exception:
    AudioUtilities = None
    IAudioEndpointVolume = None
    CLSCTX_ALL = None
    comtypes = None
    PYCAW_AVAILABLE = False

APP_VERSION = "3.0.1"
APP_TITLE = "Sourabh PC Remote"
PORT = int(os.environ.get("REMOTE_PORT", "8765"))
OS_NAME = platform.system()
BASE = Path(__file__).parent
STATIC_DIR = BASE / "static"
SHARE_DIR = Path.home() / "PCRemote"
PIN_FILE = Path.home() / ".sourabh_pc_remote_pin"
LEGACY_PIN_FILE = Path.home() / ".pc_remote_pin"
APPS_FILE = Path.home() / ".sourabh_pc_remote_apps.json"

SHARE_DIR.mkdir(parents=True, exist_ok=True)


def resolve_pin() -> tuple[str, bool]:
    env_pin = os.environ.get("REMOTE_PIN", "").strip()
    if env_pin and env_pin != "CHANGE-ME":
        return env_pin, False
    for pf in (PIN_FILE, LEGACY_PIN_FILE):
        try:
            saved = pf.read_text(encoding="utf-8").strip()
            if saved:
                return saved, False
        except OSError:
            pass
    generated = f"{random.randint(0, 999999):06d}"
    try:
        PIN_FILE.write_text(generated, encoding="utf-8")
    except OSError:
        pass
    return generated, True


PIN, PIN_AUTO_GENERATED = resolve_pin()

SESSIONS: dict[str, float] = {}
SESSION_TTL = 8 * 60 * 60
FAILED_LOGINS: dict[str, list[float]] = {}  # ip -> [count, locked_until]

DEFAULT_APPS = [
    {"id": "whatsapp", "name": "WhatsApp", "icon": "💬", "target": "whatsapp:", "fallback": "https://web.whatsapp.com", "builtin": True},
    {"id": "chrome", "name": "Chrome", "icon": "🌐", "target": "chrome", "fallback": "https://www.google.com", "builtin": True},
    {"id": "youtube", "name": "YouTube", "icon": "▶️", "target": "https://www.youtube.com", "builtin": True},
    {"id": "chatgpt", "name": "ChatGPT", "icon": "🤖", "target": "https://chatgpt.com", "builtin": True},
    {"id": "gemini", "name": "Gemini", "icon": "✨", "target": "https://gemini.google.com", "builtin": True},
    {"id": "claude", "name": "Claude", "icon": "🧠", "target": "https://claude.ai", "builtin": True},
    {"id": "canva", "name": "Canva", "icon": "🎨", "target": "https://www.canva.com", "builtin": True},
    {"id": "explorer", "name": "File Explorer", "icon": "📁", "target": "explorer", "builtin": True},
    {"id": "pcremote_dir", "name": "PCRemote Folder", "icon": "📂", "target": str(SHARE_DIR), "builtin": True},
    {"id": "notepad", "name": "Notepad", "icon": "📝", "target": "notepad", "builtin": True},
    {"id": "calc", "name": "Calculator", "icon": "🧮", "target": "calc", "builtin": True},
    {"id": "taskmgr", "name": "Task Manager", "icon": "📊", "target": "taskmgr", "builtin": True},
    {"id": "settings", "name": "Windows Settings", "icon": "⚙️", "target": "ms-settings:", "builtin": True},
]


def load_custom_apps() -> list[dict]:
    if not APPS_FILE.exists():
        return []
    try:
        data = json.loads(APPS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_custom_apps(apps: list[dict]) -> None:
    APPS_FILE.write_text(json.dumps(apps, indent=2), encoding="utf-8")


def get_all_apps() -> list[dict]:
    return DEFAULT_APPS + load_custom_apps()


def get_local_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    ip = get_local_ip()
    print("=" * 56)
    print(f"  {APP_TITLE} v{APP_VERSION} is running")
    print(f"  Open on phone/browser : http://{ip}:{PORT}")
    print(f"  Localhost             : http://127.0.0.1:{PORT}")
    print(f"  PIN                   : {PIN}" + (" (auto-saved)" if PIN_AUTO_GENERATED else ""))
    print(f"  Shared Files Folder   : {SHARE_DIR}")
    print("=" * 56)
    yield


app = FastAPI(title=APP_TITLE, version=APP_VERSION, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# ---------------------------------------------------------------------------
# Pydantic Models (preserving all existing API schemas)
# ---------------------------------------------------------------------------
class Login(BaseModel):
    pin: str


class Move(BaseModel):
    dx: float = Field(ge=-1000, le=1000)
    dy: float = Field(ge=-1000, le=1000)


class Click(BaseModel):
    button: str = "left"


class Scroll(BaseModel):
    amount: int = Field(ge=-50, le=50)


class KeyPress(BaseModel):
    key: str


class HotkeyPress(BaseModel):
    keys: list[str] = Field(min_length=1, max_length=4)


class TextInput(BaseModel):
    text: str = Field(max_length=1000)


class ScreenClick(BaseModel):
    x_ratio: float = Field(ge=0.0, le=1.0)
    y_ratio: float = Field(ge=0.0, le=1.0)
    button: str = "left"
    double: bool = False


class VolumeSet(BaseModel):
    level: int = Field(ge=0, le=100)


class AppLaunch(BaseModel):
    id: str


class AppCreate(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    icon: str = Field(default="🚀", max_length=8)
    target: str = Field(min_length=1, max_length=300)
    fallback: Optional[str] = Field(default=None, max_length=300)


class FileMkdir(BaseModel):
    path: str = ""
    name: str = Field(min_length=1, max_length=100)


class FilePathReq(BaseModel):
    path: str


class PowerAction(BaseModel):
    action: str


# ---------------------------------------------------------------------------
# Auth & Guards
# ---------------------------------------------------------------------------
def require_session(authorization: str | None, query_token: str | None = None) -> str:
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:].strip()
    elif query_token:
        token = query_token.strip()

    if not token:
        raise HTTPException(401, "Pair this device first.")

    expiry = SESSIONS.get(token)
    if not expiry or expiry < time.time():
        SESSIONS.pop(token, None)
        raise HTTPException(401, "Session expired. Pair again.")
    return token


def check_automation():
    if pyautogui is None:
        raise HTTPException(503, "PyAutoGUI is not available. Install requirements and restart the server.")


def safe_share_path(rel_path: str) -> Path:
    cleaned = (rel_path or "").replace("\\", "/").lstrip("/")
    target = (SHARE_DIR / cleaned).resolve()
    root = SHARE_DIR.resolve()
    if target != root and root not in target.parents:
        raise HTTPException(400, "Invalid path outside PCRemote folder.")
    return target


def get_pycaw_endpoint():
    if not PYCAW_AVAILABLE or OS_NAME != "Windows":
        return None, False
    initialized = False
    try:
        comtypes.CoInitialize()
        initialized = True
    except Exception:
        pass
    try:
        devices = AudioUtilities.GetSpeakers()
        # Newer pycaw (>=20240210 / 2025+) exposes EndpointVolume directly on AudioDevice
        if hasattr(devices, "EndpointVolume") and devices.EndpointVolume is not None:
            return devices.EndpointVolume, initialized
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        volume = cast(interface, POINTER(IAudioEndpointVolume))
        return volume, initialized
    except Exception:
        if initialized:
            try:
                comtypes.CoUninitialize()
            except Exception:
                pass
        return None, False


def release_com(initialized: bool):
    if initialized and comtypes is not None:
        try:
            comtypes.CoUninitialize()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# PWA & Static Routes
# ---------------------------------------------------------------------------
@app.get("/")
def home():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/manifest.webmanifest")
@app.get("/manifest.json")
def manifest():
    return FileResponse(STATIC_DIR / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript")


def generate_icon_png(size: int) -> bytes:
    if Image is None or ImageDraw is None:
        return (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\rIDATx\x9cc`\x00\x00\x00\x02"
            b"\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
        )
    img = Image.new("RGBA", (size, size), (11, 13, 17, 255))
    d = ImageDraw.Draw(img)
    pad = int(size * 0.10)
    r = int(size * 0.20)
    stroke = max(3, int(size * 0.032))
    d.rounded_rectangle([pad, pad, size - pad, size - pad], radius=r, fill=(23, 27, 36, 255), outline=(99, 102, 241, 255), width=stroke)
    d.rounded_rectangle([int(size * 0.23), int(size * 0.26), int(size * 0.77), int(size * 0.63)], radius=int(size * 0.06), fill=(99, 102, 241, 255))
    dot_r = max(4, int(size * 0.055))
    cx, cy = size // 2, int(size * 0.445)
    d.ellipse([cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r], fill=(52, 211, 153, 255))
    d.rectangle([cx - stroke, int(size * 0.64), cx + stroke, int(size * 0.73)], fill=(244, 245, 247, 255))
    d.rounded_rectangle([int(size * 0.34), int(size * 0.73), int(size * 0.66), int(size * 0.78)], radius=max(2, stroke // 2), fill=(244, 245, 247, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@app.get("/icon-192.png")
def icon_192():
    return Response(generate_icon_png(192), media_type="image/png")


@app.get("/icon-512.png")
@app.get("/icon.png")
def icon_512():
    return Response(generate_icon_png(512), media_type="image/png")


# ---------------------------------------------------------------------------
# Auth Endpoints
# ---------------------------------------------------------------------------
@app.post("/api/login")
def login(data: Login, request: Request):
    ip = request.client.host if request.client else "unknown"
    count, locked_until = FAILED_LOGINS.get(ip, [0.0, 0.0])
    if locked_until > time.time():
        wait_sec = int(locked_until - time.time()) + 1
        raise HTTPException(429, f"Too many failed attempts. Try again in {wait_sec}s.")

    if not secrets.compare_digest(data.pin.strip(), PIN):
        count += 1
        if count >= 5:
            FAILED_LOGINS[ip] = [0.0, time.time() + 60]
            raise HTTPException(429, "Too many failed attempts. Locked for 60s.")
        FAILED_LOGINS[ip] = [count, 0.0]
        raise HTTPException(401, "Incorrect PIN.")

    FAILED_LOGINS.pop(ip, None)
    token = secrets.token_urlsafe(32)
    SESSIONS[token] = time.time() + SESSION_TTL
    return {
        "token": token,
        "version": APP_VERSION,
        "hostname": platform.node(),
        "os": OS_NAME,
    }


@app.post("/api/logout")
def logout(authorization: str | None = Header(default=None)):
    token = require_session(authorization)
    SESSIONS.pop(token, None)
    return {"ok": True}


@app.get("/api/info")
def server_info(authorization: str | None = Header(default=None)):
    require_session(authorization)
    screen_w, screen_h = (pyautogui.size() if pyautogui else (1920, 1080))
    return {
        "app": APP_TITLE,
        "version": APP_VERSION,
        "hostname": platform.node(),
        "os": f"{OS_NAME} {platform.release()}",
        "ip": get_local_ip(),
        "port": PORT,
        "screen": {"width": screen_w, "height": screen_h},
        "share_dir": str(SHARE_DIR),
        "capabilities": {
            "automation": pyautogui is not None,
            "pycaw": PYCAW_AVAILABLE and OS_NAME == "Windows",
            "psutil": psutil is not None,
            "pillow": Image is not None,
        },
    }


# ---------------------------------------------------------------------------
# Mouse & Touchpad Endpoints (Existing + Upgraded)
# ---------------------------------------------------------------------------
@app.post("/api/mouse/move")
def mouse_move(data: Move, authorization: str | None = Header(default=None)):
    require_session(authorization)
    check_automation()
    pyautogui.moveRel(data.dx, data.dy, duration=0)
    return {"ok": True}


@app.post("/api/mouse/click")
def mouse_click(data: Click, authorization: str | None = Header(default=None)):
    require_session(authorization)
    check_automation()
    if data.button not in ("left", "right", "middle"):
        raise HTTPException(400, "Unsupported mouse button.")
    pyautogui.click(button=data.button)
    return {"ok": True}


@app.post("/api/mouse/double-click")
def mouse_double_click(data: Click, authorization: str | None = Header(default=None)):
    require_session(authorization)
    check_automation()
    if data.button not in ("left", "right", "middle"):
        raise HTTPException(400, "Unsupported mouse button.")
    pyautogui.doubleClick(button=data.button)
    return {"ok": True}


@app.post("/api/mouse/down")
def mouse_down(data: Click, authorization: str | None = Header(default=None)):
    require_session(authorization)
    check_automation()
    if data.button not in ("left", "right", "middle"):
        raise HTTPException(400, "Unsupported mouse button.")
    pyautogui.mouseDown(button=data.button)
    return {"ok": True}


@app.post("/api/mouse/up")
def mouse_up(data: Click, authorization: str | None = Header(default=None)):
    require_session(authorization)
    check_automation()
    if data.button not in ("left", "right", "middle"):
        raise HTTPException(400, "Unsupported mouse button.")
    pyautogui.mouseUp(button=data.button)
    return {"ok": True}


@app.post("/api/mouse/scroll")
def mouse_scroll(data: Scroll, authorization: str | None = Header(default=None)):
    require_session(authorization)
    check_automation()
    pyautogui.scroll(data.amount * (1 if OS_NAME == "Darwin" else 40))
    return {"ok": True}


# ---------------------------------------------------------------------------
# Keyboard Endpoints (Existing + Extended Keys & Hotkeys)
# ---------------------------------------------------------------------------
ALLOWED_KEYS = {
    "enter", "backspace", "tab", "esc", "space",
    "up", "down", "left", "right",
    "home", "end", "pageup", "pagedown", "delete", "insert",
    "capslock", "printscreen", "win", "winleft",
    "ctrl", "alt", "shift",
    "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8", "f9", "f10", "f11", "f12",
    "volumeup", "volumedown", "volumemute", "playpause", "nexttrack", "prevtrack", "stop",
    "a", "c", "d", "f", "r", "s", "v", "w", "x", "z",
}


@app.post("/api/keyboard/key")
def keyboard_key(data: KeyPress, authorization: str | None = Header(default=None)):
    require_session(authorization)
    check_automation()
    key = data.key.lower().strip()
    if key not in ALLOWED_KEYS:
        raise HTTPException(400, f"Key '{key}' is not in the allowed list.")
    pyautogui.press(key)
    return {"ok": True}


@app.post("/api/keyboard/hotkey")
def keyboard_hotkey(data: HotkeyPress, authorization: str | None = Header(default=None)):
    require_session(authorization)
    check_automation()
    keys = [k.lower().strip() for k in data.keys]
    for k in keys:
        if k not in ALLOWED_KEYS:
            raise HTTPException(400, f"Key '{k}' is not in the allowed list.")
    pyautogui.hotkey(*keys)
    return {"ok": True}


@app.post("/api/keyboard/type")
def keyboard_type(data: TextInput, authorization: str | None = Header(default=None)):
    require_session(authorization)
    check_automation()
    pyautogui.write(data.text, interval=0.01)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Media & Volume Endpoints (Existing + Pycaw Integration)
# ---------------------------------------------------------------------------
@app.post("/api/media/{action}")
def media(action: str, authorization: str | None = Header(default=None)):
    require_session(authorization)
    check_automation()
    keys = {
        "play-pause": "playpause",
        "next": "nexttrack",
        "previous": "prevtrack",
        "mute": "volumemute",
        "stop": "stop",
    }
    if action not in keys:
        raise HTTPException(400, "Unsupported media action.")
    pyautogui.press(keys[action])
    return {"ok": True}


@app.get("/api/volume/status")
def volume_status(authorization: str | None = Header(default=None)):
    require_session(authorization)
    endpoint, init = get_pycaw_endpoint()
    if endpoint is None:
        return {"level": None, "muted": None, "pycaw": False}
    try:
        scalar = endpoint.GetMasterVolumeLevelScalar()
        muted = bool(endpoint.GetMute())
        return {"level": int(round(scalar * 100)), "muted": muted, "pycaw": True}
    finally:
        release_com(init)


@app.post("/api/volume/set")
def volume_set(data: VolumeSet, authorization: str | None = Header(default=None)):
    require_session(authorization)
    endpoint, init = get_pycaw_endpoint()
    if endpoint is not None:
        try:
            endpoint.SetMasterVolumeLevelScalar(data.level / 100.0, None)
            return {"ok": True, "level": data.level, "pycaw": True}
        finally:
            release_com(init)
    raise HTTPException(503, "Direct volume slider requires Pycaw on Windows.")


@app.post("/api/volume/{action}")
def volume(action: str, authorization: str | None = Header(default=None)):
    require_session(authorization)
    if action not in ("up", "down", "mute"):
        raise HTTPException(400, "Unsupported volume action.")

    endpoint, init = get_pycaw_endpoint()
    if endpoint is not None:
        try:
            if action == "mute":
                current_mute = bool(endpoint.GetMute())
                endpoint.SetMute(0 if current_mute else 1, None)
            else:
                cur = endpoint.GetMasterVolumeLevelScalar()
                step = 0.05 if action == "up" else -0.05
                nxt = max(0.0, min(1.0, cur + step))
                endpoint.SetMasterVolumeLevelScalar(nxt, None)
            return {
                "ok": True,
                "level": int(round(endpoint.GetMasterVolumeLevelScalar() * 100)),
                "muted": bool(endpoint.GetMute()),
                "pycaw": True,
            }
        finally:
            release_com(init)

    if OS_NAME == "Windows":
        try:
            import ctypes
            vk = {"up": 0xAF, "down": 0xAE, "mute": 0xAD}[action]
            ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
            ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
            return {"ok": True, "pycaw": False, "fallback": "win32"}
        except Exception:
            pass
    check_automation()
    pyautogui.press({"up": "volumeup", "down": "volumedown", "mute": "volumemute"}[action])
    return {"ok": True, "pycaw": False}


# ---------------------------------------------------------------------------
# Live Screen Mirroring Endpoints
# ---------------------------------------------------------------------------
def capture_jpeg_frame(quality: int = 55, max_width: int = 1280) -> bytes:
    if Image is None:
        raise HTTPException(503, "Pillow is required for screen mirroring.")
    img = None
    if mss is not None:
        try:
            with mss.mss() as sct:
                mon = sct.monitors[1]
                raw = sct.grab(mon)
                img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        except Exception:
            img = None
    if img is None:
        check_automation()
        img = pyautogui.screenshot().convert("RGB")
    if img.width > max_width:
        ratio = max_width / float(img.width)
        img = img.resize((max_width, int(img.height * ratio)), Image.Resampling.BILINEAR)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=False)
    return buf.getvalue()


@app.get("/api/screen/frame")
def screen_frame(
    quality: int = Query(default=55, ge=20, le=95),
    max_width: int = Query(default=1280, ge=320, le=2560),
    token: str | None = Query(default=None),
    authorization: str | None = Header(default=None),
):
    require_session(authorization, query_token=token)
    return Response(
        capture_jpeg_frame(quality=quality, max_width=max_width),
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )


@app.get("/api/screen/mjpeg")
def screen_mjpeg(
    quality: int = Query(default=55, ge=20, le=95),
    max_width: int = Query(default=1280, ge=320, le=2560),
    interval_ms: int = Query(default=45, ge=20, le=1000),
    token: str | None = Query(default=None),
    authorization: str | None = Header(default=None),
):
    require_session(authorization, query_token=token)

    def gen():
        delay = interval_ms / 1000.0
        while True:
            t0 = time.perf_counter()
            try:
                frame = capture_jpeg_frame(quality=quality, max_width=max_width)
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    + f"Content-Length: {len(frame)}\r\n\r\n".encode()
                    + frame
                    + b"\r\n"
                )
            except Exception:
                break
            elapsed = time.perf_counter() - t0
            if delay > elapsed:
                time.sleep(delay - elapsed)

    return StreamingResponse(
        gen(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )


@app.post("/api/screen/click")
def screen_click(data: ScreenClick, authorization: str | None = Header(default=None)):
    require_session(authorization)
    check_automation()
    if data.button not in ("left", "right", "middle"):
        raise HTTPException(400, "Unsupported mouse button.")
    w, h = pyautogui.size()
    tx = max(0, min(w - 1, int(data.x_ratio * w)))
    ty = max(0, min(h - 1, int(data.y_ratio * h)))
    pyautogui.moveTo(tx, ty, duration=0)
    if data.double:
        pyautogui.doubleClick(button=data.button)
    else:
        pyautogui.click(button=data.button)
    return {"ok": True, "x": tx, "y": ty}


# ---------------------------------------------------------------------------
# Applications & Shortcuts Endpoints
# ---------------------------------------------------------------------------
def open_target(target: str, fallback: str | None = None):
    try:
        if target.startswith(("http://", "https://")):
            webbrowser.open(target)
        elif OS_NAME == "Windows":
            os.startfile(target)
        elif OS_NAME == "Darwin":
            subprocess.Popen(["open", target])
        else:
            subprocess.Popen(["xdg-open", target])
    except Exception as exc:
        if fallback:
            webbrowser.open(fallback)
        else:
            raise HTTPException(500, f"Could not open target: {exc}")


@app.get("/api/apps")
def list_apps(authorization: str | None = Header(default=None)):
    require_session(authorization)
    return {"apps": get_all_apps()}


@app.post("/api/apps/launch")
def launch_app(data: AppLaunch, authorization: str | None = Header(default=None)):
    require_session(authorization)
    apps = get_all_apps()
    match = next((a for a in apps if a["id"] == data.id), None)
    if not match:
        raise HTTPException(404, "Application shortcut not found.")
    open_target(match["target"], match.get("fallback"))
    return {"ok": True, "launched": match["name"]}


@app.post("/api/apps/add")
def add_app(data: AppCreate, authorization: str | None = Header(default=None)):
    require_session(authorization)
    custom = load_custom_apps()
    new_app = {
        "id": f"custom_{secrets.token_hex(4)}",
        "name": data.name.strip(),
        "icon": data.icon.strip() or "🚀",
        "target": data.target.strip(),
        "fallback": data.fallback.strip() if data.fallback else None,
        "builtin": False,
    }
    custom.append(new_app)
    save_custom_apps(custom)
    return {"ok": True, "app": new_app}


@app.delete("/api/apps/{app_id}")
def delete_app(app_id: str, authorization: str | None = Header(default=None)):
    require_session(authorization)
    custom = load_custom_apps()
    filtered = [a for a in custom if a.get("id") != app_id]
    if len(filtered) == len(custom):
        raise HTTPException(404, "Custom shortcut not found (built-in apps cannot be deleted).")
    save_custom_apps(filtered)
    return {"ok": True}


# ---------------------------------------------------------------------------
# File Manager Endpoints (Scoped to ~/PCRemote)
# ---------------------------------------------------------------------------
@app.get("/api/files/list")
def files_list(
    path: str = Query(default=""),
    authorization: str | None = Header(default=None),
):
    require_session(authorization)
    target = safe_share_path(path)
    if not target.exists() or not target.is_dir():
        raise HTTPException(404, "Directory not found.")

    items = []
    for entry in target.iterdir():
        try:
            st = entry.stat()
            rel = str(entry.relative_to(SHARE_DIR)).replace("\\", "/")
            items.append({
                "name": entry.name,
                "path": rel,
                "is_dir": entry.is_dir(),
                "size": 0 if entry.is_dir() else st.st_size,
                "modified": int(st.st_mtime),
            })
        except OSError:
            continue

    items.sort(key=lambda x: (not x["is_dir"], -x["modified"], x["name"].lower()))
    rel_cur = "" if target == SHARE_DIR.resolve() else str(target.relative_to(SHARE_DIR.resolve())).replace("\\", "/")
    return {"cwd": rel_cur, "root": str(SHARE_DIR), "items": items}


@app.post("/api/files/upload")
async def files_upload(
    files: list[UploadFile] = File(...),
    path: str = Form(default=""),
    authorization: str | None = Header(default=None),
):
    require_session(authorization)
    dest_dir = safe_share_path(path)
    if not dest_dir.exists() or not dest_dir.is_dir():
        raise HTTPException(404, "Upload directory not found.")

    saved = []
    for up in files:
        raw_name = os.path.basename(up.filename or "file").strip() or "file"
        candidate = dest_dir / raw_name
        stem, suffix, idx = candidate.stem, candidate.suffix, 1
        while candidate.exists():
            candidate = dest_dir / f"{stem} ({idx}){suffix}"
            idx += 1
        with open(candidate, "wb") as out:
            while chunk := await up.read(1024 * 1024):
                out.write(chunk)
        saved.append(candidate.name)
    return {"ok": True, "uploaded": saved}


@app.get("/api/files/download")
def files_download(
    path: str = Query(...),
    token: str | None = Query(default=None),
    authorization: str | None = Header(default=None),
):
    require_session(authorization, query_token=token)
    target = safe_share_path(path)
    if not target.exists() or not target.is_file():
        raise HTTPException(404, "File not found.")
    return FileResponse(
        target,
        media_type="application/octet-stream",
        filename=target.name,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(target.name)}"},
    )


@app.post("/api/files/mkdir")
def files_mkdir(data: FileMkdir, authorization: str | None = Header(default=None)):
    require_session(authorization)
    parent = safe_share_path(data.path)
    name = os.path.basename(data.name).strip()
    if not name or name in (".", ".."):
        raise HTTPException(400, "Invalid folder name.")
    new_dir = parent / name
    new_dir.mkdir(parents=True, exist_ok=True)
    return {"ok": True, "name": name}


@app.post("/api/files/delete")
def files_delete(data: FilePathReq, authorization: str | None = Header(default=None)):
    require_session(authorization)
    target = safe_share_path(data.path)
    if target == SHARE_DIR.resolve():
        raise HTTPException(400, "Cannot delete root PCRemote folder.")
    if not target.exists():
        raise HTTPException(404, "Item not found.")
    if target.is_dir():
        shutil.rmtree(target)
    else:
        target.unlink()
    return {"ok": True}


@app.post("/api/files/open")
def files_open(data: FilePathReq, authorization: str | None = Header(default=None)):
    require_session(authorization)
    target = safe_share_path(data.path)
    if not target.exists():
        raise HTTPException(404, "Item not found.")
    open_target(str(target))
    return {"ok": True}


# ---------------------------------------------------------------------------
# System Monitor & Power Endpoints
# ---------------------------------------------------------------------------
@app.get("/api/system/stats")
def system_stats(authorization: str | None = Header(default=None)):
    require_session(authorization)
    if psutil is None:
        return {
            "psutil": False,
            "cpu_percent": 0,
            "cpu_cores": os.cpu_count() or 1,
            "ram": {"used_gb": 0, "total_gb": 0, "percent": 0},
            "disk": {"used_gb": 0, "total_gb": 0, "percent": 0},
            "battery": None,
            "uptime_sec": 0,
            "hostname": platform.node(),
            "os": f"{OS_NAME} {platform.release()}",
            "ip": get_local_ip(),
        }

    cpu_pct = psutil.cpu_percent(interval=0.1)
    vm = psutil.virtual_memory()
    disk_root = "C:\\" if OS_NAME == "Windows" else "/"
    du = psutil.disk_usage(disk_root)
    bat = None
    try:
        b = psutil.sensors_battery()
        if b is not None:
            bat = {"percent": round(b.percent), "plugged": bool(b.power_plugged)}
    except Exception:
        bat = None

    uptime_sec = max(0, int(time.time() - psutil.boot_time()))
    return {
        "psutil": True,
        "cpu_percent": round(cpu_pct, 1),
        "cpu_cores": psutil.cpu_count(logical=True) or 1,
        "ram": {
            "used_gb": round(vm.used / (1024 ** 3), 2),
            "total_gb": round(vm.total / (1024 ** 3), 2),
            "percent": round(vm.percent, 1),
        },
        "disk": {
            "used_gb": round(du.used / (1024 ** 3), 1),
            "total_gb": round(du.total / (1024 ** 3), 1),
            "percent": round(du.percent, 1),
        },
        "battery": bat,
        "uptime_sec": uptime_sec,
        "hostname": platform.node(),
        "os": f"{OS_NAME} {platform.release()}",
        "ip": get_local_ip(),
    }


@app.post("/api/system/power")
def system_power(data: PowerAction, authorization: str | None = Header(default=None)):
    require_session(authorization)
    action = data.action.lower().strip()
    if OS_NAME == "Windows":
        cmds = {
            "lock": ["rundll32.exe", "user32.dll,LockWorkStation"],
            "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
            "restart": ["shutdown", "/r", "/t", "5"],
            "shutdown": ["shutdown", "/s", "/t", "5"],
        }
    elif OS_NAME == "Darwin":
        cmds = {
            "lock": ["pmset", "displaysleepnow"],
            "sleep": ["pmset", "sleepnow"],
            "restart": ["osascript", "-e", 'tell app "System Events" to restart'],
            "shutdown": ["osascript", "-e", 'tell app "System Events" to shut down'],
        }
    else:
        cmds = {
            "lock": ["loginctl", "lock-session"],
            "sleep": ["systemctl", "suspend"],
            "restart": ["systemctl", "reboot"],
            "shutdown": ["systemctl", "poweroff"],
        }
    if action not in cmds:
        raise HTTPException(400, "Unsupported power action.")
    subprocess.Popen(cmds[action])
    return {"ok": True, "action": action}


# ---------------------------------------------------------------------------
# Backward-Compatible pc_remote_v2.py Endpoints (X-PIN / ?pin= auth)
# ---------------------------------------------------------------------------
def require_v2_pin(request: Request, x_pin: str | None = Header(default=None), pin: str | None = Query(default=None)):
    ip = request.client.host if request.client else "unknown"
    count, locked_until = FAILED_LOGINS.get(ip, [0.0, 0.0])
    if locked_until > time.time():
        raise HTTPException(429, "Too many failed attempts. Wait 60s.")
    candidate = (x_pin or pin or "").strip()
    if secrets.compare_digest(candidate, PIN):
        FAILED_LOGINS.pop(ip, None)
        return
    count += 1
    FAILED_LOGINS[ip] = [0.0 if count >= 5 else count, time.time() + 60 if count >= 5 else 0.0]
    raise HTTPException(429 if count >= 5 else 403, "Incorrect PIN.")


@app.get("/screen.jpg")
def v2_screen(request: Request, x_pin: str | None = Header(default=None), pin: str | None = Query(default=None)):
    require_v2_pin(request, x_pin, pin)
    check_automation()
    if Image is None:
        raise HTTPException(503, "Pillow is required.")
    img = pyautogui.screenshot()
    img.thumbnail((1100, 1100))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=55)
    return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/shortcuts")
def v2_shortcuts(request: Request, x_pin: str | None = Header(default=None), pin: str | None = Query(default=None)):
    require_v2_pin(request, x_pin, pin)
    return [{"id": i, "name": s["name"], "icon": s["icon"]} for i, s in enumerate(get_all_apps())]


@app.get("/files")
def v2_files(request: Request, x_pin: str | None = Header(default=None), pin: str | None = Query(default=None)):
    require_v2_pin(request, x_pin, pin)
    files = [f for f in SHARE_DIR.iterdir() if f.is_file()]
    files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    return [{"name": f.name, "size": f.stat().st_size} for f in files]


@app.get("/download")
def v2_download(request: Request, name: str = Query(...), x_pin: str | None = Header(default=None), pin: str | None = Query(default=None)):
    require_v2_pin(request, x_pin, pin)
    clean = os.path.basename(name)
    path = SHARE_DIR / clean
    if not clean or not path.is_file():
        raise HTTPException(404, "File not found.")
    return FileResponse(path, media_type="application/octet-stream", filename=clean)


@app.post("/upload")
async def v2_upload(request: Request, x_pin: str | None = Header(default=None), x_filename: str = Header(default="file")):
    require_v2_pin(request, x_pin, None)
    from urllib.parse import unquote
    raw = os.path.basename(unquote(x_filename)).strip() or "file"
    path = SHARE_DIR / raw
    stem, suffix, n = path.stem, path.suffix, 1
    while path.exists():
        path = SHARE_DIR / f"{stem} ({n}){suffix}"
        n += 1
    body = await request.body()
    path.write_bytes(body)
    return {"ok": True, "name": path.name}


@app.post("/cmd")
async def v2_cmd(request: Request, x_pin: str | None = Header(default=None)):
    require_v2_pin(request, x_pin, None)
    c = await request.json()
    t = c.get("t")
    if t == "ping":
        return {"ok": True}
    check_automation()
    if t == "move":
        pyautogui.moveRel(c["dx"], c["dy"], _pause=False)
    elif t == "abs":
        w, h = pyautogui.size()
        pyautogui.moveTo(int(c["x"] * w), int(c["y"] * h))
        if c.get("c"):
            pyautogui.click()
    elif t == "click":
        pyautogui.click(button=c.get("b", "left"))
    elif t == "dbl":
        pyautogui.doubleClick()
    elif t == "scroll":
        pyautogui.scroll(-c["dy"] * (1 if OS_NAME == "Darwin" else 40))
    elif t == "type":
        pyautogui.write(c["s"], interval=0.01)
    elif t == "key":
        pyautogui.press(c["k"])
    elif t == "hotkey":
        pyautogui.hotkey(*c["k"])
    elif t == "power":
        system_power(PowerAction(action=c["a"]), authorization=None) if False else None
        act = c["a"].lower().strip()
        if OS_NAME == "Windows":
            cmds = {"lock": ["rundll32.exe", "user32.dll,LockWorkStation"], "restart": ["shutdown", "/r", "/t", "5"], "shutdown": ["shutdown", "/s", "/t", "5"]}
        elif OS_NAME == "Darwin":
            cmds = {"lock": ["pmset", "displaysleepnow"], "restart": ["osascript", "-e", 'tell app "System Events" to restart'], "shutdown": ["osascript", "-e", 'tell app "System Events" to shut down']}
        else:
            cmds = {"lock": ["loginctl", "lock-session"], "restart": ["systemctl", "reboot"], "shutdown": ["systemctl", "poweroff"]}
        if act in cmds:
            subprocess.Popen(cmds[act])
    elif t == "run":
        apps = get_all_apps()
        sc = apps[int(c["id"])]
        open_target(sc["target"], sc.get("fallback"))
    return {"ok": True}
