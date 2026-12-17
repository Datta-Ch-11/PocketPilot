import io
import os
import socket
import subprocess
import time
import webbrowser
from PIL import Image, ImageDraw


import mss
import psutil
import pyautogui
import pygetwindow as gw
import qrcode
import screen_brightness_control as sbc
import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, StreamingResponse
from PIL import Image
from pydantic import BaseModel

try:
    import vgamepad as vg

    gamepad = vg.VX360Gamepad()
    GAMEPAD_OK = True
except Exception:
    gamepad = None
    GAMEPAD_OK = False

pyautogui.PAUSE = 0
pyautogui.FAILSAFE = False

app = FastAPI()


class TextPayload(BaseModel):
    text: str


HTML_PAGE = """<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
  <title>PC Remote</title>
  <style>
    * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
    body {
      background: #121212; color: #fff; font-family: sans-serif;
      margin: 0; padding: 12px; display: flex; flex-direction: column;
      align-items: center; gap: 10px;
    }
    .top {
      display: flex; justify-content: space-between; align-items: center;
      width: 100%; max-width: 420px;
    }
    h2 { margin: 0; color: #1DB954; font-size: 18px; }
    #status {
      background: #1e1e1e; color: #1DB954; padding: 6px; border-radius: 16px;
      font-size: 12px; text-align: center; width: 100%; max-width: 420px;
    }
    .stats {
      display: flex; justify-content: space-around; background: #181818;
      border-radius: 10px; padding: 7px; width: 100%; max-width: 420px;
      font-size: 12px; color: #aaa;
    }
    .stats b { color: #fff; }
    .card {
      background: #181818; border-radius: 14px; padding: 12px;
      width: 100%; max-width: 420px;
    }
    .title {
      font-size: 11px; color: #aaa; margin-bottom: 8px; font-weight: bold;
      display: flex; justify-content: space-between; align-items: center;
    }
    #sbox {
      display: none; width: 100%; border-radius: 10px; overflow: hidden;
      margin-bottom: 8px; border: 1px solid #333;
    }
    #sfeed { width: 100%; display: block; }
    #pad {
      width: 100%; height: 160px; background: #222; border: 1px solid #333;
      border-radius: 12px; touch-action: none; display: flex;
      align-items: center; justify-content: center; color: #666;
      font-size: 13px; margin-bottom: 8px;
    }
    .g3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; }
    .g2 { display: grid; grid-template-columns: repeat(2, 1fr); gap: 6px; }
    button {
      background: #282828; color: #fff; border: none; border-radius: 10px;
      padding: 11px 6px; font-size: 13px; font-weight: 600; cursor: pointer;
    }
    button:active { background: #1DB954; color: #000; }
    .acc { background: #1DB954; color: #000; }
    .game { background: #6C5CE7; padding: 7px 10px; font-size: 12px; }
    .air { background: #E17055; padding: 7px 10px; font-size: 12px; }
    .voice { background: #0984E3; width: 100%; }
    .voice.on { background: #D63031; }
    .dng { background: #3A1D1D; color: #FF6B6B; }
    .mini { padding: 4px 8px; font-size: 11px; }
    .row { display: flex; gap: 6px; }
    input, select {
      flex: 1; background: #282828; border: 1px solid #444;
      border-radius: 10px; padding: 9px; color: #fff; font-size: 13px;
    }
    .panel {
      display: none; width: 100%; max-width: 420px;
      flex-direction: column; gap: 10px;
    }
    .ba { background: #2ECC71; color: #000; }
    .bb { background: #E74C3C; }
    .bx { background: #3498DB; }
    .by { background: #F1C40F; color: #000; }
  </style>
</head>
<body>
  <div class="top">
    <h2>PC Remote</h2>
    <div>
      <button class="air" id="abtn" onclick="sw('air')">🪄 Air</button>
      <button class="game" id="gbtn" onclick="sw('game')">🎮 Game</button>
    </div>
  </div>

  <div id="status">Connecting...</div>
  <div class="stats">
    <span>🔋 <b id="sb">--%</b></span>
    <span>⚡ CPU <b id="sc">--%</b></span>
    <span>🧠 RAM <b id="sr">--%</b></span>
  </div>

  <!-- Standard View -->
  <div id="stdView" class="panel" style="display:flex">
    <div class="card">
      <div class="title"><span>VOICE MACRO</span></div>
      <button class="voice" id="vbtn" onclick="voice()">🎙️ Tap to Speak Command</button>
    </div>

    <div class="card">
      <div class="title">
        <span>SCREEN &amp; TOUCHPAD</span>
        <button class="mini acc" id="sbtn" onclick="togScr()">👁️ Live Screen</button>
      </div>
      <div id="sbox"><img id="sfeed" onclick="tapScr(event)"></div>
      <div id="pad">1 Finger: Move • 2 Fingers: Scroll</div>
      <div class="g2">
        <button onclick="ms('left_click')">Left Click</button>
        <button onclick="ms('right_click')">Right Click</button>
      </div>
    </div>

    <div class="card">
      <div class="title">
        <span>WINDOWS</span>
        <button class="mini" onclick="getWin()">🔄 Refresh</button>
      </div>
      <div class="row">
        <select id="wsel"></select>
        <button class="acc" onclick="focWin()">Focus</button>
      </div>
    </div>

    <div class="card">
      <div class="title">MEDIA &amp; SCREEN</div>
      <div class="g3" style="margin-bottom:6px">
        <button onclick="cmd('prev')">⏮</button>
        <button class="acc" onclick="cmd('playpause')">⏯</button>
        <button onclick="cmd('next')">⏭</button>
      </div>
      <div class="g3" style="margin-bottom:6px">
        <button onclick="cmd('voldown')">🔉 -</button>
        <button onclick="cmd('mute')">🔇</button>
        <button onclick="cmd('volup')">🔊 +</button>
      </div>
      <div class="g3">
        <button onclick="cmd('brightdown')">🔅 Dim</button>
        <button onclick="cmd('brightup')">🔆 Bright</button>
        <button onclick="cmd('minimize')">🗕 Desk</button>
      </div>
    </div>

    <div class="card">
      <div class="title">TYPE &amp; POWER</div>
      <div class="row" style="margin-bottom:8px">
        <input id="tin" placeholder="Type text...">
        <button class="acc" onclick="txt()">Send</button>
      </div>
      <div class="g3">
        <button onclick="cmd('lock')">🔒 Lock</button>
        <button class="dng" onclick="cmd('shutdown_15')">⏱ Off 15m</button>
        <button onclick="cmd('cancel_shutdown')">✖ Cancel</button>
      </div>
    </div>
  </div>

  <!-- Air Mouse View -->
  <div id="airView" class="panel">
    <div class="card">
      <div class="title"><span>AIR MOUSE</span><span id="ar">Off</span></div>
      <button class="acc" style="width:100%;margin-bottom:8px" id="atog" onclick="togAir()">🪄 Start Air Mouse</button>
      <div class="g2">
        <button style="padding:20px" onclick="ms('left_click')">Left Click</button>
        <button style="padding:20px" onclick="ms('right_click')">Right Click</button>
      </div>
    </div>
    <div class="card">
      <div class="title">SLIDES</div>
      <div class="g2">
        <button onclick="cmd('prev_slide')">⬅️ Prev</button>
        <button class="acc" onclick="cmd('next_slide')">➡️ Next</button>
        <button onclick="cmd('start_ppt')">▶️ Start (F5)</button>
        <button onclick="cmd('esc_key')">✖ Exit (Esc)</button>
      </div>
    </div>
  </div>

  <!-- Gamepad View -->
  <div id="gameView" class="panel">
    <div class="card">
      <div class="title"><span>GYRO STEER</span><span id="gr">Off</span></div>
      <button class="acc" style="width:100%;margin-bottom:8px" id="gtog" onclick="togGyro()">🎡 Enable Tilt Steer</button>
      <div class="g2">
        <button style="background:#C0392B;padding:18px" ontouchstart="gp('LT',1)" ontouchend="gp('LT',0)">🛑 BRAKE</button>
        <button style="background:#27AE60;padding:18px" ontouchstart="gp('RT',1)" ontouchend="gp('RT',0)">⚡ GAS</button>
      </div>
    </div>
    <div class="card">
      <div class="title">GAMEPAD</div>
      <div class="g3" style="margin-bottom:8px">
        <div></div><button ontouchstart="gp('DPAD_UP',1)" ontouchend="gp('DPAD_UP',0)">▲</button><div></div>
        <button ontouchstart="gp('DPAD_LEFT',1)" ontouchend="gp('DPAD_LEFT',0)">◀</button>
        <button ontouchstart="gp('START',1)" ontouchend="gp('START',0)">START</button>
        <button ontouchstart="gp('DPAD_RIGHT',1)" ontouchend="gp('DPAD_RIGHT',0)">▶</button>
        <div></div><button ontouchstart="gp('DPAD_DOWN',1)" ontouchend="gp('DPAD_DOWN',0)">▼</button><div></div>
      </div>
      <div class="g3">
        <div></div><button class="by" ontouchstart="gp('Y',1)" ontouchend="gp('Y',0)">Y</button><div></div>
        <button class="bx" ontouchstart="gp('X',1)" ontouchend="gp('X',0)">X</button>
        <div></div>
        <button class="bb" ontouchstart="gp('B',1)" ontouchend="gp('B',0)">B</button>
        <div></div><button class="ba" ontouchstart="gp('A',1)" ontouchend="gp('A',0)">A</button><div></div>
      </div>
    </div>
  </div>

  <script>
    const st = document.getElementById('status');
    const pad = document.getElementById('pad');
    let view = 'std', airOn = false, gyroOn = false, scrOn = false, ws;

    function conn() {
      ws = new WebSocket((location.protocol === 'https:' ? 'wss:' : 'ws:') + '//' + location.host + '/ws');
      ws.onopen = () => st.innerText = 'Connected';
      ws.onclose = () => setTimeout(conn, 1500);
    }
    conn();

    function sw(t) {
      view = (view === t) ? 'std' : t;
      ['stdView', 'airView', 'gameView'].forEach(v => document.getElementById(v).style.display = 'none');
      document.getElementById(view + 'View').style.display = 'flex';
    }

    function togScr() {
      scrOn = !scrOn;
      const b = document.getElementById('sbox');
      const i = document.getElementById('sfeed');
      if (scrOn) {
        b.style.display = 'block';
        i.src = '/video_feed?' + Date.now();
      } else {
        i.src = '';
        b.style.display = 'none';
      }
    }

    function tapScr(e) {
      const r = e.target.getBoundingClientRect();
      ws.send(JSON.stringify({
        type: 'tap_screen',
        rx: (e.clientX - r.left) / r.width,
        ry: (e.clientY - r.top) / r.height
      }));
    }

    setInterval(async () => {
      try {
        const d = await (await fetch('/api/stats')).json();
        document.getElementById('sb').innerText = d.battery;
        document.getElementById('sc').innerText = d.cpu + '%';
        document.getElementById('sr').innerText = d.ram + '%';
      } catch (e) {}
    }, 3000);

    async function getWin() {
      const d = await (await fetch('/api/windows')).json();
      const s = document.getElementById('wsel');
      s.innerHTML = '';
      d.windows.forEach(w => {
        const o = document.createElement('option');
        o.value = w;
        o.text = w.slice(0, 35);
        s.appendChild(o);
      });
    }
    getWin();

    async function focWin() {
      const w = document.getElementById('wsel').value;
      if (w) {
        const res = await fetch('/api/focus_window', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: w })
        });
        st.innerText = (await res.json()).message;
      }
    }

    function reqOri(cb) {
      if (typeof DeviceOrientationEvent !== 'undefined' && DeviceOrientationEvent.requestPermission) {
        DeviceOrientationEvent.requestPermission().then(r => { if (r === 'granted') cb(); });
      } else {
        cb();
      }
    }

    function togAir() {
      if (!airOn) {
        reqOri(() => {
          airOn = true;
          window.addEventListener('deviceorientation', ori);
          document.getElementById('ar').innerText = 'On';
        });
      } else {
        airOn = false;
        document.getElementById('ar').innerText = 'Off';
      }
    }

    function togGyro() {
      if (!gyroOn) {
        reqOri(() => {
          gyroOn = true;
          window.addEventListener('deviceorientation', ori);
          document.getElementById('gr').innerText = 'On';
        });
      } else {
        gyroOn = false;
        document.getElementById('gr').innerText = 'Off';
        ws.send(JSON.stringify({ type: 'pad_steer', value: 0 }));
      }
    }

    let lg = null, lb = null; 
    function ori(e) {
      if (airOn && view === 'air') {
        if (lg !== null) {
          ws.send(JSON.stringify({
            type: 'move',
            dx: Math.round((e.gamma - lg) * 18),
            dy: Math.round((lb - e.beta) * 18)
          }));
        }
        lg = e.gamma;
        lb = e.beta;
      }
      if (gyroOn && view === 'game') {
        const n = Math.max(-35, Math.min(35, e.beta || 0)) / 35;
        document.getElementById('gr').innerText = Math.round(n * 100) + '%';
        ws.send(JSON.stringify({ type: 'pad_steer', value: n }));
      }
    }

    function gp(b, s) {
      ws.send(JSON.stringify({ type: 'pad_btn', button: b, state: s }));
    }

    function voice() {
      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SR) {
        st.innerText = 'No voice support';
        return;
      }
      const r = new SR();
      const vb = document.getElementById('vbtn');
      r.onstart = () => {
        vb.classList.add('on');
        vb.innerText = '🔴 Listening...';
      };
      r.onresult = async e => {
        const t = e.results[0][0].transcript;
        const res = await fetch('/api/voice', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: t })
        });
        st.innerText = (await res.json()).message;
      };
      r.onerror = e => st.innerText = 'Error: ' + e.error;
      r.onend = () => {
        vb.classList.remove('on');
        vb.innerText = '🎙️ Tap to Speak Command';
      };
      r.start();
    }

    let lx = 0, ly = 0, mv = false, tc = 0;
    pad.addEventListener('touchstart', e => {
      e.preventDefault();
      tc = e.touches.length;
      lx = e.touches[0].clientX;
      ly = e.touches[0].clientY;
      mv = false;
    }, { passive: false });

    pad.addEventListener('touchmove', e => {
      e.preventDefault();
      const dx = (e.touches[0].clientX - lx) * 1.8;
      const dy = (e.touches[0].clientY - ly) * 1.8;
      if (Math.abs(dx) > 1 || Math.abs(dy) > 1) {
        mv = true;
        const payload = e.touches.length === 2
          ? { type: 'scroll', dy: Math.round(-dy * 2) }
          : { type: 'move', dx: Math.round(dx), dy: Math.round(dy) };
        ws.send(JSON.stringify(payload));
        lx = e.touches[0].clientX;
        ly = e.touches[0].clientY;
      }
    }, { passive: false });

    pad.addEventListener('touchend', e => {
      e.preventDefault();
      if (!mv && tc === 1) ms('left_click');
    }, { passive: false });

    function ms(a) {
      ws.send(JSON.stringify({ type: a }));
    }

    async function cmd(a) {
      st.innerText = (await (await fetch('/api/' + a, { method: 'POST' })).json()).message;
    }

    async function txt() {
      const i = document.getElementById('tin');
      if (i.value) {
        const res = await fetch('/api/type', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: i.value })
        });
        st.innerText = (await res.json()).message;
        i.value = '';
      }
    }
  </script>
</body>
</html>
"""


