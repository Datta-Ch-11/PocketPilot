"""Build a standalone PocketPilot host executable using PyInstaller.

Usage:
    pip install pyinstaller
    python build.py
"""

import os
import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_SEP = ";" if os.name == "nt" else ":"


def main() -> int:
    static_src = ROOT / "static" / "index.html"
    if not static_src.exists():
        print(f"Error: Missing {static_src}", file=sys.stderr)
        return 1

    os_name = platform.system()
    if os_name == "Windows":
        out_name = "PocketPilot-Windows"
    elif os_name == "Darwin":
        out_name = "PocketPilot-macOS"
    else:
        out_name = "PocketPilot-Linux"

    hidden_imports = [
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        "fastapi",
        "starlette",
        "websockets",
        "multipart",
        "python_multipart",
        "mss",
        "psutil",
        "pyautogui",
        "pyperclip",
        "qrcode",
        "PIL",
        "aiortc",
        "aioice",
        "av",
    ]

    if os_name == "Windows":
        hidden_imports.extend(["pygetwindow", "screen_brightness_control", "vgamepad"])
    else:
        hidden_imports.extend(["pygetwindow", "screen_brightness_control"])

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--name",
        out_name,
        "--add-data",
        f"{static_src}{DATA_SEP}static",
    ]

    for mod in hidden_imports:
        cmd.extend(["--hidden-import", mod])

    cmd.append(str(ROOT / "app.py"))

    print(f"Building {out_name} for {os_name}...")
    print(" ".join(cmd))
    res = subprocess.run(cmd, cwd=str(ROOT))
    if res.returncode == 0:
        ext = ".exe" if os_name == "Windows" else ""
        print(f"\nDone! Output: {ROOT / 'dist' / (out_name + ext)}")
    return res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
