"""Talking to the shared games server (accounts, matches, leaderboards).

The server is a set of database functions in the ArcZero Supabase project,
called over HTTPS. Every call returns a Call right away; the game checks
`call.done` on later frames, so the screen never freezes while it waits.

Desktop: each call runs in a background thread with urllib.
Browser: each call is a JavaScript fetch; Python picks up the answer by id.

The account (username and session token) is shared by all the games:
a file next to the games' saves on the desktop, one localStorage key in
the browser (all games live under the same web address).
"""
import itertools
import json
import os
import sys
import threading
import urllib.error
import urllib.request

WEB = sys.platform == "emscripten"
URL = "https://ntcwsxuzstbplroxswsr.supabase.co/rest/v1/rpc/"
# the public "anon" key: it can only call the games_* functions the server allows
KEY = ("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6Im50Y3dzeHV6c3RicGxyb3hzd3NyIiwi"
       "cm9sZSI6ImFub24iLCJpYXQiOjE3ODAzNjY0ODIsImV4cCI6MjA5NTk0MjQ4Mn0.7XWcUSXrDAqMo-33JjsBFF4Rg2yMh8bcwpYAT2p-dyw")
TIMEOUT = 10
ACCOUNT_KEY = "niruddeshjatra.account"
OFFLINE = "can't reach the server. check your internet."

_JS = """
window.njNet = window.njNet || {
  res: {},
  call(id, url, key, body) {
    fetch(url, {method: 'POST', body: body, headers: {
        'apikey': key, 'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'}})
      .then(async r => { this.res[id] = JSON.stringify({status: r.status, body: await r.text()}); })
      .catch(e => { this.res[id] = JSON.stringify({status: 0, body: String(e)}); });
  },
  take(id) {
    const v = this.res[id];
    if (v === undefined) return '';
    delete this.res[id];
    return v;
  }
};
"""


class Call:
    """One request to the server. Check `done`, then `ok` and `data` or `error`."""

    def __init__(self):
        self.done = False
        self.ok = False
        self.data = None
        self.error = ""
        self.hint = ""        # what went wrong, for the game: auth, username, password, move, code ...

    def finish(self, status, body):
        try:
            payload = json.loads(body) if body else None
        except ValueError:
            payload = None
        if 200 <= status < 300:
            self.ok, self.data = True, payload
        elif status == 0:
            self.error, self.hint = OFFLINE, "offline"
        else:
            payload = payload if isinstance(payload, dict) else {}
            self.hint = payload.get("hint") or ""
            self.error = payload.get("message") if payload.get("code") == "P0001" else ""
            self.error = self.error or "the server had a problem. try again."
        self.done = True


_ids = itertools.count(1)
_pending = {}        # browser only: id -> Call
_js_ready = False


def rpc(name, timeout=TIMEOUT, **args):
    """Start a request; `timeout` (seconds) bounds the desktop request."""
    call = Call()
    body = json.dumps(args)
    if WEB:
        _web_send(call, URL + name, body)
    else:
        threading.Thread(target=_desktop_send, args=(call, URL + name, body, timeout), daemon=True).start()
    return call


def _desktop_send(call, url, body, timeout=TIMEOUT):
    req = urllib.request.Request(url, body.encode(), {
        "apikey": KEY, "Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            call.finish(r.status, r.read().decode())
    except urllib.error.HTTPError as e:
        call.finish(e.code, e.read().decode(errors="replace"))
    except Exception:     # no network, DNS failure, timeout ...
        call.finish(0, "")


def _web_send(call, url, body):
    global _js_ready
    import platform
    if not _js_ready:
        platform.window.eval(_JS)
        _js_ready = True
    n = str(next(_ids))
    _pending[n] = call
    platform.window.njNet.call(n, url, KEY, body)


def pump():
    """Collect finished browser requests. Call once a frame (does nothing on the desktop)."""
    if not WEB or not _pending:
        return
    import platform
    for n in list(_pending):
        raw = platform.window.njNet.take(n)
        if raw:
            reply = json.loads(str(raw))
            _pending.pop(n).finish(int(reply["status"]), reply["body"])


# ---------------------------------------------------------------- the account

def account_path():
    root = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(root, "niruddeshjatra-games", "account.json")


def load_account(path=None):
    """The signed-in player as {"username", "token"}, or None."""
    try:
        if WEB and path is None:
            import platform
            raw = platform.window.localStorage.getItem(ACCOUNT_KEY)
        else:
            with open(path or account_path(), encoding="utf-8") as f:
                raw = f.read()
        data = json.loads(raw) if raw else None
    except (OSError, ValueError, AttributeError):
        return None
    if isinstance(data, dict) and isinstance(data.get("username"), str) and isinstance(data.get("token"), str):
        return {"username": data["username"], "token": data["token"]}
    return None


def save_account(account, path=None):
    """Store the account, or forget it when account is None."""
    raw = json.dumps(account) if account else ""
    try:
        if WEB and path is None:
            import platform
            if account:
                platform.window.localStorage.setItem(ACCOUNT_KEY, raw)
            else:
                platform.window.localStorage.removeItem(ACCOUNT_KEY)
            return
        path = path or account_path()
        if not account:
            if os.path.exists(path):
                os.remove(path)
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            f.write(raw)
        os.replace(path + ".tmp", path)
    except (OSError, AttributeError):
        pass
