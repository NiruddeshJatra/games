"""Text boxes for the sign-in screen and room codes.

Desktop: pygame's own text input; click a box to type in it.
Browser: a real (invisible) HTML <input> sits on top of each box, so a tap
opens the phone's keyboard and password managers work. The game reads what
is typed from it and draws the text itself, so it still looks like the game around it.
"""
import sys

import pygame as pg

WEB = sys.platform == "emscripten"
USERNAME_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")
CODE_CHARS = set("ABCDEFGHJKLMNPQRSTUVWXYZ")

_JS = """
window.njFields = window.njFields || {
  els: {}, enter: 0, tab: 0, esc: 0,
  set(id, x, y, w, h, kind, maxlen) {
    let e = this.els[id];
    if (!e) {
      e = document.createElement('input');
      e.autocomplete = kind === 'password' ? 'current-password' : 'username';
      e.autocapitalize = kind === 'code' ? 'characters' : 'off';
      e.spellcheck = false;
      e.style.cssText = 'position:fixed;z-index:20;margin:0;padding:0;border:0;outline:none;' +
        'background:transparent;color:transparent;caret-color:transparent;font-size:16px;opacity:0.01';
      e.addEventListener('keydown', ev => {
        if (ev.key === 'Enter') { this.enter = 1; ev.preventDefault(); }
        else if (ev.key === 'Tab') { this.tab = 1; ev.preventDefault(); }
        else if (ev.key === 'Escape') { this.esc = 1; }
        else if (!ev.ctrlKey && !ev.metaKey && !ev.altKey &&
                 (ev.key.length === 1 || ev.key === 'Backspace' || ev.key === 'Delete')) {
          // the game engine cancels the browser's own typing, so the box is edited by hand here
          ev.preventDefault();
          const a = e.selectionStart ?? e.value.length, b = e.selectionEnd ?? a;
          let from = a, to = b, put = '';
          if (ev.key.length === 1) put = ev.key;
          else if (a === b) { if (ev.key === 'Backspace') from = Math.max(0, a - 1); else to = a + 1; }
          const v = e.value.slice(0, from) + put + e.value.slice(to);
          if (v.length <= e.maxLength) { e.value = v; e.setSelectionRange(from + put.length, from + put.length); }
        }
        ev.stopPropagation();
      });
      e.addEventListener('keyup', ev => ev.stopPropagation());
      document.body.appendChild(e);
      this.els[id] = e;
    }
    e.type = kind === 'password' ? 'password' : 'text';
    e.maxLength = maxlen;
    const c = (document.getElementById('canvas') || document.querySelector('canvas')).getBoundingClientRect();
    const sx = c.width / 600, sy = c.height / 800;
    e.style.left = (c.left + x * sx) + 'px';
    e.style.top = (c.top + y * sy) + 'px';
    e.style.width = (w * sx) + 'px';
    e.style.height = (h * sy) + 'px';
  },
  get(id) { const e = this.els[id]; return e ? e.value : ''; },
  put(id, v) { const e = this.els[id]; if (e && e.value !== v) e.value = v; },
  focus(id) { const e = this.els[id]; if (e) e.focus(); },
  focused() {
    for (const id in this.els) if (document.activeElement === this.els[id]) return id;
    return '';
  },
  flag(name) { const v = this[name]; this[name] = 0; return v; },
  clear() {
    for (const id in this.els) this.els[id].remove();
    this.els = {};
    this.enter = this.tab = this.esc = 0;
  }
};
"""


class Field:
    def __init__(self, name, rect, kind="text", maxlen=16):
        self.name, self.rect, self.kind, self.maxlen = name, pg.Rect(rect), kind, maxlen
        self.value = ""

    def clean(self, text):
        if self.kind == "code":
            text = "".join(ch for ch in text.upper() if ch in CODE_CHARS)
        elif self.kind == "username":
            text = "".join(ch for ch in text if ch in USERNAME_CHARS)
        return text[:self.maxlen]


class Fields:
    """A set of text boxes on one screen. Exactly one has the focus, or none."""

    def __init__(self, fields):
        self.fields = fields
        self.focus = 0 if fields else None
        pg.key.start_text_input()       # in the browser this also stops the engine eating letters
        if WEB:
            import platform
            self.js = platform.window
            self.js.eval(_JS)
            self.js.njFields.clear()
            self._place()
            self.js.njFields.focus(fields[0].name)

    def __getitem__(self, name):
        return next(f for f in self.fields if f.name == name)

    def focused(self):
        return self.fields[self.focus] if self.focus is not None else None

    def _place(self):
        for f in self.fields:
            self.js.njFields.set(f.name, f.rect.x, f.rect.y, f.rect.w, f.rect.h, f.kind, f.maxlen)

    def close(self):
        if WEB:
            self.js.njFields.clear()
        pg.key.stop_text_input()

    def update(self):
        """Browser: copy what was typed into the HTML boxes. Returns 'enter', 'tab', 'esc' or None."""
        if not WEB:
            return None
        nf = self.js.njFields
        self._place()                 # the canvas may have been resized
        for f in self.fields:
            raw = str(nf.get(f.name))
            f.value = f.clean(raw)
            if f.value != raw:
                nf.put(f.name, f.value)
        name = str(nf.focused())
        self.focus = next((k for k, f in enumerate(self.fields) if f.name == name), None)
        for flag in ("enter", "tab", "esc"):
            if int(nf.flag(flag)):
                if flag == "tab":
                    self.next()
                return flag
        return None

    def next(self):
        self.focus = 0 if self.focus is None else (self.focus + 1) % len(self.fields)
        if WEB:
            self.js.njFields.focus(self.fields[self.focus].name)

    def click(self, pos):
        """Desktop: focus the box under the pointer. True if a box was hit."""
        for k, f in enumerate(self.fields):
            if f.rect.collidepoint(pos):
                self.focus = k
                return True
        return False

    def handle(self, event):
        """Desktop typing. Returns 'enter', 'tab', 'esc' or None."""
        if WEB:
            return None
        f = self.focused()
        if event.type == pg.TEXTINPUT and f:
            f.value = f.clean(f.value + event.text)
        elif event.type == pg.KEYDOWN:
            if event.key == pg.K_BACKSPACE and f:
                f.value = f.value[:-1]
            elif event.key in (pg.K_RETURN, pg.K_KP_ENTER):
                return "enter"
            elif event.key == pg.K_TAB:
                self.next()
                return "tab"
            elif event.key == pg.K_ESCAPE:
                return "esc"
        return None