def gen_frames():
    with mss.mss() as sct:
        mon = sct.monitors[1]
        while True:
            raw = sct.grab(mon)
            img = Image.frombytes("RGB", raw.size, raw.rgb)
            
            # Get cursor position relative to primary monitor & scale to thumbnail
            mx, my = pyautogui.position()
            scale_x = 640 / raw.width
            scale_y = 360 / raw.height
            img.thumbnail((640, 360))
            
            cx = int((mx - mon["left"]) * scale_x)
            cy = int((my - mon["top"]) * scale_y)
            
            # Draw a visible cursor dot with a white border
            draw = ImageDraw.Draw(img)
            draw.ellipse((cx - 6, cy - 6, cx + 6, cy + 6), fill="#1DB954", outline="white", width=2)
            
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=45)
            yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + buf.getvalue() + b"\r\n")
            time.sleep(0.15)



@app.get("/video_feed")
def video_feed():
    return StreamingResponse(
        gen_frames(),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


@app.get("/api/stats")
def get_stats():
    bat = psutil.sensors_battery()
    b_str = f"{bat.percent}%{'⚡' if bat.power_plugged else ''}" if bat else "AC"
    return {
        "battery": b_str,
        "cpu": psutil.cpu_percent(),
        "ram": psutil.virtual_memory().percent,
    }


@app.get("/api/windows")
def list_windows():
    return {"windows": [w.title for w in gw.getAllWindows() if w.title.strip()]}


@app.post("/api/focus_window")
def focus_window(p: TextPayload):
    wins = gw.getWindowsWithTitle(p.text)
    if wins:
        try:
            if wins[0].isMinimized:
                wins[0].restore()
            wins[0].activate()
            return {"message": f"Focused: {p.text[:20]}"}
        except Exception:
            pass
    return {"message": "Could not focus window"}


@app.get("/", response_class=HTMLResponse)
def home():
    return HTML_PAGE


@app.websocket("/ws")
async def ws_end(ws: WebSocket):
    await ws.accept()
    bmap = (
        {
            "A": vg.XUSB_BUTTON.XUSB_GAMEPAD_A,
            "B": vg.XUSB_BUTTON.XUSB_GAMEPAD_B,
            "X": vg.XUSB_BUTTON.XUSB_GAMEPAD_X,
            "Y": vg.XUSB_BUTTON.XUSB_GAMEPAD_Y,
            "START": vg.XUSB_BUTTON.XUSB_GAMEPAD_START,
            "DPAD_UP": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_UP,
            "DPAD_DOWN": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_DOWN,
            "DPAD_LEFT": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_LEFT,
            "DPAD_RIGHT": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_RIGHT,
        }
        if GAMEPAD_OK
        else {}
    )
    try:
        while True:
            d = await ws.receive_json()
            t = d.get("type")
            if t == "move":
                pyautogui.moveRel(d.get("dx", 0), d.get("dy", 0))
            elif t == "scroll":
                pyautogui.scroll(d.get("dy", 0))
            elif t == "left_click":
                pyautogui.click()
            elif t == "right_click":
                pyautogui.rightClick()
            elif t == "tap_screen":
                sw, sh = pyautogui.size()
                pyautogui.click(int(d["rx"] * sw), int(d["ry"] * sh))
            elif t == "pad_btn" and GAMEPAD_OK:
                b, s = d.get("button"), d.get("state", 0)
                if b == "RT":
                    gamepad.right_trigger_float(float(s))
                elif b == "LT":
                    gamepad.left_trigger_float(float(s))
                elif b in bmap:
                    action = gamepad.press_button if s == 1 else gamepad.release_button
                    action(bmap[b])
                gamepad.update()
            elif t == "pad_steer" and GAMEPAD_OK:
                gamepad.left_joystick_float(
                    x_value_float=float(d.get("value", 0)),
                    y_value_float=0.0,
                )
                gamepad.update()
    except WebSocketDisconnect:
        if GAMEPAD_OK:
            gamepad.reset()
            gamepad.update()


@app.post("/api/voice")
def voice_cmd(p: TextPayload):
    c = p.text.lower()
    if any(w in c for w in ("play", "pause")):
        pyautogui.press("playpause")
        return {"message": "Play/Pause"}
    if "next" in c:
        pyautogui.press("nexttrack")
        return {"message": "Next"}
    if "prev" in c or "back" in c:
        pyautogui.press("prevtrack")
        return {"message": "Previous"}
    if "volume up" in c:
        pyautogui.press("volumeup", presses=5)
        return {"message": "Vol +"}
    if "volume down" in c:
        pyautogui.press("volumedown", presses=5)
        return {"message": "Vol -"}
    if "mute" in c:
        pyautogui.press("volumemute")
        return {"message": "Muted"}
    if "lock" in c:
        return control_pc("lock")
    if "desktop" in c:
        return control_pc("minimize")
    if c.startswith(("type ", "search ")):
        txt = c.split(" ", 1)[1]
        pyautogui.write(txt, interval=0.02)
        pyautogui.press("enter")
        return {"message": f"Typed: {txt}"}
    return {"message": f"Unknown: {p.text}"}


@app.post("/api/type")
def type_txt(p: TextPayload):
    pyautogui.write(p.text, interval=0.02)
    pyautogui.press("enter")
    return {"message": f"Typed: {p.text[:20]}"}


@app.post("/api/{action}")
def control_pc(action: str):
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
        pyautogui.press(keys[action])
        return {"message": f"Sent: {action}"}
    if action in ("brightup", "brightdown"):
        try:
            current = sbc.get_brightness(display=0)[0]
            v = max(0, min(100, current + (15 if action == "brightup" else -15)))
            sbc.set_brightness(v, display=0)
            return {"message": f"Brightness: {v}%"}
        except Exception:
            return {"message": "Brightness unavailable"}
    if action == "minimize":
        pyautogui.hotkey("win", "d")
        return {"message": "Desktop"}
    if action == "lock":
        subprocess.run(["rundll32.exe", "user32.dll,LockWorkStation"])
        return {"message": "Locked"}
    if action == "shutdown_15":
        os.system("shutdown /s /t 900")
        return {"message": "Off in 15m"}
    if action == "cancel_shutdown":
        os.system("shutdown /a")
        return {"message": "Cancelled"}
    return {"message": "Unknown"}


if __name__ == "__main__":
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.connect(("8.8.8.8", 80))
    ip = s.getsockname()[0]
    s.close()

    url = f"http://{ip}:8000"
    qr = qrcode.QRCode(border=1)
    qr.add_data(url)
    qr.make(fit=True)
    qr.print_ascii(invert=True)
    print(f"\n👉 {url}\n")

    uvicorn.run(app, host="0.0.0.0", port=8000)