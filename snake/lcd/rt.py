"""A live connection to the other players' devices: Supabase Realtime broadcast.

The host's device sends the board about 8 times a second; the others send
their turns. Messages go through Supabase's Realtime server on a channel named
after the match; nothing is stored.

Desktop: a small WebSocket client on a background thread (standard library
only). Browser: the page's own WebSocket, through a few lines of JavaScript.
Either way the game calls `send` and `take` once a frame and never waits.
"""
import base64
import json
import os
import queue
import socket
import ssl
import struct
import sys
import threading
import time

from engine.net import KEY

WEB = sys.platform == "emscripten"
HOST = "ntcwsxuzstbplroxswsr.supabase.co"
PATH = f"/realtime/v1/websocket?apikey={KEY}&vsn=1.0.0"
HEARTBEAT = 25          # seconds between "still here" messages the server expects


def join_message(topic):
    return {"topic": f"realtime:{topic}", "event": "phx_join", "ref": "1", "join_ref": "1",
            "payload": {"config": {"broadcast": {"self": False, "ack": False},
                                   "presence": {"key": ""}, "private": False}}}


def broadcast_message(topic, event, payload, ref):
    return {"topic": f"realtime:{topic}", "event": "broadcast", "ref": str(ref), "join_ref": "1",
            "payload": {"type": "broadcast", "event": event, "payload": payload}}


def read_message(msg):
    """("joined", None) for the join reply, (event, payload) for a broadcast, else None."""
    if msg.get("event") == "phx_reply" and msg.get("ref") == "1":
        return ("joined", None) if (msg.get("payload") or {}).get("status") == "ok" else ("refused", None)
    if msg.get("event") == "broadcast":
        inner = msg.get("payload") or {}
        return inner.get("event"), inner.get("payload")
    if msg.get("event") in ("phx_close", "phx_error"):
        return ("refused", None)
    return None


# ---------------------------------------------------------------- WebSocket frames (desktop)

def encode_frame(text, opcode=1, mask=None):
    """A masked client frame (clients must mask what they send)."""
    data = text.encode() if isinstance(text, str) else text
    mask = mask or os.urandom(4)
    head = bytes([0x80 | opcode])
    n = len(data)
    if n < 126:
        head += bytes([0x80 | n])
    elif n < 65536:
        head += bytes([0x80 | 126]) + struct.pack(">H", n)
    else:
        head += bytes([0x80 | 127]) + struct.pack(">Q", n)
    return head + mask + bytes(b ^ mask[k % 4] for k, b in enumerate(data))


def decode_frame(read):
    """Reads one frame with `read(n)`; returns (fin, opcode, payload)."""
    b0, b1 = read(2)
    n = b1 & 0x7F
    if n == 126:
        n = struct.unpack(">H", read(2))[0]
    elif n == 127:
        n = struct.unpack(">Q", read(8))[0]
    mask = read(4) if b1 & 0x80 else None
    data = read(n) if n else b""
    if mask:
        data = bytes(b ^ mask[k % 4] for k, b in enumerate(data))
    return bool(b0 & 0x80), b0 & 0x0F, data


