"""Low-latency polyphonic audio mixer built on sounddevice."""

from __future__ import annotations

import sys
import threading

import numpy as np
import sounddevice as sd

MAX_VOICES = 48


def _pick_output() -> tuple[int | None, int]:
    """Prefer a low-latency host API (WASAPI on Windows) when available."""
    device, sr = None, 48000
    try:
        if sys.platform == "win32":
            for i, api in enumerate(sd.query_hostapis()):
                if "WASAPI" in api["name"] and api["default_output_device"] >= 0:
                    device = api["default_output_device"]
                    break
        info = sd.query_devices(device, "output")
        sr = int(info["default_samplerate"]) or 48000
    except Exception:
        device = None
    return device, sr


class _Voice:
    __slots__ = ("data", "pos")

    def __init__(self, data: np.ndarray):
        self.data = data
        self.pos = 0


class AudioEngine:
    def __init__(self):
        self.device, self.samplerate = _pick_output()
        self.master = 0.7
        self._voices: list[_Voice] = []
        self._lock = threading.Lock()
        self.stream = self._open_stream()

    def _open_stream(self) -> sd.OutputStream:
        try:
            s = sd.OutputStream(samplerate=self.samplerate, channels=2, dtype="float32",
                                latency="low", device=self.device, callback=self._callback)
        except Exception:
            # fall back to whatever the system default is
            self.device = None
            self.samplerate = int(sd.query_devices(None, "output")["default_samplerate"])
            s = sd.OutputStream(samplerate=self.samplerate, channels=2, dtype="float32",
                                latency="low", callback=self._callback)
        s.start()
        return s

    def play(self, mono: np.ndarray, gain: float = 1.0, pan: float = 0.0,
             pitch: float = 1.0) -> None:
        """Queue a sound. pan: -1 (left) .. 1 (right). pitch: playback-rate ratio."""
        if pitch != 1.0 and len(mono) > 1:
            new_len = max(1, int(len(mono) / pitch))
            mono = np.interp(np.arange(new_len) * pitch, np.arange(len(mono)), mono)
        angle = (np.clip(pan, -1, 1) + 1) * np.pi / 4
        stereo = np.empty((len(mono), 2), dtype=np.float32)
        stereo[:, 0] = mono * (gain * np.cos(angle))
        stereo[:, 1] = mono * (gain * np.sin(angle))
        with self._lock:
            if len(self._voices) >= MAX_VOICES:
                self._voices.pop(0)
            self._voices.append(_Voice(stereo))

    def _callback(self, outdata, frames, _time, _status):
        mix = np.zeros((frames, 2), dtype=np.float32)
        with self._lock:
            alive = []
            for v in self._voices:
                chunk = v.data[v.pos:v.pos + frames]
                mix[:len(chunk)] += chunk
                v.pos += frames
                if v.pos < len(v.data):
                    alive.append(v)
            self._voices = alive
        mix *= self.master
        np.tanh(mix, out=mix)  # gentle limiter so fast typing never clips harshly
        outdata[:] = mix

    def close(self):
        try:
            self.stream.stop()
            self.stream.close()
        except Exception:
            pass
