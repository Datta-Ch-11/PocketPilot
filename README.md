POCKETPILOT: (it works straight from any mobile browser [chrome is reccomended] over local Wi-Fi)

PocketPilot is a lightweight, self-hosted FastAPI application that turns any smartphone or tablet on your local Wi-Fi network into an all-in-one wireless controller for your Windows PC—requiring zero app installation on your phone, just a quick scan of the QR code automatically printed in your terminal when the server starts. Built as a single, mobile-friendly web interface served over your LAN, it combines a live MJPEG screen viewer (powered by mss and Pillow) with direct tap-to-click support, a multi-touch trackpad (1-finger cursor movement, tap-to-left-click, 2-finger scrolling), a gyroscope-based air mouse with slide navigation keys (F5, Esc, prev/next), a virtual Xbox 360 gamepad with tilt-to-steer controls and analog gas/brake triggers (vgamepad), browser-based voice macros using the Web Speech API, real-time system telemetry (battery, CPU, and RAM via psutil), open window listing and focusing (pygetwindow), media/volume/brightness controls (screen-brightness-control), remote text typing, and instant workstation lock or 15-minute shutdown/cancel actions. 

To run PocketPilot, you need Python 3.9+, a Windows 10/11 PC (for full compatibility with rundll32.exe, shutdown, pygetwindow, and the optional ViGEmBus driver for Xbox 360 emulation), the required pip packages (fastapi, uvicorn, mss, psutil, pyautogui, pygetwindow, qrcode, pillow, pydantic, screen-brightness-control, and vgamepad), and both devices connected to the same private Wi-Fi network—noting that modern mobile browsers typically restrict gyroscope and microphone/voice features to HTTPS or localhost, so those sensors may require a local TLS proxy if blocked over plain HTTP.

If the voice command function is not working (On Chrome), 
1. Open Google Chrome on your phone.
2. In the address bar, type chrome://flags and press Enter.
3. In the search box at the top of the Flags page, type insecure origins.
4. Find the setting titled Insecure origins treated as secure.
5. Tap the text box inside that setting and type your laptop's exact server URL (e.g., http://192.168.1.12:8000 — check your Python terminal for the exact IP address).
6. Change the dropdown menu next to it from Disabled to Enabled.
7. Tap the Relaunch button at the bottom of the screen to restart Chrome.
8. Reload your PC Remote page and tap Tap to Speak Command — Chrome will now prompt you to Allow microphone permission.

From a safety and security standpoint, PocketPilot carries real operational and network risks because it binds to 0.0.0.0:8000 with no built-in authentication, sends all keystrokes, voice commands, and live screen frames in plaintext over HTTP/WebSockets, disables pyautogui.FAILSAFE, and executes power commands (Lock, Off 15m) immediately without confirmation dialogs; keeping the live screen feed active also adds mild CPU and Wi-Fi overhead from continuous JPEG capture every 0.15 seconds, and brief network drops in gamepad mode can momentarily hold steering or trigger inputs until the WebSocket disconnect handler resets the virtual controller. 

Because anyone on the same network who finds your local IP and port can view your screen, move your mouse, and inject arbitrary keystrokes via /api/type or /api/voice, you should only run PocketPilot on a trusted, password-protected home Wi-Fi network, avoid port-forwarding port 8000 or using it on public Wi-Fi, allow it only on Private networks in Windows Firewall, and stop the server with Ctrl+C as soon as you're done—while considering adding token/PIN authentication and HTTPS if you plan to use it regularly.

Also note that some features may not work properly like the airmouse or gamepad which uses your phone's gyroscope and sensors to receive inputs. Code has to be updated and fine-tuned to work properly.

Thank you for using our product
