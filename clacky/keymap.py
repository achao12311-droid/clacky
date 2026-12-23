"""Map keys to a sound category and a left/right position on the keyboard."""

from __future__ import annotations

import zlib

from pynput.keyboard import Key, KeyCode

# x-position (0..1 across a standard QWERTY board) for printable keys
_ROWS = [
    ("`1234567890-=", 0.03),
    ("qwertyuiop[]\\", 0.09),
    ("asdfghjkl;'", 0.11),
    ("zxcvbnm,./", 0.14),
]
_X: dict[str, float] = {}
for row, offset in _ROWS:
    for i, ch in enumerate(row):
        _X[ch] = offset + i * 0.066

# shifted symbols share their base key's position
for a, b in zip('~!@#$%^&*()_+{}|:"<>?', "`1234567890-=[]\\;',./"):
    _X[a] = _X[b]

# Windows virtual-key codes for the OEM punctuation keys
_WIN_OEM = {0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".", 0xBF: "/",
            0xC0: "`", 0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'"}

_SPECIAL_X = {
    "esc": 0.0, "tab": 0.0, "caps_lock": 0.0, "shift": 0.03, "shift_l": 0.03,
    "ctrl": 0.0, "ctrl_l": 0.0, "cmd": 0.1, "cmd_l": 0.1, "alt": 0.16, "alt_l": 0.16,
    "space": 0.42, "alt_r": 0.68, "alt_gr": 0.68, "cmd_r": 0.74, "menu": 0.78,
    "ctrl_r": 0.84, "shift_r": 0.86, "enter": 0.88, "backspace": 0.88,
    "insert": 0.9, "delete": 0.9, "home": 0.93, "end": 0.93, "page_up": 0.96,
    "page_down": 0.96, "up": 0.93, "down": 0.93, "left": 0.9, "right": 0.96,
}
for i in range(1, 13):
    _SPECIAL_X[f"f{i}"] = 0.05 + (i - 1) * 0.07

_MODS = {"shift", "shift_l", "shift_r", "ctrl", "ctrl_l", "ctrl_r", "alt", "alt_l",
         "alt_r", "alt_gr", "cmd", "cmd_l", "cmd_r", "caps_lock", "tab", "esc", "menu"}


def key_id(key) -> str:
    """A stable identity for a physical key (independent of shift state)."""
    if isinstance(key, Key):
        return key.name
    if isinstance(key, KeyCode):
        if key.vk is not None:
            return f"vk{key.vk}"
        if key.char:
            return key.char.lower()
    return str(key)


def _char_of(key) -> str | None:
    if isinstance(key, KeyCode):
        if key.char and key.char.isprintable():
            return key.char.lower()
        vk = key.vk
        if vk is not None:
            if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
                return chr(vk).lower()
            if vk in _WIN_OEM:
                return _WIN_OEM[vk]
    return None


# left/right aliases that pynput reports differently per platform
_CANON = {"shift_l": "shift", "ctrl_l": "ctrl", "alt_l": "alt", "cmd_l": "cmd",
          "alt_gr": "alt_r"}
_UNSHIFT = dict(zip('~!@#$%^&*()_+{}|:"<>?', "`1234567890-=[]\\;',./"))


def phys_name(key) -> str:
    """Name of the physical key, the same on every OS and shift state.

    Printable keys give their unshifted character ("a", "1", ";"); other keys
    give pynput's name with the left side as the default ("shift", "shift_r").
    """
    if isinstance(key, Key):
        return _CANON.get(key.name, key.name)
    ch = _char_of(key)
    if ch is not None:
        return _UNSHIFT.get(ch, ch)
    return key_id(key)


def key_bright(key) -> float:
    """A small fixed brightness offset per key: keys sit in different spots on
    the plate and case, so some always sound a bit sharper than others."""
    h = zlib.crc32(("b" + key_id(key)).encode()) % 1000 / 1000.0
    return (h - 0.5) * 0.5


def category(key) -> str:
    if isinstance(key, Key):
        name = key.name
        if name == "space":
            return "space"
        if name == "enter":
            return "enter"
        if name in ("backspace", "delete"):
            return "backspace"
        if name in _MODS:
            return "mod"
    return "key"


def position(key) -> float:
    """-1 (far left) .. 1 (far right)."""
    x = None
    if isinstance(key, Key):
        x = _SPECIAL_X.get(key.name)
    else:
        ch = _char_of(key)
        if ch is not None:
            x = _X.get(ch)
    if x is None:
        x = 0.5
    return max(-1.0, min(1.0, x * 2 - 1))


def key_tone(key) -> float:
    """A small fixed pitch offset per key, so each key has its own character."""
    h = zlib.crc32(key_id(key).encode()) % 1000 / 1000.0
    return 1.0 + (h - 0.5) * 0.06
