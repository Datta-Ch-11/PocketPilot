# PocketPilot

PocketPilot is a lightweight, self-hosted FastAPI application that turns any smartphone or tablet browser on your local Wi-Fi network into a wireless controller for your Windows PC—with zero app installation on your phone. Scan the QR code printed in your terminal to connect and authenticate automatically.

## Features

- **PIN Authentication & QR Auto-Login**: Generates a random 6-digit PIN on startup (embedded in the QR code URL). All API, screen-stream, and WebSocket endpoints require authentication via session cookie, query token, or `X-PocketPilot-Token` header.
- **Live Screen Viewer & Screenshot**: Multi-monitor selector, quality presets (`Low`, `Med`, `High`), aligned cursor dot, tap-to-click mapped to the selected display, one-tap PNG screenshot download, and automatic stream stop when switching views.
- **Upgraded Touchpad**: 1-finger move, tap left-click, 2-finger scroll (no jump on finger release), 2-finger tap right-click, Double-Click button, sensitivity slider, and Natural Scroll toggle.
- **Air Mouse & Presentation Controls**: Single managed `deviceorientation` listener, wrap-around angle handling, deadzone + low-pass smoothing, sensitivity slider, Recenter button, and slide keys (`F5`, `Esc`, prev/next).
- **Virtual Xbox 360 Gamepad**: Pointer-safe buttons (`A`, `B`, `X`, `Y`, `DPAD`, `LB`, `RB`, `LT`, `RT`, `BACK`, `START`), haptic feedback, tilt-to-steer with `Zero Center` calibration and max-angle slider, plus automatic reset on disconnect or error (requires `vgamepad` + ViGEmBus driver on Windows).
- **Keyboard, Unicode Typing & Shortcut Deck**: Enter-key submit, optional `↵ Enter` toggle, Unicode fallback via clipboard paste (`pyperclip`), arrow/navigation keys (`Esc`, `Tab`, `⌫`, `↵`), and one-tap shortcuts (`Copy`, `Paste`, `Undo`, `Alt+Tab`, `Close Tab`, `Task Mgr`).
- **Voice Macros**: Browser Web Speech API commands for media, volume, brightness, scroll, keys, shortcuts, lock, desktop, and case-preserving `type`/`search`.
- **Media, Volume & Brightness**: Playback/volume buttons plus a live brightness slider and `±15` buttons.
- **Window Switcher**: Lists open windows with deduplicated titles and exact-match-first focusing.
- **Tools Tab**:
  - Two-way **Clipboard Sync** between phone and PC (`pyperclip`).
  - **File Dropzone** (up to 50 MB) saving uploads to `~/Downloads/PocketPilot/`.
  - **Screen Wake Lock** toggle and **Lock Session** button.
- **Safe Power Controls**: Confirmation modal before `Lock`, `Sleep`, `Off 15m`, and `Off 1h` (Windows), plus `Cancel`.

## Installation & Usage

```bash
pip install -r requirements.txt
python app.py
```

### Optional Environment Variables

| Variable | Description | Default |
| --- | --- | --- |
| `POCKETPILOT_PIN` | Custom PIN/token for login | Random 6-digit PIN |
| `POCKETPILOT_PORT` | HTTP server port | `8000` |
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
