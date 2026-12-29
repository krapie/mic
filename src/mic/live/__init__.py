"""Live text while you speak: runs the on-device macOS speech engine in a small Swift helper.

The helper only gets audio over a pipe. Nothing is written to disk and nothing leaves the Mac.
"""

from __future__ import annotations

import json
import platform
import struct
import subprocess
import sys
import threading
import unicodedata
from collections.abc import Callable
from pathlib import Path

SOURCE = Path(__file__).with_name("mic-live.swift")


class LiveError(RuntimeError):
    pass


def helper_path(state_dir: Path) -> Path:
    return state_dir / "bin" / "mic-live"


def build(state_dir: Path) -> Path:
    """Compile the helper (needs the Xcode Command Line Tools). Raises LiveError."""
    if sys.platform != "darwin" or int(platform.mac_ver()[0].split(".")[0] or 0) < 26:
        raise LiveError("live text needs macOS 26 or later")
    out = helper_path(state_dir)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        new = out.with_suffix(".new")  # the old one may be running
        r = subprocess.run(["swiftc", "-O", "-parse-as-library", str(SOURCE), "-o", str(new)],
                           capture_output=True, text=True)
    except FileNotFoundError:
        raise LiveError("swiftc not found: run `xcode-select --install` first") from None
    if r.returncode != 0:
        raise LiveError(f"building the live helper failed:\n{r.stderr.strip()}")
    new.replace(out)
    return out


def install_model(helper: Path, locale: str) -> str:
    """Ask macOS to download its speech model for this language. Returns the installed locale."""
    r = subprocess.run([str(helper), locale, "--install"], capture_output=True, text=True)
    reply = json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {}
    if "installed" not in reply:
        raise LiveError(reply.get("error") or r.stderr.strip() or "installing the speech model failed")
    return reply["installed"]


class LiveStream:
    """Feeds one utterance at a time to the helper. on_text(id, text) runs on the reader thread."""

    def __init__(self, helper: Path, locale: str, lanes: int, on_text: Callable[[int, str], None],
                 on_failure: Callable[[str], None]):
        if not helper.is_file() or helper.stat().st_mtime < SOURCE.stat().st_mtime:
            raise LiveError("the live helper is missing or outdated: run `mic live-setup`")
        self._on_text = on_text
        self._on_failure = on_failure
        self._closing = False
        self._id = 0  # the helper counts the same way: a new id with the first audio after an end
        self._open = False
        self._proc = subprocess.Popen([str(helper), locale, str(lanes)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        first = self._proc.stdout.readline()
        reply = json.loads(first) if first.strip() else {}
        if not reply.get("ready"):
            self._proc.kill()
            raise LiveError(reply.get("error") or "the live helper did not start")
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        why = "the live helper stopped"
        for line in self._proc.stdout:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if "error" in d:
                why = d["error"]
            elif "text" in d:
                # Composed Hangul: one character is one press of backspace.
                self._on_text(d["id"], unicodedata.normalize("NFC", d["text"]).strip())
        if not self._closing:
            self._on_failure(why)

    def _frame(self, kind: bytes, body: bytes = b"") -> None:
        try:
            self._proc.stdin.write(kind + struct.pack("<I", len(body)) + body)
            self._proc.stdin.flush()
        except (OSError, ValueError):
            pass  # the reader thread reports the end of the helper

    def begin(self, audio: bytes) -> int:
        self._id += 1
        self._open = True
        self._frame(b"A", audio)
        return self._id

    def feed(self, chunk: bytes) -> None:
        if self._open:
            self._frame(b"A", chunk)

    def end(self) -> None:
        if self._open:
            self._open = False
            self._frame(b"E")

    def drop(self) -> None:
        if self._open:
            self._open = False
            self._frame(b"X")

    def close(self) -> None:
        self._closing = True
        try:
            self._proc.stdin.close()
            self._proc.wait(timeout=1)
        except (OSError, subprocess.TimeoutExpired):
            self._proc.kill()
