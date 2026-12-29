"""Deliver text and keys to Claude Code: tmux send-keys, or paste into the focused app."""

from __future__ import annotations

import re
import subprocess
import time

from .config import OutputConfig


def parse_lsappinfo_name(out: str) -> str:
    """Handles both `"LSDisplayName"="Code"` and `"Code" ASN:0x0-0x1:` output styles."""
    m = re.search(r'"LSDisplayName"\s*=\s*"([^"]+)"', out) or re.match(r'\s*"([^"]+)"', out)
    return m.group(1) if m else ""


def frontmost_app() -> str:
    """Name of the frontmost app, via lsappinfo (needs no permission)."""
    try:
        asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True, timeout=2).stdout.strip()
        out = subprocess.run(
            ["lsappinfo", "info", "-only", "name", asn], capture_output=True, text=True, timeout=2
        ).stdout
        return parse_lsappinfo_name(out)
    except Exception:
        return ""


class InjectError(RuntimeError):
    pass


class TmuxInjector:
    def __init__(self, target: str):
        self.target = target

    def _run(self, *args: str) -> None:
        r = subprocess.run(["tmux", *args], capture_output=True, text=True)
        if r.returncode != 0:
            raise InjectError(f"tmux {' '.join(args[:3])}: {r.stderr.strip()}")

    def type(self, text: str) -> None:
        self._run("send-keys", "-t", self.target, "-l", "--", text)

    def replace(self, backspaces: int, text: str) -> None:
        if backspaces:
            self._run("send-keys", "-t", self.target, "-N", str(backspaces), "BSpace")
        if text:
            self.type(text)

    def release(self) -> None:
        pass

    def submit(self) -> None:
        self._run("send-keys", "-t", self.target, "Enter")

    def interrupt(self) -> None:
        self._run("send-keys", "-t", self.target, "Escape")

    def clear(self, keys: list[str]) -> None:
        for k in keys:
            self._run("send-keys", "-t", self.target, _tmux_key(k))


def _tmux_key(k: str) -> str:
    k = k.lower()
    if k.startswith("ctrl+"):
        return "C-" + k[5:]
    return k


def accessibility_trusted() -> bool:
    """True if this process may post keyboard events (System Settings, Accessibility)."""
    try:
        import ctypes
        import ctypes.util

        lib = ctypes.cdll.LoadLibrary(ctypes.util.find_library("ApplicationServices"))
        lib.AXIsProcessTrusted.restype = ctypes.c_bool
        return bool(lib.AXIsProcessTrusted())
    except Exception:
        return False


def press_combo(kb, combo: str) -> None:
    """Press e.g. "ctrl+alt+cmd+v" with a pynput Controller."""
    from pynput.keyboard import Key

    mods = {"ctrl": Key.ctrl, "alt": Key.alt, "cmd": Key.cmd, "shift": Key.shift}
    parts = combo.lower().split("+")
    held = [mods[m] for m in parts[:-1]]
    name = parts[-1]
    # Named keys ("backspace", "enter", "esc", ...) map to pynput Keys; single characters pass through.
    key = getattr(Key, {"esc": "esc", "return": "enter"}.get(name, name), name) if len(name) > 1 else name
    with kb.pressed(*held):
        kb.press(key)
        kb.release(key)


class PasteInjector:
    """Clipboard paste + Return into whatever app is frontmost. Needs Accessibility permission."""

    def __init__(self, cfg: OutputConfig):
        self.cfg = cfg
        self._saved: str | None = None  # your clipboard, while live text borrows it
        self._lent = ""  # what we put there last
        self._pasted_at = 0.0

    def _guard(self) -> None:
        if not accessibility_trusted():
            raise InjectError(
                "Accessibility permission missing: macOS silently drops our key presses. Enable the app "
                "that runs mic (e.g. Terminal) in System Settings, Privacy & Security, Accessibility, "
                "then quit and reopen it."
            )
        if self.cfg.focus_app:
            subprocess.run(["open", "-a", self.cfg.focus_app], capture_output=True)
            time.sleep(0.4)
        app = frontmost_app().lower()
        if not any(a.lower() in app for a in self.cfg.allowed_apps):
            raise InjectError(f"refusing to type into '{app}' (not in allowed_apps)")
        if self.cfg.focus_keys:
            kb = self._kb()
            for combo in self.cfg.focus_keys:
                press_combo(kb, combo)
            time.sleep(0.25)  # let the focus change settle before pasting

    def _kb(self):
        from pynput.keyboard import Controller

        return Controller()

    def type(self, text: str) -> None:
        self._guard()
        self._paste(text)

    def replace(self, backspaces: int, text: str) -> None:
        """Take back the last characters we typed, then type text. Made for quick updates: the clipboard is
        only given back by release()."""
        self._guard()
        kb = self._kb()
        for _ in range(backspaces):
            press_combo(kb, "backspace")
        if not text:
            return
        self._settle()
        if self._saved is None and self.cfg.restore_clipboard:
            self._saved = _pbpaste()
        _pbcopy(text)
        self._lent = text
        press_combo(kb, "cmd+v")
        self._pasted_at = time.monotonic()

    def _settle(self) -> None:
        """The app reads the clipboard a moment after Cmd+V: do not change it before that."""
        time.sleep(max(0.0, self._pasted_at + 0.15 - time.monotonic()))

    def release(self) -> None:
        if self._saved is None:
            return
        self._settle()
        if _pbpaste() == self._lent:  # otherwise you copied something in the meantime
            _pbcopy(self._saved)
        self._saved = None

    def _paste(self, text: str) -> None:
        from pynput.keyboard import Key

        saved = _pbpaste() if self.cfg.restore_clipboard else None
        _pbcopy(text)
        kb = self._kb()
        with kb.pressed(Key.cmd):
            kb.press("v")
            kb.release("v")
        time.sleep(0.2)
        if saved is not None:
            _pbcopy(saved)

    def interrupt(self) -> None:
        self.press("esc")

    def press(self, combo: str) -> None:
        self._guard()
        press_combo(self._kb(), combo)

    def submit(self) -> None:
        from pynput.keyboard import Key

        self._guard()
        time.sleep(self.cfg.submit_delay_s)
        kb = self._kb()
        kb.press(Key.enter)
        kb.release(Key.enter)

    def clear(self, keys: list[str]) -> None:
        self._guard()
        kb = self._kb()
        for k in keys:
            press_combo(kb, k)


def _pbcopy(text: str) -> None:
    subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True)


def _pbpaste() -> str:
    r = subprocess.run(["pbpaste"], capture_output=True)
    return r.stdout.decode("utf-8", errors="replace")


def make_injector(cfg: OutputConfig):
    mode = cfg.mode
    if mode == "auto":
        mode = "tmux" if cfg.tmux_target else "paste"
    if mode == "tmux":
        if not cfg.tmux_target:
            raise InjectError("output.mode = 'tmux' needs output.tmux_target")
        return TmuxInjector(cfg.tmux_target)
    return PasteInjector(cfg)
