"""Is Claude itself listening (a voice call or its dictation button)? Asks macOS which processes record.

Needs no permission and hears nothing: CoreAudio only says which process has an input running.
"""

from __future__ import annotations

import ctypes
import os
import sys

# Claude Code in VS Code records in the editor's extension host; the terminal and desktop apps in "claude".
_APPS = ("code helper", "cursor helper", "claude")


def is_claude(path: str) -> bool:
    return os.path.basename(path).lower().startswith(_APPS)


class _Address(ctypes.Structure):
    _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]


def _code(text: str) -> int:
    return int.from_bytes(text.encode(), "big")


class MicUse:
    """Raises OSError where CoreAudio is missing."""

    def __init__(self):
        if sys.platform != "darwin":
            raise OSError("macOS only")
        self._audio = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
        self._proc = ctypes.CDLL("/usr/lib/libproc.dylib")

    def _get(self, obj: int, selector: str, kind) -> list[int]:
        address = _Address(_code(selector), _code("glob"), 0)
        size = ctypes.c_uint32(0)
        if self._audio.AudioObjectGetPropertyDataSize(obj, ctypes.byref(address), 0, None, ctypes.byref(size)):
            return []
        data = (kind * (size.value // ctypes.sizeof(kind)))()
        if self._audio.AudioObjectGetPropertyData(obj, ctypes.byref(address), 0, None, ctypes.byref(size), data):
            return []
        return list(data)

    def recording(self) -> list[str]:
        """Programs with an input running, without this one."""
        paths = []
        for obj in self._get(1, "prs#", ctypes.c_uint32):  # 1: the system object
            if not any(self._get(obj, "piri", ctypes.c_uint32)):
                continue
            for pid in self._get(obj, "ppid", ctypes.c_int32):
                buf = ctypes.create_string_buffer(4096)
                if pid != os.getpid() and self._proc.proc_pidpath(pid, buf, len(buf)) > 0:
                    paths.append(buf.value.decode(errors="replace"))
        return paths

    def claude_listens(self) -> bool:
        return any(is_claude(p) for p in self.recording())