class _Desktop:
    def __init__(self, topic):
        self.topic, self.inbox, self.state = topic, queue.Queue(), "connecting"
        self.lock, self.ref, self.sock = threading.Lock(), 1, None
        threading.Thread(target=self._run, daemon=True).start()

    def _read(self, n):
        out = b""
        while len(out) < n:
            chunk = self.sock.recv(n - len(out))
            if not chunk:
                raise ConnectionError("closed")
            out += chunk
        return out

    def _send_raw(self, frame):
        with self.lock:
            self.sock.sendall(frame)

    def _send(self, msg):
        self._send_raw(encode_frame(json.dumps(msg)))

    def _run(self):
        try:
            raw = socket.create_connection((HOST, 443), timeout=10)
            self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=HOST)
            key = base64.b64encode(os.urandom(16)).decode()
            self.sock.sendall((f"GET {PATH} HTTP/1.1\r\nHost: {HOST}\r\nUpgrade: websocket\r\n"
                               f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                               "Sec-WebSocket-Version: 13\r\n\r\n").encode())
            head = b""
            while b"\r\n\r\n" not in head:
                head += self._read(1)
            if b" 101 " not in head.split(b"\r\n")[0]:
                raise ConnectionError("no upgrade")
            self.sock.settimeout(None)
            self._send(join_message(self.topic))
            threading.Thread(target=self._beat, daemon=True).start()
            parts = b""
            while True:
                fin, op, data = decode_frame(self._read)
                if op == 9:
                    self._send_raw(encode_frame(data, opcode=10))
                elif op == 8:
                    break
                elif op in (0, 1):
                    parts += data
                    if fin:
                        got = read_message(json.loads(parts))
                        parts = b""
                        if got and got[0] in ("joined", "refused"):
                            self.state = got[0]
                        elif got:
                            self.inbox.put(got)
        except Exception:
            pass
        self.state = "closed"

    def _beat(self):
        while self.state in ("connecting", "joined"):
            time.sleep(HEARTBEAT)
            try:
                self._send({"topic": "phoenix", "event": "heartbeat", "payload": {}, "ref": "hb"})
            except Exception:
                return

    def send(self, event, payload):
        if self.state != "joined":
            return
        self.ref += 1
        try:
            self._send(broadcast_message(self.topic, event, payload, self.ref))
        except Exception:
            self.state = "closed"

    def take(self):
        out = []
        while not self.inbox.empty():
            out.append(self.inbox.get())
        return out

    def close(self):
        self.state = "closed"
        try:
            self.sock.close()
        except Exception:
            pass


# ---------------------------------------------------------------- browser

_JS = r"""
window.njRT = {
  ws: null, st: "closed", q: [], hb: null, ref: 1, topic: "",
  open(url, topic, join) {
    this.close(); this.st = "connecting"; this.q = []; this.topic = topic;
    const ws = new WebSocket(url); this.ws = ws;
    ws.onopen = () => {
      ws.send(join);
      this.hb = setInterval(() => { try { ws.send('{"topic":"phoenix","event":"heartbeat","payload":{},"ref":"hb"}'); } catch (e) {} }, 25000);
    };
    ws.onmessage = (e) => {
      if (ws !== this.ws) return;
      const m = JSON.parse(e.data);
      if (m.event === "phx_reply" && m.ref === "1") { this.st = m.payload && m.payload.status === "ok" ? "joined" : "refused"; }
      else if (m.event === "broadcast") { this.q.push([m.payload.event, m.payload.payload]); }
      else if (m.event === "phx_close" || m.event === "phx_error") { this.st = "refused"; }
    };
    ws.onclose = () => { if (ws === this.ws) this.st = "closed"; };
  },
  send(text) { if (this.ws && this.st === "joined") { try { this.ws.send(text); } catch (e) {} } },
  take() { const out = JSON.stringify(this.q); this.q = []; return out; },
  state() { return this.st; },
  close() { if (this.hb) clearInterval(this.hb); this.hb = null; if (this.ws) { try { this.ws.close(); } catch (e) {} } this.ws = null; this.st = "closed"; },
};
"""


_js_ready = False


class _Web:
    def __init__(self, topic):
        global _js_ready
        import platform
        self.js, self.topic, self.ref = platform.window, topic, 1
        if not _js_ready:
            self.js.eval(_JS)
            _js_ready = True
        self.js.njRT.open(f"wss://{HOST}{PATH}", f"realtime:{topic}", json.dumps(join_message(topic)))

    @property
    def state(self):
        return str(self.js.njRT.state())

    def send(self, event, payload):
        self.ref += 1
        self.js.njRT.send(json.dumps(broadcast_message(self.topic, event, payload, self.ref)))

    def take(self):
        return [tuple(item) for item in json.loads(str(self.js.njRT.take()))]

    def close(self):
        self.js.njRT.close()


def channel(topic):
    """Open the live channel for one match. `.state` is connecting, joined, refused or closed."""
    return _Web(topic) if WEB else _Desktop(topic)
