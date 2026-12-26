# PocketPilot

PocketPilot is a lightweight, self-hosted FastAPI application that turns any phone, tablet, PC, or Mac browser on your local Wi-Fi network into a wireless controller for a **Windows**, **macOS**, or **Linux** machine—with zero app installation on the controlling device. Scan the QR code (or open the URL) printed in the host terminal to connect and authenticate automatically.

## Features

- **PIN Authentication & QR Auto-Login**: Generates a random 6-digit PIN on startup (embedded in the QR code URL). All API, screen-stream, and WebSocket endpoints require authentication via session cookie, query token, or `X-PocketPilot-Token` header.
- **Multi-Device Support (Max 3 Simultaneous)**: Connect up to 3 devices at once to the same host (configurable via `POCKETPILOT_MAX_CLIENTS`). View active devices, their IP/browser, and disconnect any device from the **Tools → Connected Devices** card. A 4th device is cleanly rejected until a slot frees up.
- **Calm Slate & Sage UI**: Elevated dark graphite/slate interface with muted sage accents and soft tactile controls (no bright red, blue, yellow, or pink colours).
- **Desktop Control Mode**: Toggle right from the top bar to switch into a wide 2-column desktop layout tailored for PC/Mac browsers (remembers your preference):
  - **Always-on Live Screen** with a **Maximise** button (press `Esc` to exit), left/double/right-click directly on the screen, live **FPS badge**, and **Cursor** dot toggle (`?cursor=0|1`).
  - **Direct Live Typing** (with On/Off toggle) replaces the line-by-line mobile input box; automatically maps Mac `Cmd` shortcuts to Windows `Ctrl` when controlling a Windows PC.
  - **Smooth Trackpad Scrolling**: Accumulated, `deltaMode`-normalized vertical and horizontal scrolling with hover-to-target and a **Natural Scroll** toggle.
  - Hides mobile-only **Air Mouse**, **Gamepad**, and touchpad controls while keeping their code intact for Mobile Mode.
- **WebRTC 60 FPS Streaming + MJPEG Fallback**: Streams desktop video over UDP using **WebRTC (`aiortc` + PyAV)** with delta compression for much lower Wi-Fi bandwidth and smoother **60 fps** at `1440p`. Includes a `WebRTC / MJPEG` selector, live `fps • Mbps` stats badge, shared capture across up to 3 peers, and automatic fallback to the shared **MJPEG** broadcaster if WebRTC is unavailable. Presets: `Low (540p • 15fps)`, `Med (720p • 25fps)`, `High (1080p • 35fps)`, and `Ultra (1440p • 60fps)`. Includes multi-monitor selector and one-tap PNG screenshot download.
- **Upgraded Mobile Touchpad**: 1-finger move, tap left-click, 2-finger scroll (no jump on finger release), 2-finger tap right-click, Double-Click button, sensitivity slider, and Natural Scroll toggle.
- **Air Mouse & Presentation Controls**: Single managed `deviceorientation` listener, wrap-around angle handling, deadzone + low-pass smoothing, sensitivity slider, Recenter button, live sensor readout/warning, and slide keys (`F5`, `Esc`, prev/next).
- **Virtual Gamepad**: Pointer-safe buttons (`A`, `B`, `X`, `Y`, `DPAD`, `LB`, `RB`, `LT`, `RT`, `BACK`, `START`), haptic feedback, tilt-to-steer with `Zero Center` calibration, live sensor readout, max-angle slider, unavailable-driver warning banner, and automatic reset on disconnect or error (requires `vgamepad` + ViGEmBus driver on Windows).
- **Keyboard, Unicode Typing & Shortcut Deck**: Enter-key submit, optional `↵ Enter` toggle, Unicode fallback via clipboard paste (`pyperclip`), arrow/navigation keys (`Esc`, `Tab`, `⌫`, `↵`), and one-tap shortcuts (`Copy`, `Paste`, `Undo`, `Alt+Tab`, `Close Tab`, `Task Mgr`).
- **Voice Macros**: Browser Web Speech API commands for media, volume, brightness, scroll, keys, shortcuts, lock, desktop, and case-preserving `type`/`search`.
- **Media, Volume & Brightness**: Playback/volume buttons plus a live brightness slider and `±15` buttons.
- **Window Switcher**: Lists open windows with deduplicated titles and exact-match-first focusing.
- **Tools Tab**:
  - **Connected Devices** list (`X / 3`) with one-tap Disconnect.
  - Two-way **Clipboard Sync** between devices (`pyperclip`).
  - **File Dropzone** (up to 50 MB) saving uploads to `~/Downloads/PocketPilot/`, printing the full path, and offering an **Open Folder** button.
  - **Screen Wake Lock** toggle and **Lock Session** button.
- **Safe Power Controls**: Cross-platform `Lock`, `Sleep`, `Off 15m`, `Off 1h`, and `Cancel` with confirmation dialogs.

## Installation & Usage

```bash
pip install -r requirements.txt
python app.py
```

*(Optional: `pip install opencv-python-headless` enables the faster OpenCV JPEG encoder path for smoother 35–60fps `Ultra` 1440p streaming.)*

## Standalone Host Executables (No Python Setup Required)

You can run PocketPilot on another **Windows**, **macOS**, or **Linux** machine by sending a single standalone binary — no Python installation or repo clone needed on the host device. The controlling device (phone, PC, or Mac) just opens the printed URL/QR code in a browser and enters the 6-digit PIN.

- **Download prebuilt binaries:** Every push to `main` builds `PocketPilot-Windows.exe`, `PocketPilot-macOS`, and `PocketPilot-Linux` under the repository's **Actions → Build Standalone Host Binaries → Artifacts** tab (and tag pushes like `v1.0.0` attach them to a GitHub Release automatically).
- **Build locally:**
  ```bash
  pip install pyinstaller
  python build.py
  ```
  Output is written to `dist/`.

> **First-run OS permissions:**
> - **macOS:** Grant **Accessibility** (mouse/keyboard) and **Screen Recording** (live screen) permissions under **System Settings → Privacy & Security**.
> - **Windows:** Allow the app on **Private networks** when Windows Firewall prompts. (The optional virtual gamepad still requires the ViGEmBus driver.)

### Optional Environment Variables

| Variable | Description | Default |
| --- | --- | --- |
| `POCKETPILOT_PIN` | Custom PIN/token for login | Random 6-digit PIN |
| `POCKETPILOT_PORT` | HTTP server port | `8000` |
| `POCKETPILOT_MAX_CLIENTS` | Maximum simultaneous connected devices | `3` |
| `POCKETPILOT_NO_AUTH` | Set to `1` to disable PIN authentication (trusted LAN only) | `0` |

## Mobile Microphone & Gyroscope (Chrome)

Modern mobile browsers restrict microphone and gyroscope sensors to HTTPS or `localhost`. If voice commands or tilt sensors are blocked over plain HTTP in Chrome:

1. Open Google Chrome on your phone and go to `chrome://flags`.
2. Search for **Insecure origins treated as secure**.
3. Add your exact server URL (e.g., `http://192.168.1.12:8000` from the terminal).
4. Set it to **Enabled** and tap **Relaunch**.
5. Reload PocketPilot and allow microphone/motion permissions when prompted.

## Security Notes

- PocketPilot still uses plaintext HTTP/WebSockets on your LAN unless placed behind a local TLS reverse proxy. Only run it on a trusted, password-protected private Wi-Fi network.
- Do not port-forward port `8000` to the internet, and stop the server with `Ctrl+C` when finished.
