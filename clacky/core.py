"""Ties together the key listener, the sound bank and the audio engine."""

from __future__ import annotations

import random
import threading
import time
import zlib
from pathlib import Path
from typing import Callable

from pynput import keyboard

from . import keymap, packs
from .config import Settings
from .engine import AudioEngine
from .synth import PRESETS, SwitchProfile, build_bank

TOGGLE_HINT = "Ctrl+Alt+K"
_VK_K = 0x4B


class Clacky:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.engine = AudioEngine()
        self.engine.master = settings.volume
        self.bank: dict = {}
        self._down: set[str] = set()
        self._listener: keyboard.Listener | None = None
        self.on_toggle: Callable[[bool], None] | None = None
        self.on_key: Callable[[], None] | None = None  # fired on every audible key press
        self.listener_error: str | None = None
        self._last_pick: dict[tuple, int] = {}  # never play the same sample twice in a row
        self._last_press = 0.0
        self._preset_cache: dict[str, dict] = {}
        self.load_profile(settings.profile)

    # ------------------------------------------------------------ profiles

    def profile_for(self, key: str) -> SwitchProfile | None:
        if key in PRESETS:
            return PRESETS[key]
        if key.startswith("custom:"):
            d = self.settings.custom_profiles.get(key[7:])
            return SwitchProfile.from_dict(d) if d else None
        return None

    def load_profile(self, key: str) -> None:
        sr = self.engine.samplerate
        if key.startswith("pack:"):
            bank = packs.load_pack(Path(key[5:]), sr)
        elif key in PRESETS:
            # built-in sounds never change, so switching back to one is instant
            bank = self._preset_cache.get(key) or build_bank(PRESETS[key], sr)
            self._preset_cache[key] = bank
        else:
            p = self.profile_for(key) or PRESETS["Clicky Blue"]
            bank = build_bank(p, sr)
        self.bank = bank  # atomic swap; the listener thread just reads this
        self.settings.profile = key

    def use_profile_object(self, p: SwitchProfile) -> None:
        """Audition an unsaved profile (used by the switch designer)."""
        self.bank = build_bank(p, self.engine.samplerate)

    # ------------------------------------------------------------ playback

    def _pick(self, sounds: list, slot: tuple, home: str | None) -> "object":
        """Choose a sample: varied, but never the same one twice in a row.

        Each key mostly draws from its own "home" share of the samples, so a key
        keeps a consistent character (like a real board) while never repeating.
        """
        n = len(sounds)
        if n == 1:
            return sounds[0]
        idx = list(range(n))
        if home and n >= 6 and random.random() < 0.7:
            h = zlib.crc32(home.encode()) % 3
            idx = [i for i in idx if i % 3 == h]
        last = self._last_pick.get(slot)
        choices = [i for i in idx if i != last] or [i for i in range(n) if i != last]
        i = random.choice(choices)
        self._last_pick[slot] = i
        return sounds[i]

    def play(self, cat: str = "key", up: bool = False, pan: float = 0.0, tone: float = 1.0,
             key: str | None = None, force: float = 1.0, bright: float = 0.0):
        """Play one stroke. key: physical key name (real recordings can have a
        sample per key). force: how hard it was hit (typing-speed dynamics)."""
        s = self.settings
        d = "up" if up else "down"
        per_key = self.bank.get("keys", {}).get(key, {}).get(d) if key else None
        sounds = per_key or self.bank.get(cat, {}).get(d) or []
        if not sounds:
            return
        snd = self._pick(sounds, (key or cat, d), None if per_key else key)
        pitch = 2 ** (s.pitch / 12) * tone
        pitch *= 1 + random.uniform(-1, 1) * 0.06 * s.pitch_variation
        gain = (1 - random.uniform(0, 1) * 0.5 * s.volume_variation) * force
        bright = bright + (force - 1) * 0.8 + random.uniform(-1, 1) * 0.45 * s.tone_variation
        self.engine.play(snd, gain=gain, pan=pan * 0.6 if s.stereo else 0.0, pitch=pitch,
                         bright=max(-0.9, min(1.2, bright)))

    def _force(self) -> float:
        """Fast typists hit keys lighter; the first key after a pause lands harder."""
        now = time.monotonic()
        dt = now - self._last_press
        self._last_press = now
        if dt < 0.09:
            return random.uniform(0.82, 0.92)
        if dt > 0.8:
            return random.uniform(1.02, 1.1)
        return random.uniform(0.93, 1.02)

    def preview(self, text: str = "clack clack"):
        """Play a little typing burst so the user can hear the current sound."""
        def run():
            for ch in text:
                cat = "space" if ch == " " else "key"
                k = keyboard.Key.space if ch == " " else keyboard.KeyCode.from_char(ch)
                pan, name = keymap.position(k), keymap.phys_name(k)
                self.play(cat, pan=pan, key=name, force=self._force(), bright=keymap.key_bright(k))
                time.sleep(random.uniform(0.06, 0.13))
                if self.settings.key_release:
                    self.play(cat, up=True, pan=pan, key=name)
                time.sleep(random.uniform(0.02, 0.06))
            time.sleep(0.15)
            self.play("enter", key="enter", force=1.05)
            time.sleep(0.12)
            if self.settings.key_release:
                self.play("enter", up=True, key="enter")
        threading.Thread(target=run, daemon=True).start()

    def set_volume(self, v: float):
        self.settings.volume = v
        self.engine.master = v

    # ------------------------------------------------------------ listening

    def start(self):
        try:
            self._listener = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)
            self._listener.daemon = True
            self._listener.start()
        except Exception as e:  # e.g. Wayland, missing macOS permission
            self.listener_error = str(e)

    def stop(self):
        if self._listener:
            self._listener.stop()
        self.engine.close()

    def _is_toggle(self, key) -> bool:
        ctrl = {"ctrl", "ctrl_l", "ctrl_r"} & self._down
        alt = {"alt", "alt_l", "alt_r", "alt_gr"} & self._down
        is_k = isinstance(key, keyboard.KeyCode) and (
            key.vk == _VK_K or (key.char or "").lower() == "k")
        return bool(ctrl and alt and is_k)

    def _on_press(self, key):
        kid = keymap.key_id(key)
        repeat = kid in self._down
        self._down.add(kid)
        if not repeat and self._is_toggle(key):
            self.settings.enabled = not self.settings.enabled
            if self.on_toggle:
                self.on_toggle(self.settings.enabled)
            return
        if not self.settings.enabled or (repeat and not self.settings.repeat):
            return
        self.play(keymap.category(key), pan=keymap.position(key), tone=keymap.key_tone(key),
                  key=keymap.phys_name(key), force=self._force(), bright=keymap.key_bright(key))
        if self.on_key:
            self.on_key()

    def _on_release(self, key):
        kid = keymap.key_id(key)
        was_down = kid in self._down
        self._down.discard(kid)
        if self.settings.enabled and self.settings.key_release and was_down:
            self.play(keymap.category(key), up=True, pan=keymap.position(key),
                      tone=keymap.key_tone(key), key=keymap.phys_name(key),
                      bright=keymap.key_bright(key))
