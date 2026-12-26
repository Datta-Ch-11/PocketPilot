import asyncio
import fractions
import hmac
import io
import os
import platform
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Dict, Optional, Set, Tuple

from fastapi import (
    Cookie,
    Depends,
    FastAPI,
    File,
    Header,
    HTTPException,
    Query,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from PIL import Image, ImageDraw
from pydantic import BaseModel, Field

try:
    from aiortc import RTCPeerConnection, RTCSessionDescription, VideoStreamTrack
    from av import VideoFrame

    WEBRTC_OK = True
except Exception:
    RTCPeerConnection = None
    RTCSessionDescription = None
    VideoStreamTrack = object  # type: ignore[assignment,misc]
    VideoFrame = None
    WEBRTC_OK = False

try:
    import cv2
    import numpy as np

    CV2_OK = True
except Exception:
    cv2 = None
    np = None
    CV2_OK = False

try:
    import mss
except Exception:
    mss = None

try:
    import psutil
except Exception:
    psutil = None

try:
    import pyautogui

    pyautogui.PAUSE = 0
    pyautogui.FAILSAFE = False
except Exception:
    pyautogui = None

try:
    import pygetwindow as gw
except Exception:
    gw = None

try:
    import pyperclip
except Exception:
    pyperclip = None

try:
    import qrcode
except Exception:
    qrcode = None

try:
    import screen_brightness_control as sbc
except Exception:
    sbc = None

try:
    import vgamepad as vg

    gamepad = vg.VX360Gamepad()
    GAMEPAD_OK = True
except Exception:
    vg = None
    gamepad = None
    GAMEPAD_OK = False

IS_FROZEN = getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS")
BASE_DIR = Path(sys._MEIPASS) if IS_FROZEN else Path(__file__).resolve().parent  # type: ignore[attr-defined]
STATIC_INDEX = BASE_DIR / "static" / "index.html"
UPLOAD_DIR = Path.home() / "Downloads" / "PocketPilot"
MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB
MAX_CLIENTS = max(1, int(os.environ.get("POCKETPILOT_MAX_CLIENTS", "3")))
COOKIE_NAME = "pp_token"
IS_WINDOWS = platform.system() == "Windows"
IS_MAC = platform.system() == "Darwin"
IS_LINUX = platform.system() == "Linux"

AUTH_REQUIRED = os.environ.get("POCKETPILOT_NO_AUTH", "0") != "1"
AUTH_TOKEN = os.environ.get("POCKETPILOT_PIN", "").strip() or f"{secrets.randbelow(900000) + 100000}"

QUALITY_PRESETS = {
    "low": {"width": 960, "height": 540, "quality": 50, "fps": 15},
    "med": {"width": 1280, "height": 720, "quality": 65, "fps": 25},
    "high": {"width": 1920, "height": 1080, "quality": 74, "fps": 35},
    "ultra": {"width": 2560, "height": 1440, "quality": 72, "fps": 60},
}

app = FastAPI(title="PocketPilot")


# ---------------------------------------------------------------------------
# Pydantic Models
# ---------------------------------------------------------------------------
class TextPayload(BaseModel):
    text: str


class TypePayload(BaseModel):
    text: str
    press_enter: bool = True


class PinPayload(BaseModel):
    pin: str


class KeyPayload(BaseModel):
    key: str


class ShortcutPayload(BaseModel):
    name: str


class BrightnessPayload(BaseModel):
    value: int = Field(..., ge=0, le=100)


class ShutdownPayload(BaseModel):
    minutes: int = Field(15, ge=1, le=1440)


class WebRTCOfferPayload(BaseModel):
    sdp: str
    type: str
    monitor: int = 1
    quality: str = "high"
    cursor: int = 0


class WebRTCClosePayload(BaseModel):
    id: str


# ---------------------------------------------------------------------------
# Auth Helpers
# ---------------------------------------------------------------------------
def _token_valid(candidate: Optional[str]) -> bool:
    if not AUTH_REQUIRED:
        return True
    if not candidate:
        return False
    return hmac.compare_digest(candidate.strip(), AUTH_TOKEN)


def _extract_request_token(
    x_pocketpilot_token: Optional[str] = Header(default=None),
    token: Optional[str] = Query(default=None),
    pp_token: Optional[str] = Cookie(default=None, alias=COOKIE_NAME),
) -> Optional[str]:
    return x_pocketpilot_token or token or pp_token


def require_auth(
    x_pocketpilot_token: Optional[str] = Header(default=None),
    token: Optional[str] = Query(default=None),
    pp_token: Optional[str] = Cookie(default=None, alias=COOKIE_NAME),
):
    candidate = _extract_request_token(x_pocketpilot_token, token, pp_token)
    if not _token_valid(candidate):
        raise HTTPException(status_code=401, detail="Authentication required")


def _require_pyautogui():
    if pyautogui is None:
        raise HTTPException(status_code=503, detail="pyautogui is not available on this host")


def _paste_unicode(text: str) -> bool:
    if pyperclip is None or pyautogui is None:
        return False
    prev_clip = None
    try:
        prev_clip = pyperclip.paste()
    except Exception:
        prev_clip = None
    try:
        pyperclip.copy(text)
        pyautogui.hotkey("command" if IS_MAC else "ctrl", "v")
        time.sleep(0.05)
        if prev_clip is not None:
            try:
                pyperclip.copy(prev_clip)
            except Exception:
                pass
        return True
    except Exception:
        return False


def _type_text(text: str, press_enter: bool = False) -> str:
    _require_pyautogui()
    if all(32 <= ord(ch) <= 126 or ch in "\t\n\r" for ch in text):
        pyautogui.write(text, interval=0.015)
        method = "typed"
    elif _paste_unicode(text):
        method = "pasted"
    else:
        pyautogui.write(text, interval=0.015)
        method = "typed (ASCII only; install pyperclip for Unicode)"
    if press_enter:
        pyautogui.press("enter")
    return method


def _sanitize_filename(name: str) -> str:
    base = Path(name or "upload").name
    cleaned = re.sub(r"[^A-Za-z0-9._\- ]+", "_", base).strip(" ._")
    return cleaned or f"upload_{int(time.time())}"


def _get_monitor(sct, monitor_id: int):
    # sct.monitors[0] is all monitors combined; [1..] are individual displays
    if 1 <= monitor_id < len(sct.monitors):
        return sct.monitors[monitor_id], monitor_id
    if len(sct.monitors) > 1:
        return sct.monitors[1], 1
    return sct.monitors[0], 0


def _capture_monitor_image(monitor_id: int = 1, max_size=None, draw_cursor: bool = False):
    if mss is None:
        raise HTTPException(status_code=503, detail="mss is not available on this host")
    with mss.mss() as sct:
        mon, resolved_id = _get_monitor(sct, monitor_id)
        raw = sct.grab(mon)
        img = Image.frombytes("RGB", raw.size, raw.rgb)
        if max_size is not None:
            img.thumbnail(max_size)
        if draw_cursor and pyautogui is not None:
            mx, my = pyautogui.position()
            if (
                mon["left"] <= mx < mon["left"] + raw.width
                and mon["top"] <= my < mon["top"] + raw.height
            ):
                # Compute scale from actual resized dimensions to avoid aspect-ratio drift
                scale_x = img.width / raw.width
                scale_y = img.height / raw.height
                cx = max(0, min(img.width - 1, int((mx - mon["left"]) * scale_x)))
                cy = max(0, min(img.height - 1, int((my - mon["top"]) * scale_y)))
                draw = ImageDraw.Draw(img)
                draw.ellipse(
                    (cx - 6, cy - 6, cx + 6, cy + 6),
                    fill="#1DB954",
                    outline="white",
                    width=2,
                )
        return img, resolved_id


def get_local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(1.0)
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        try:
            ip = socket.gethostbyname(socket.gethostname())
            if ip and not ip.startswith("127."):
                return ip
        except Exception:
            pass
    return "127.0.0.1"


# ---------------------------------------------------------------------------
# Routes: Frontend & Auth
# ---------------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
def home(token: Optional[str] = Query(default=None)):
    if not STATIC_INDEX.exists():
        raise HTTPException(status_code=500, detail="Frontend file static/index.html is missing")
    html = STATIC_INDEX.read_text(encoding="utf-8")
    resp = HTMLResponse(content=html)
    if token and _token_valid(token):
        resp.set_cookie(
            key=COOKIE_NAME,
            value=token.strip(),
            httponly=True,
            samesite="lax",
            path="/",
        )
    return resp


@app.get("/api/auth/check")
def auth_check(
    x_pocketpilot_token: Optional[str] = Header(default=None),
    token: Optional[str] = Query(default=None),
    pp_token: Optional[str] = Cookie(default=None, alias=COOKIE_NAME),
):
    candidate = _extract_request_token(x_pocketpilot_token, token, pp_token)
    return {
        "authenticated": _token_valid(candidate),
        "auth_required": AUTH_REQUIRED,
        "features": {
            "gamepad": GAMEPAD_OK,
            "screen": mss is not None,
            "webrtc": WEBRTC_OK and mss is not None,
            "clipboard": pyperclip is not None,
            "brightness": sbc is not None,
            "windows": gw is not None,
            "control": pyautogui is not None,
            "platform": platform.system(),
        },
    }


@app.post("/api/auth/login")
def auth_login(p: PinPayload):
    if not _token_valid(p.pin):
        return JSONResponse(status_code=401, content={"ok": False, "message": "Invalid PIN"})
    resp = JSONResponse(content={"ok": True, "message": "Unlocked"})
    resp.set_cookie(
        key=COOKIE_NAME,
        value=p.pin.strip(),
        httponly=True,
        samesite="lax",
        path="/",
    )
    return resp


@app.post("/api/auth/logout")
def auth_logout():
    resp = JSONResponse(content={"ok": True, "message": "Locked"})
    resp.delete_cookie(key=COOKIE_NAME, path="/")
    return resp


# ---------------------------------------------------------------------------
# Routes: Screen, Monitors & Screenshot
# ---------------------------------------------------------------------------
@app.get("/api/monitors", dependencies=[Depends(require_auth)])
def list_monitors():
    if mss is None:
        return {"monitors": []}
    with mss.mss() as sct:
        mons = []
        for idx in range(1, len(sct.monitors)):
            m = sct.monitors[idx]
            mons.append(
                {
                    "id": idx,
                    "label": f"Display {idx} ({m['width']}x{m['height']})",
                    "width": m["width"],
                    "height": m["height"],
                    "left": m["left"],
                    "top": m["top"],
                }
            )
        if not mons and sct.monitors:
            m = sct.monitors[0]
            mons.append(
                {
                    "id": 0,
                    "label": f"Primary ({m['width']}x{m['height']})",
                    "width": m["width"],
                    "height": m["height"],
                    "left": m["left"],
                    "top": m["top"],
                }
            )
        return {"monitors": mons}


# ---------------------------------------------------------------------------
# Connected Client Registry (max 3 simultaneous devices)
# ---------------------------------------------------------------------------
_clients_lock = threading.Lock()
_active_clients: Dict[str, Dict[str, object]] = {}


def _parse_device_label(user_agent: str) -> str:
    ua = (user_agent or "").lower()
    if "iphone" in ua:
        os_lbl = "iPhone"
    elif "ipad" in ua:
        os_lbl = "iPad"
    elif "android" in ua:
        os_lbl = "Android"
    elif "mac os" in ua or "macintosh" in ua:
        os_lbl = "Mac"
    elif "windows" in ua:
        os_lbl = "Windows"
    elif "linux" in ua:
        os_lbl = "Linux"
    else:
        os_lbl = "Device"

    if "edg/" in ua:
        br = "Edge"
    elif "chrome/" in ua or "crios/" in ua:
        br = "Chrome"
    elif "firefox/" in ua or "fxios/" in ua:
        br = "Firefox"
    elif "safari/" in ua:
        br = "Safari"
    else:
        br = "Browser"
    return f"{os_lbl} ({br})"


def _list_clients_snapshot():
    with _clients_lock:
        items = []
        for cid, info in _active_clients.items():
            items.append(
                {
                    "id": cid,
                    "ip": info["ip"],
                    "device": info["device"],
                    "connected_at": info["connected_at"],
                }
            )
        return items


@app.get("/api/clients", dependencies=[Depends(require_auth)])
def get_clients():
    items = _list_clients_snapshot()
    return {"count": len(items), "max": MAX_CLIENTS, "clients": items}


@app.post("/api/clients/{client_id}/disconnect", dependencies=[Depends(require_auth)])
async def disconnect_client(client_id: str):
    with _clients_lock:
        info = _active_clients.get(client_id)
    if not info:
        raise HTTPException(status_code=404, detail="Device not found")
    ws_obj = info.get("ws")
    if ws_obj is not None:
        try:
            await ws_obj.close(code=4004, reason="Disconnected by host/user")  # type: ignore[union-attr]
        except Exception:
            pass
    return {"message": f"Disconnected {info['device']}"}


# ---------------------------------------------------------------------------
# Shared High-FPS Screen Broadcaster (1 capture/encode loop shared by all viewers)
# ---------------------------------------------------------------------------
class _StreamWorker:
    def __init__(self, monitor_id: int, quality_key: str, show_cursor: bool):
        self.monitor_id = monitor_id
        self.quality_key = quality_key
        self.show_cursor = show_cursor
        self.cond = threading.Condition()
        self.latest_frame: Optional[bytes] = None
        self.frame_id = 0
        self.viewers = 0
        self.last_viewer_ts = time.monotonic()
        self.fps = 0.0
        self.running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        preset = QUALITY_PRESETS.get(self.quality_key, QUALITY_PRESETS["med"])
        max_w, max_h = preset["width"], preset["height"]
        jpg_quality = preset["quality"]
        frame_interval = 1.0 / max(1, preset["fps"])
        resample = getattr(Image, "Resampling", Image).BILINEAR
        buf = io.BytesIO()
        cv_params = [int(cv2.IMWRITE_JPEG_QUALITY), jpg_quality] if CV2_OK and cv2 is not None else None

        if mss is None:
            return

        fps_count = 0
        fps_start = time.perf_counter()

        try:
            with mss.mss() as sct:
                mon, _ = _get_monitor(sct, self.monitor_id)
                while self.running:
                    with self.cond:
                        if self.viewers <= 0 and (time.monotonic() - self.last_viewer_ts) > 2.0:
                            break

                    t0 = time.perf_counter()
                    raw = sct.grab(mon)

                    if CV2_OK and cv2 is not None and np is not None and cv_params is not None:
                        frame = np.frombuffer(raw.bgra, dtype=np.uint8).reshape((raw.height, raw.width, 4))
                        bgr = frame[:, :, :3]
                        if raw.width > max_w or raw.height > max_h:
                            scale = min(max_w / raw.width, max_h / raw.height)
                            new_w = max(1, int(raw.width * scale))
                            new_h = max(1, int(raw.height * scale))
                            bgr = cv2.resize(bgr, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
                        else:
                            new_w, new_h = raw.width, raw.height

                        if self.show_cursor and pyautogui is not None:
                            mx, my = pyautogui.position()
                            if (
                                mon["left"] <= mx < mon["left"] + raw.width
                                and mon["top"] <= my < mon["top"] + raw.height
                            ):
                                cx = max(0, min(new_w - 1, int((mx - mon["left"]) * (new_w / raw.width))))
                                cy = max(0, min(new_h - 1, int((my - mon["top"]) * (new_h / raw.height))))
                                if not bgr.flags.writeable:
                                    bgr = bgr.copy()
                                # Calm muted sage cursor dot (BGR for OpenCV)
                                cv2.circle(bgr, (cx, cy), 6, (127, 145, 111), -1)
                                cv2.circle(bgr, (cx, cy), 6, (230, 231, 234), 2)

                        ok, enc = cv2.imencode(".jpg", bgr, cv_params)
                        if not ok:
                            continue
                        payload = enc.tobytes()
                    else:
                        img = Image.frombuffer("RGB", raw.size, raw.bgra, "raw", "BGRX", 0, 1)
                        if raw.width > max_w or raw.height > max_h:
                            img.thumbnail((max_w, max_h), resample=resample)

                        if self.show_cursor and pyautogui is not None:
                            mx, my = pyautogui.position()
                            if (
                                mon["left"] <= mx < mon["left"] + raw.width
                                and mon["top"] <= my < mon["top"] + raw.height
                            ):
                                scale_x = img.width / raw.width
                                scale_y = img.height / raw.height
                                cx = max(0, min(img.width - 1, int((mx - mon["left"]) * scale_x)))
                                cy = max(0, min(img.height - 1, int((my - mon["top"]) * scale_y)))
                                draw = ImageDraw.Draw(img)
                                draw.ellipse(
                                    (cx - 6, cy - 6, cx + 6, cy + 6),
                                    fill="#6f917f",
                                    outline="#e6e7ea",
                                    width=2,
                                )

                        buf.seek(0)
                        buf.truncate(0)
                        img.save(buf, format="JPEG", quality=jpg_quality, subsampling=2, optimize=False)
                        payload = buf.getvalue()

                    fps_count += 1
                    now_p = time.perf_counter()
                    if now_p - fps_start >= 1.0:
                        self.fps = round(fps_count / (now_p - fps_start), 1)
                        fps_count = 0
                        fps_start = now_p

                    with self.cond:
                        self.latest_frame = payload
                        self.frame_id += 1
                        self.cond.notify_all()

                    elapsed = time.perf_counter() - t0
                    sleep_time = frame_interval - elapsed
                    if sleep_time > 0:
                        time.sleep(sleep_time)
        except Exception:
            pass
        finally:
            self.running = False
            self.fps = 0.0
            with self.cond:
                self.cond.notify_all()
            with _broadcaster_lock:
                key = (self.monitor_id, self.quality_key, self.show_cursor)
                if _broadcasters.get(key) is self:
                    _broadcasters.pop(key, None)


_broadcaster_lock = threading.Lock()
_broadcasters: Dict[Tuple[int, str, bool], _StreamWorker] = {}


def _get_broadcaster(monitor_id: int, quality_key: str, show_cursor: bool) -> _StreamWorker:
    key = (monitor_id, quality_key, show_cursor)
    with _broadcaster_lock:
        worker = _broadcasters.get(key)
        if worker is None or not worker.running:
            worker = _StreamWorker(monitor_id, quality_key, show_cursor)
            _broadcasters[key] = worker
        return worker


def _get_current_fps() -> float:
    fps_vals = []
    with _broadcaster_lock:
        fps_vals.extend(w.fps for w in _broadcasters.values() if w.running and w.viewers > 0)
    with _webrtc_lock:
        fps_vals.extend(w.fps for w in _webrtc_raw_workers.values() if w.running and w.viewers > 0)
    return max(fps_vals) if fps_vals else 0.0


def gen_frames(monitor_id: int = 1, quality_key: str = "med", show_cursor: bool = True):
    if mss is None:
        return
    worker = _get_broadcaster(monitor_id, quality_key, show_cursor)
    with worker.cond:
        worker.viewers += 1
        worker.last_viewer_ts = time.monotonic()

    last_id = -1
    try:
        while worker.running:
            with worker.cond:
                if worker.frame_id == last_id:
                    worker.cond.wait(timeout=1.0)
                if not worker.running:
                    break
                if worker.frame_id == last_id or worker.latest_frame is None:
                    continue
                last_id = worker.frame_id
                payload = worker.latest_frame
            yield (
                b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
                + payload
                + b"\r\n"
            )
    except (GeneratorExit, BrokenPipeError, ConnectionResetError):
        return
    finally:
        with worker.cond:
            worker.viewers = max(0, worker.viewers - 1)
            worker.last_viewer_ts = time.monotonic()


@app.get("/video_feed", dependencies=[Depends(require_auth)])
def video_feed(
    monitor: int = Query(default=1, ge=0),
    quality: str = Query(default="med"),
    cursor: int = Query(default=1, ge=0, le=1),
):
    if mss is None:
        raise HTTPException(status_code=503, detail="Screen capture unavailable")
    q_key = quality if quality in QUALITY_PRESETS else "med"
    return StreamingResponse(
        gen_frames(monitor_id=monitor, quality_key=q_key, show_cursor=bool(cursor)),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# ---------------------------------------------------------------------------
# WebRTC High-FPS Video Streaming (aiortc + PyAV, automatic MJPEG fallback)
# ---------------------------------------------------------------------------
_webrtc_lock = threading.Lock()
_webrtc_raw_workers: Dict[Tuple[int, str, bool], "_RawFrameWorker"] = {}
_webrtc_pcs: Dict[str, object] = {}


class _RawFrameWorker:
    """Single mss capture thread producing av.VideoFrame shared by all WebRTC peers."""

    def __init__(self, monitor_id: int, quality_key: str, show_cursor: bool):
        self.monitor_id = monitor_id
        self.quality_key = quality_key
        self.show_cursor = show_cursor
        self.cond = threading.Condition()
        self.latest_frame: Optional[object] = None
        self.frame_id = 0
        self.viewers = 0
        self.last_viewer_ts = time.monotonic()
        self.fps = 0.0
        self.running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        preset = QUALITY_PRESETS.get(self.quality_key, QUALITY_PRESETS["high"])
        max_w, max_h = preset["width"], preset["height"]
        frame_interval = 1.0 / max(1, preset["fps"])
        resample = getattr(Image, "Resampling", Image).BILINEAR

        if mss is None or VideoFrame is None:
            self.running = False
            return

        fps_count = 0
        fps_start = time.perf_counter()

        try:
            with mss.mss() as sct:
                mon, _ = _get_monitor(sct, self.monitor_id)
                while self.running:
                    with self.cond:
                        if self.viewers <= 0 and (time.monotonic() - self.last_viewer_ts) > 2.5:
                            break

                    t0 = time.perf_counter()
                    raw = sct.grab(mon)

                    if CV2_OK and cv2 is not None and np is not None:
                        frame = np.frombuffer(raw.bgra, dtype=np.uint8).reshape((raw.height, raw.width, 4))
                        bgr = frame[:, :, :3]
                        scale = min(1.0, max_w / raw.width, max_h / raw.height)
                        # Ensure even dimensions for H.264 / VP8 encoders
                        new_w = max(2, int(raw.width * scale) & ~1)
                        new_h = max(2, int(raw.height * scale) & ~1)
                        if new_w != raw.width or new_h != raw.height:
                            bgr = cv2.resize(bgr, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
                        if self.show_cursor and pyautogui is not None:
                            mx, my = pyautogui.position()
                            if (
                                mon["left"] <= mx < mon["left"] + raw.width
                                and mon["top"] <= my < mon["top"] + raw.height
                            ):
                                cx = max(0, min(new_w - 1, int((mx - mon["left"]) * (new_w / raw.width))))
                                cy = max(0, min(new_h - 1, int((my - mon["top"]) * (new_h / raw.height))))
                                if not bgr.flags.writeable:
                                    bgr = bgr.copy()
                                cv2.circle(bgr, (cx, cy), 6, (127, 145, 111), -1)
                                cv2.circle(bgr, (cx, cy), 6, (230, 231, 234), 2)
                        vf = VideoFrame.from_ndarray(bgr, format="bgr24")
                    else:
                        img = Image.frombuffer("RGB", raw.size, raw.bgra, "raw", "BGRX", 0, 1)
                        scale = min(1.0, max_w / raw.width, max_h / raw.height)
                        new_w = max(2, int(raw.width * scale) & ~1)
                        new_h = max(2, int(raw.height * scale) & ~1)
                        if new_w != raw.width or new_h != raw.height:
                            img = img.resize((new_w, new_h), resample=resample)
                        if self.show_cursor and pyautogui is not None:
                            mx, my = pyautogui.position()
                            if (
                                mon["left"] <= mx < mon["left"] + raw.width
                                and mon["top"] <= my < mon["top"] + raw.height
                            ):
                                cx = max(0, min(new_w - 1, int((mx - mon["left"]) * (new_w / raw.width))))
                                cy = max(0, min(new_h - 1, int((my - mon["top"]) * (new_h / raw.height))))
                                draw = ImageDraw.Draw(img)
                                draw.ellipse(
                                    (cx - 6, cy - 6, cx + 6, cy + 6),
                                    fill="#6f917f",
                                    outline="#e6e7ea",
                                    width=2,
                                )
                        vf = VideoFrame.from_image(img)

                    fps_count += 1
                    now_p = time.perf_counter()
                    if now_p - fps_start >= 1.0:
                        self.fps = round(fps_count / (now_p - fps_start), 1)
                        fps_count = 0
                        fps_start = now_p

                    with self.cond:
                        self.latest_frame = vf
                        self.frame_id += 1
                        self.cond.notify_all()

                    elapsed = time.perf_counter() - t0
                    sleep_time = frame_interval - elapsed
                    if sleep_time > 0:
                        time.sleep(sleep_time)
        except Exception:
            pass
        finally:
            self.running = False
            self.fps = 0.0
            with self.cond:
                self.cond.notify_all()
            with _webrtc_lock:
                key = (self.monitor_id, self.quality_key, self.show_cursor)
                if _webrtc_raw_workers.get(key) is self:
                    _webrtc_raw_workers.pop(key, None)


def _get_raw_worker(monitor_id: int, quality_key: str, show_cursor: bool) -> _RawFrameWorker:
    key = (monitor_id, quality_key, show_cursor)
    with _webrtc_lock:
        worker = _webrtc_raw_workers.get(key)
        if worker is None or not worker.running:
            worker = _RawFrameWorker(monitor_id, quality_key, show_cursor)
            _webrtc_raw_workers[key] = worker
        return worker


if WEBRTC_OK:
    class ScreenVideoTrack(VideoStreamTrack):  # type: ignore[valid-type,misc]
        kind = "video"

        def __init__(self, monitor_id: int, quality_key: str, show_cursor: bool):
            super().__init__()
            self._worker = _get_raw_worker(monitor_id, quality_key, show_cursor)
            self._target_fps = QUALITY_PRESETS.get(quality_key, QUALITY_PRESETS["high"])["fps"]
            self._last_id = -1
            self._start_ts: Optional[float] = None
            self._stopped = False
            with self._worker.cond:
                self._worker.viewers += 1
                self._worker.last_viewer_ts = time.monotonic()

        async def recv(self):
            loop = asyncio.get_running_loop()
            if self._start_ts is None:
                self._start_ts = time.monotonic()

            def _wait_frame():
                with self._worker.cond:
                    if self._worker.frame_id == self._last_id and self._worker.running:
                        self._worker.cond.wait(timeout=0.5)
                    return self._worker.frame_id, self._worker.latest_frame, self._worker.viewers

            fid, vf, viewer_count = await loop.run_in_executor(None, _wait_frame)
            if vf is None:
                raise RuntimeError("Screen capture stream ended")
            self._last_id = fid
            # Avoid mutating shared frame pts when multiple WebRTC peers watch simultaneously
            if viewer_count > 1:
                vf = VideoFrame.from_ndarray(vf.to_ndarray(format="bgr24"), format="bgr24")
            pts = int((time.monotonic() - self._start_ts) * 90000)
            vf.pts = pts
            vf.time_base = fractions.Fraction(1, 90000)
            return vf

        def stop(self):
            if not self._stopped:
                self._stopped = True
                with self._worker.cond:
                    self._worker.viewers = max(0, self._worker.viewers - 1)
                    self._worker.last_viewer_ts = time.monotonic()
            super().stop()


@app.post("/api/webrtc/offer", dependencies=[Depends(require_auth)])
async def webrtc_offer(p: WebRTCOfferPayload):
    if not WEBRTC_OK or RTCPeerConnection is None or RTCSessionDescription is None:
        raise HTTPException(status_code=503, detail="WebRTC unavailable (install aiortc and av)")
    if mss is None:
        raise HTTPException(status_code=503, detail="Screen capture unavailable")

    q_key = p.quality if p.quality in QUALITY_PRESETS else "high"
    pc_id = secrets.token_hex(6)
    pc = RTCPeerConnection()
    track = ScreenVideoTrack(p.monitor, q_key, bool(p.cursor))
    pc.addTrack(track)
    _webrtc_pcs[pc_id] = pc

    @pc.on("connectionstatechange")
    async def on_state_change():
        if pc.connectionState in ("failed", "closed", "disconnected"):
            track.stop()
            _webrtc_pcs.pop(pc_id, None)
            try:
                await pc.close()
            except Exception:
                pass

    offer = RTCSessionDescription(sdp=p.sdp, type=p.type)
    await pc.setRemoteDescription(offer)
    answer = await pc.createAnswer()
    await pc.setLocalDescription(answer)

    return {
        "id": pc_id,
        "sdp": pc.localDescription.sdp,
        "type": pc.localDescription.type,
    }


@app.post("/api/webrtc/close", dependencies=[Depends(require_auth)])
async def webrtc_close(p: WebRTCClosePayload):
    pc = _webrtc_pcs.pop(p.id, None)
    if pc is not None:
        try:
            await pc.close()  # type: ignore[union-attr]
        except Exception:
            pass
    return {"ok": True}


@app.on_event("shutdown")
async def _shutdown_webrtc():
    pcs = list(_webrtc_pcs.values())
    _webrtc_pcs.clear()
    for pc in pcs:
        try:
            await pc.close()  # type: ignore[union-attr]
        except Exception:
            pass


@app.get("/api/screenshot", dependencies=[Depends(require_auth)])
def take_screenshot(monitor: int = Query(default=1, ge=0)):
    img, resolved_id = _capture_monitor_image(monitor_id=monitor, max_size=None, draw_cursor=False)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    filename = f"pocketpilot_display{resolved_id}_{int(time.time())}.png"
    return Response(
        content=buf.getvalue(),
        media_type="image/png",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# Routes: Stats & Windows
# ---------------------------------------------------------------------------
@app.get("/api/stats", dependencies=[Depends(require_auth)])
def get_stats():
    clients = _list_clients_snapshot()
    fps = _get_current_fps()
    if psutil is None:
        return {
            "battery": "N/A",
            "cpu": 0,
            "ram": 0,
            "brightness": None,
            "fps": fps,
            "clients": len(clients),
            "max_clients": MAX_CLIENTS,
            "encoder": "opencv" if CV2_OK else "pillow",
        }
    bat = psutil.sensors_battery()
    b_str = f"{round(bat.percent)}%{'⚡' if bat.power_plugged else ''}" if bat else "AC"
    bright = None
    if sbc is not None:
        try:
            vals = sbc.get_brightness(display=0)
            if vals:
                bright = int(vals[0])
        except Exception:
            bright = None
    return {
        "battery": b_str,
        "cpu": round(psutil.cpu_percent(), 1),
        "ram": round(psutil.virtual_memory().percent, 1),
        "brightness": bright,
        "fps": fps,
        "clients": len(clients),
        "max_clients": MAX_CLIENTS,
        "encoder": "opencv" if CV2_OK else "pillow",
    }


@app.get("/api/windows", dependencies=[Depends(require_auth)])
def list_windows():
    if gw is None:
        return {"windows": []}
    try:
        titles = [w.title for w in gw.getAllWindows() if w.title and w.title.strip()]
        # Deduplicate while preserving order
        seen = set()
        unique = []
        for t in titles:
            if t not in seen:
                seen.add(t)
                unique.append(t)
        return {"windows": unique}
    except Exception:
        return {"windows": []}


@app.post("/api/focus_window", dependencies=[Depends(require_auth)])
def focus_window(p: TextPayload):
    if gw is None:
        return {"message": "Window switching unavailable"}
    try:
        all_wins = [w for w in gw.getAllWindows() if w.title and w.title.strip()]
        # Prefer exact title match before falling back to substring match
        target = next((w for w in all_wins if w.title == p.text), None)
        if target is None:
            wins = gw.getWindowsWithTitle(p.text)
            target = wins[0] if wins else None
        if target is not None:
            if target.isMinimized:
                target.restore()
            target.activate()
            return {"message": f"Focused: {target.title[:28]}"}
    except Exception:
        pass
    return {"message": "Could not focus window"}


# ---------------------------------------------------------------------------
# Routes: Clipboard & File Upload Dropzone
# ---------------------------------------------------------------------------
@app.get("/api/clipboard", dependencies=[Depends(require_auth)])
def get_clipboard():
    if pyperclip is None:
        raise HTTPException(status_code=503, detail="pyperclip is not installed")
    try:
        return {"text": pyperclip.paste() or ""}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Clipboard read failed: {exc}")


@app.post("/api/clipboard", dependencies=[Depends(require_auth)])
def set_clipboard(p: TextPayload):
    if pyperclip is None:
        raise HTTPException(status_code=503, detail="pyperclip is not installed")
    try:
        pyperclip.copy(p.text)
        return {"message": f"Copied {len(p.text)} chars to PC clipboard"}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Clipboard write failed: {exc}")


@app.post("/api/upload", dependencies=[Depends(require_auth)])
async def upload_file(file: UploadFile = File(...)):
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = _sanitize_filename(file.filename or "upload.bin")
    dest = UPLOAD_DIR / safe_name

    # Avoid silently overwriting existing files
    if dest.exists():
        stem = dest.stem
        suffix = dest.suffix
        dest = UPLOAD_DIR / f"{stem}_{int(time.time())}{suffix}"

    total = 0
    try:
        with dest.open("wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    out.close()
                    dest.unlink(missing_ok=True)
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds {MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit",
                    )
                out.write(chunk)
    finally:
        await file.close()

    print(f"[Upload] Saved file: {dest} ({round(total / 1024, 1)} KB)")
    return {
        "message": f"Saved {dest.name} ({round(total / 1024, 1)} KB)",
        "filename": dest.name,
        "path": str(dest),
        "bytes": total,
    }


@app.post("/api/open_uploads", dependencies=[Depends(require_auth)])
def open_uploads_folder():
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    try:
        if IS_WINDOWS:
            os.startfile(str(UPLOAD_DIR))  # type: ignore[attr-defined]
        elif IS_MAC:
            subprocess.Popen(["open", str(UPLOAD_DIR)])
        else:
            subprocess.Popen(["xdg-open", str(UPLOAD_DIR)])
        return {"message": f"Opened {UPLOAD_DIR}", "path": str(UPLOAD_DIR)}
    except Exception as exc:
        return JSONResponse(
            status_code=500,
            content={"message": f"Could not open folder: {exc}", "path": str(UPLOAD_DIR)},
        )


# ---------------------------------------------------------------------------
# WebSocket: Trackpad, Air Mouse & Gamepad
# ---------------------------------------------------------------------------
@app.websocket("/ws")
async def ws_end(ws: WebSocket):
    candidate = (
        ws.query_params.get("token")
        or ws.headers.get("x-pocketpilot-token")
        or ws.cookies.get(COOKIE_NAME)
    )
    if not _token_valid(candidate):
        await ws.close(code=1008)
        return

    client_id = secrets.token_hex(4)
    client_ip = ws.client.host if ws.client else "unknown"
    client_dev = _parse_device_label(ws.headers.get("user-agent", ""))
    with _clients_lock:
        if len(_active_clients) >= MAX_CLIENTS:
            await ws.close(code=4003, reason=f"Max {MAX_CLIENTS} devices connected")
            return
        _active_clients[client_id] = {
            "id": client_id,
            "ip": client_ip,
            "device": client_dev,
            "connected_at": time.strftime("%H:%M:%S"),
            "ws": ws,
        }

    await ws.accept()
    bmap = (
        {
            "A": vg.XUSB_BUTTON.XUSB_GAMEPAD_A,
            "B": vg.XUSB_BUTTON.XUSB_GAMEPAD_B,
            "X": vg.XUSB_BUTTON.XUSB_GAMEPAD_X,
            "Y": vg.XUSB_BUTTON.XUSB_GAMEPAD_Y,
            "START": vg.XUSB_BUTTON.XUSB_GAMEPAD_START,
            "BACK": vg.XUSB_BUTTON.XUSB_GAMEPAD_BACK,
            "LB": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER,
            "RB": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER,
            "DPAD_UP": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_UP,
            "DPAD_DOWN": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_DOWN,
            "DPAD_LEFT": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_LEFT,
            "DPAD_RIGHT": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_RIGHT,
        }
        if GAMEPAD_OK and vg is not None
        else {}
    )

    try:
        while True:
            d = await ws.receive_json()
            if not isinstance(d, dict):
                continue
            t = d.get("type")

            if t == "move" and pyautogui is not None:
                dx = int(round(float(d.get("dx", 0))))
                dy = int(round(float(d.get("dy", 0))))
                if dx or dy:
                    pyautogui.moveRel(dx, dy)
            elif t == "scroll" and pyautogui is not None:
                dy = int(round(float(d.get("dy", 0))))
                dx = int(round(float(d.get("dx", 0))))
                if "rx" in d and "ry" in d:
                    rx = max(0.0, min(1.0, float(d["rx"])))
                    ry = max(0.0, min(1.0, float(d["ry"])))
                    monitor_id = int(d.get("monitor", 1))
                    if mss is not None:
                        with mss.mss() as sct:
                            mon, _ = _get_monitor(sct, monitor_id)
                            x = int(mon["left"] + rx * mon["width"])
                            y = int(mon["top"] + ry * mon["height"])
                    else:
                        sw, sh = pyautogui.size()
                        x = int(rx * sw)
                        y = int(ry * sh)
                    pyautogui.moveTo(x, y)
                if dy:
                    pyautogui.scroll(dy)
                if dx and hasattr(pyautogui, "hscroll"):
                    pyautogui.hscroll(dx)
            elif t == "left_click" and pyautogui is not None:
                pyautogui.click()
            elif t == "double_click" and pyautogui is not None:
                pyautogui.doubleClick()
            elif t == "right_click" and pyautogui is not None:
                pyautogui.rightClick()
            elif t == "mouse_down" and pyautogui is not None:
                pyautogui.mouseDown()
            elif t == "mouse_up" and pyautogui is not None:
                pyautogui.mouseUp()
            elif t == "tap_screen" and pyautogui is not None:
                rx = max(0.0, min(1.0, float(d.get("rx", 0))))
                ry = max(0.0, min(1.0, float(d.get("ry", 0))))
                monitor_id = int(d.get("monitor", 1))
                btn = str(d.get("button", "left")).lower()
                if mss is not None:
                    with mss.mss() as sct:
                        mon, _ = _get_monitor(sct, monitor_id)
                        x = int(mon["left"] + rx * mon["width"])
                        y = int(mon["top"] + ry * mon["height"])
                else:
                    sw, sh = pyautogui.size()
                    x = int(rx * sw)
                    y = int(ry * sh)
                if btn == "right":
                    pyautogui.rightClick(x, y)
                elif btn == "double":
                    pyautogui.doubleClick(x, y)
                else:
                    pyautogui.click(x, y)
            elif t == "move_screen" and pyautogui is not None:
                rx = max(0.0, min(1.0, float(d.get("rx", 0))))
                ry = max(0.0, min(1.0, float(d.get("ry", 0))))
                monitor_id = int(d.get("monitor", 1))
                if mss is not None:
                    with mss.mss() as sct:
                        mon, _ = _get_monitor(sct, monitor_id)
                        x = int(mon["left"] + rx * mon["width"])
                        y = int(mon["top"] + ry * mon["height"])
                else:
                    sw, sh = pyautogui.size()
                    x = int(rx * sw)
                    y = int(ry * sh)
                pyautogui.moveTo(x, y)
            elif t == "type_char" and pyautogui is not None:
                ch = str(d.get("text", ""))
                if ch:
                    _type_text(ch, press_enter=False)
            elif t == "key_press" and pyautogui is not None:
                k = str(d.get("key", "")).lower().strip()
                mods = d.get("mods") or []
                allowed_mods = {"ctrl", "alt", "shift", "command", "win"}
                safe_mods = [str(m).lower() for m in mods if str(m).lower() in allowed_mods]
                if safe_mods and k and (k in ALLOWED_KEYS or (len(k) == 1 and k.isprintable())):
                    # Map Mac Command shortcut intent to Windows Ctrl when targeting Windows
                    mapped_mods = [
                        "ctrl" if (m == "command" and not IS_MAC) else m
                        for m in safe_mods
                    ]
                    pyautogui.hotkey(*mapped_mods, k)
                elif k in ALLOWED_KEYS:
                    pyautogui.press(k)
            elif t == "pad_btn" and GAMEPAD_OK and gamepad is not None:
                b = d.get("button")
                s = float(d.get("state", 0))
                if b == "RT":
                    gamepad.right_trigger_float(max(0.0, min(1.0, s)))
                elif b == "LT":
                    gamepad.left_trigger_float(max(0.0, min(1.0, s)))
                elif b in bmap:
                    if int(s) == 1:
                        gamepad.press_button(bmap[b])
                    else:
                        gamepad.release_button(bmap[b])
                gamepad.update()
            elif t == "pad_steer" and GAMEPAD_OK and gamepad is not None:
                val = max(-1.0, min(1.0, float(d.get("value", 0))))
                gamepad.left_joystick_float(x_value_float=val, y_value_float=0.0)
                gamepad.update()
            elif t == "pad_stick" and GAMEPAD_OK and gamepad is not None:
                stick = d.get("stick", "left")
                vx = max(-1.0, min(1.0, float(d.get("x", 0))))
                vy = max(-1.0, min(1.0, float(d.get("y", 0))))
                if stick == "right":
                    gamepad.right_joystick_float(x_value_float=vx, y_value_float=vy)
                else:
                    gamepad.left_joystick_float(x_value_float=vx, y_value_float=vy)
                gamepad.update()
    except (WebSocketDisconnect, Exception):
        pass
    finally:
        with _clients_lock:
            _active_clients.pop(client_id, None)
        if GAMEPAD_OK and gamepad is not None:
            try:
                gamepad.reset()
                gamepad.update()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Routes: Voice, Typing, Keys, Shortcuts, Brightness & Actions
# ---------------------------------------------------------------------------
@app.post("/api/voice", dependencies=[Depends(require_auth)])
def voice_cmd(p: TextPayload):
    _require_pyautogui()
    raw = p.text.strip()
    c = raw.lower()

    if any(w in c for w in ("play", "pause")):
        pyautogui.press("playpause")
        return {"message": "Play/Pause"}
    if "next" in c:
        pyautogui.press("nexttrack")
        return {"message": "Next track"}
    if "prev" in c or "back" in c:
        pyautogui.press("prevtrack")
        return {"message": "Previous track"}
    if "volume up" in c or "louder" in c:
        pyautogui.press("volumeup", presses=5)
        return {"message": "Volume +"}
    if "volume down" in c or "quieter" in c:
        pyautogui.press("volumedown", presses=5)
        return {"message": "Volume -"}
    if "mute" in c or "unmute" in c:
        pyautogui.press("volumemute")
        return {"message": "Toggled Mute"}
    if "brightness up" in c or "brighter" in c:
        return control_pc("brightup")
    if "brightness down" in c or "dim" in c:
        return control_pc("brightdown")
    if "scroll down" in c:
        pyautogui.scroll(-500)
        return {"message": "Scrolled down"}
    if "scroll up" in c:
        pyautogui.scroll(500)
        return {"message": "Scrolled up"}
    if c in ("enter", "return"):
        pyautogui.press("enter")
        return {"message": "Pressed Enter"}
    if c in ("escape", "esc"):
        pyautogui.press("esc")
        return {"message": "Pressed Esc"}
    if c == "backspace":
        pyautogui.press("backspace")
        return {"message": "Pressed Backspace"}
    if c == "tab":
        pyautogui.press("tab")
        return {"message": "Pressed Tab"}
    if c == "copy":
        return trigger_shortcut(ShortcutPayload(name="copy"))
    if c == "paste":
        return trigger_shortcut(ShortcutPayload(name="paste"))
    if c == "undo":
        return trigger_shortcut(ShortcutPayload(name="undo"))
    if "lock" in c:
        return control_pc("lock")
    if "desktop" in c:
        return control_pc("minimize")
    if c.startswith(("type ", "search ")):
        # Preserve original casing from the speech transcript
        txt = raw.split(" ", 1)[1]
        _type_text(txt, press_enter=True)
        return {"message": f"Typed: {txt[:28]}"}
    return {"message": f"Unknown: {raw}"}


@app.post("/api/type", dependencies=[Depends(require_auth)])
def type_txt(p: TypePayload):
    if not p.text:
        return {"message": "Nothing to send"}
    _type_text(p.text, press_enter=p.press_enter)
    suffix = " + Enter" if p.press_enter else ""
    return {"message": f"Sent{suffix}: {p.text[:24]}"}


ALLOWED_KEYS = {
    "enter",
    "backspace",
    "tab",
    "esc",
    "space",
    "up",
    "down",
    "left",
    "right",
    "delete",
    "home",
    "end",
    "pageup",
    "pagedown",
}


@app.post("/api/key", dependencies=[Depends(require_auth)])
def press_key(p: KeyPayload):
    _require_pyautogui()
    k = p.key.lower().strip()
    if k not in ALLOWED_KEYS:
        raise HTTPException(status_code=400, detail=f"Unsupported key: {k}")
    pyautogui.press(k)
    return {"message": f"Key: {k}"}


@app.post("/api/shortcut", dependencies=[Depends(require_auth)])
def trigger_shortcut(p: ShortcutPayload):
    _require_pyautogui()
    mod = "command" if IS_MAC else "ctrl"
    if IS_MAC:
        combos = {
            "copy": (mod, "c"),
            "paste": (mod, "v"),
            "cut": (mod, "x"),
            "undo": (mod, "z"),
            "redo": (mod, "shift", "z"),
            "select_all": (mod, "a"),
            "new_tab": (mod, "t"),
            "close_tab": (mod, "w"),
            "alt_tab": (mod, "tab"),
            "win_tab": ("ctrl", "up"),
            "desktop": (mod, "f3"),
            "close_window": (mod, "q"),
            "task_mgr": (mod, "option", "esc"),
            "screenshot_win": (mod, "shift", "4"),
        }
    else:
        combos = {
            "copy": (mod, "c"),
            "paste": (mod, "v"),
            "cut": (mod, "x"),
            "undo": (mod, "z"),
            "redo": (mod, "y"),
            "select_all": (mod, "a"),
            "new_tab": (mod, "t"),
            "close_tab": (mod, "w"),
            "alt_tab": ("alt", "tab"),
            "win_tab": ("win", "tab") if IS_WINDOWS else ("super", "tab"),
            "desktop": ("win", "d") if IS_WINDOWS else ("ctrl", "alt", "d"),
            "close_window": ("alt", "f4"),
            "task_mgr": ("ctrl", "shift", "esc"),
            "screenshot_win": ("win", "shift", "s") if IS_WINDOWS else ("printscreen",),
        }
    name = p.name.lower().strip()
    if name not in combos:
        raise HTTPException(status_code=400, detail=f"Unsupported shortcut: {name}")
    pyautogui.hotkey(*combos[name])
    return {"message": f"Shortcut: {name}"}


@app.post("/api/brightness", dependencies=[Depends(require_auth)])
def set_brightness(p: BrightnessPayload):
    if sbc is None:
        return {"message": "Brightness unavailable"}
    try:
        sbc.set_brightness(p.value, display=0)
        return {"message": f"Brightness: {p.value}%", "value": p.value}
    except Exception:
        return {"message": "Brightness unavailable"}


@app.post("/api/shutdown", dependencies=[Depends(require_auth)])
def schedule_shutdown(p: ShutdownPayload):
    if IS_WINDOWS:
        subprocess.run(["shutdown", "/s", "/t", str(p.minutes * 60)], check=False)
        return {"message": f"Shutdown scheduled in {p.minutes}m"}
    if IS_MAC:
        subprocess.run(["osascript", "-e", f'display notification "Shutdown requested in {p.minutes}m (admin required)" with title "PocketPilot"'], check=False)
        res = subprocess.run(["shutdown", "-h", f"+{p.minutes}"], check=False)
        if res.returncode != 0:
            return {"message": "macOS shutdown requires admin privileges (sudo)"}
        return {"message": f"Shutdown scheduled in {p.minutes}m"}
    if IS_LINUX:
        res = subprocess.run(["shutdown", "-h", f"+{p.minutes}"], check=False)
        if res.returncode != 0:
            return {"message": "Linux shutdown requires elevated privileges"}
        return {"message": f"Shutdown scheduled in {p.minutes}m"}
    return {"message": "Scheduled shutdown is not supported on this OS"}


def _mac_volume(action: str) -> bool:
    scripts = {
        "volup": "set volume output volume ((output volume of (get volume settings)) + 6)",
        "voldown": "set volume output volume ((output volume of (get volume settings)) - 6)",
        "mute": "set volume output muted not (output muted of (get volume settings))",
    }
    script = scripts.get(action)
    if not script:
        return False
    res = subprocess.run(["osascript", "-e", script], check=False)
    return res.returncode == 0


@app.post("/api/{action}", dependencies=[Depends(require_auth)])
def control_pc(action: str):
    if IS_MAC and action in ("volup", "voldown", "mute") and _mac_volume(action):
        return {"message": f"Sent: {action}"}

    keys = {
        "playpause": "playpause",
        "next": "nexttrack",
        "prev": "prevtrack",
        "volup": "volumeup",
        "voldown": "volumedown",
        "mute": "volumemute",
        "prev_slide": "left",
        "next_slide": "right",
        "start_ppt": "f5",
        "esc_key": "esc",
    }
    if action in keys:
        _require_pyautogui()
        pyautogui.press(keys[action])
        return {"message": f"Sent: {action}"}
    if action in ("brightup", "brightdown"):
        if sbc is None:
            return {"message": "Brightness unavailable"}
        try:
            current = sbc.get_brightness(display=0)[0]
            v = max(0, min(100, int(current) + (15 if action == "brightup" else -15)))
            sbc.set_brightness(v, display=0)
            return {"message": f"Brightness: {v}%", "value": v}
        except Exception:
            return {"message": "Brightness unavailable"}
    if action == "minimize":
        _require_pyautogui()
        if IS_MAC:
            pyautogui.hotkey("command", "f3")
        elif IS_WINDOWS:
            pyautogui.hotkey("win", "d")
        else:
            pyautogui.hotkey("ctrl", "alt", "d")
        return {"message": "Desktop"}
    if action == "lock":
        if IS_WINDOWS:
            subprocess.run(["rundll32.exe", "user32.dll,LockWorkStation"], check=False)
            return {"message": "Locked"}
        if IS_MAC:
            subprocess.run(
                ["osascript", "-e", 'tell application "System Events" to keystroke "q" using {control down, command down}'],
                check=False,
            )
            return {"message": "Locked"}
        if IS_LINUX:
            res = subprocess.run(["loginctl", "lock-session"], check=False)
            if res.returncode != 0:
                subprocess.run(["xdg-screensaver", "lock"], check=False)
            return {"message": "Locked"}
        return {"message": "Lock is not supported on this OS"}
    if action == "sleep":
        if IS_WINDOWS:
            subprocess.run(
                ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], check=False
            )
            return {"message": "Sleeping"}
        if IS_MAC:
            subprocess.run(["pmset", "sleepnow"], check=False)
            return {"message": "Sleeping"}
        if IS_LINUX:
            subprocess.run(["systemctl", "suspend"], check=False)
            return {"message": "Sleeping"}
        return {"message": "Sleep is not supported on this OS"}
    if action == "restart_1":
        if IS_WINDOWS:
            subprocess.run(["shutdown", "/r", "/t", "60"], check=False)
            return {"message": "Restart in 1m"}
        if IS_MAC or IS_LINUX:
            res = subprocess.run(["shutdown", "-r", "+1"], check=False)
            return {"message": "Restart in 1m" if res.returncode == 0 else "Restart requires admin privileges"}
        return {"message": "Restart is not supported on this OS"}
    if action == "shutdown_15":
        return schedule_shutdown(ShutdownPayload(minutes=15))
    if action == "cancel_shutdown":
        if IS_WINDOWS:
            subprocess.run(["shutdown", "/a"], check=False)
            return {"message": "Cancelled"}
        if IS_MAC:
            subprocess.run(["killall", "shutdown"], check=False)
            return {"message": "Cancelled (if scheduled)"}
        if IS_LINUX:
            subprocess.run(["shutdown", "-c"], check=False)
            return {"message": "Cancelled"}
        return {"message": "Cancel shutdown is not supported on this OS"}
    return {"message": "Unknown action"}


if __name__ == "__main__":
    import uvicorn

    ip = get_local_ip()
    port = int(os.environ.get("POCKETPILOT_PORT", "8000"))
    base_url = f"http://{ip}:{port}"
    url = f"{base_url}/?token={AUTH_TOKEN}" if AUTH_REQUIRED else base_url

    print(f"=== PocketPilot Host ({platform.system()}) ===")
    if IS_FROZEN:
        print("Mode: Standalone Executable")
    print(f"Max simultaneous devices: {MAX_CLIENTS}")
    print(f"Stream encoder: {'OpenCV (fast)' if CV2_OK else 'Pillow (install opencv-python-headless for faster JPEG)'}")
    print(f"WebRTC (60fps): {'enabled (aiortc)' if WEBRTC_OK else 'unavailable — using MJPEG fallback (pip install aiortc av)'}")
    if IS_MAC:
        print("macOS tip: Grant Accessibility & Screen Recording permissions in System Settings > Privacy & Security.")

    if qrcode is not None:
        qr = qrcode.QRCode(border=1)
        qr.add_data(url)
        qr.make(fit=True)
        qr.print_ascii(invert=True)

    print(f"\nPocketPilot URL: {url}")
    if AUTH_REQUIRED:
        print(f"PIN: {AUTH_TOKEN}  (set POCKETPILOT_PIN to customize, or POCKETPILOT_NO_AUTH=1 to disable)\n")
    else:
        print("WARNING: Authentication is disabled (POCKETPILOT_NO_AUTH=1).\n")

    try:
        uvicorn.run(app, host="0.0.0.0", port=port)
    except Exception as exc:
        print(f"\n[Error] PocketPilot stopped unexpectedly: {exc}")
        if IS_FROZEN:
            input("Press Enter to exit...")
        raise