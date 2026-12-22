"""Load and export WAV sound packs.

Pack folder layout (every part is optional except at least one WAV):

    my-pack/
      pack.json          {"name": "My Pack"}          (optional)
      key/               normal keys
        down1.wav        any file NOT starting with "up" = key press
        down2.wav
        up1.wav          files starting with "up" = key release
      space/             spacebar      (falls back to key/)
      enter/             enter         (falls back to key/)
      backspace/         backspace     (falls back to key/)
      mod/               shift/ctrl/…  (falls back to key/)

A flat folder of WAVs (no sub-folders) also works: they're all used as key presses.
"""

from __future__ import annotations

import json
import wave
from pathlib import Path

import numpy as np

from .synth import CATEGORIES


def read_wav(path: Path, target_sr: int) -> np.ndarray:
    """Read a PCM WAV (8/16/24/32-bit) to mono float32 at target_sr."""
    with wave.open(str(path), "rb") as w:
        ch, width, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if width == 1:
        a = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
    elif width == 2:
        a = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
    elif width == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3)
        i = (b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8)
             | (b[:, 2].astype(np.int32) << 16))
        i = np.where(i & 0x800000, i - 0x1000000, i)
        a = i.astype(np.float32) / 8388608
    elif width == 4:
        a = np.frombuffer(raw, "<i4").astype(np.float32) / 2147483648
    else:
        raise ValueError(f"unsupported sample width {width}")
    a = a.reshape(-1, ch).mean(axis=1)
    if sr != target_sr and len(a) > 1:
        new_len = int(len(a) * target_sr / sr)
        a = np.interp(np.linspace(0, len(a) - 1, new_len), np.arange(len(a)), a)
    return a.astype(np.float32)


def write_wav(path: Path, data: np.ndarray, sr: int) -> None:
    pcm = (np.clip(data, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def pack_name(folder: Path) -> str:
    try:
        return json.loads((folder / "pack.json").read_text(encoding="utf-8"))["name"]
    except Exception:
        return folder.name


def _load_dir(d: Path, sr: int) -> dict:
    res = {"down": [], "up": []}
    for f in sorted(d.glob("*.wav")):
        try:
            snd = read_wav(f, sr)
        except Exception as e:  # skip unreadable files, keep going
            print(f"[clacky] skipping {f}: {e}")
            continue
        res["up" if f.stem.lower().startswith("up") else "down"].append(snd)
    return res


def load_pack(folder: Path, sr: int) -> dict:
    folder = Path(folder)
    bank = {}
    base = _load_dir(folder / "key", sr) if (folder / "key").is_dir() else _load_dir(folder, sr)
    if not base["down"]:
        raise ValueError(f"No key-press WAVs found in {folder}")
    for cat in CATEGORIES:
        sub = folder / cat
        b = _load_dir(sub, sr) if cat != "key" and sub.is_dir() else {"down": [], "up": []}
        bank[cat] = {"down": b["down"] or base["down"], "up": b["up"] or base["up"]}
    return bank


def export_bank(bank: dict, folder: Path, sr: int, name: str) -> None:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pack.json").write_text(json.dumps({"name": name}, indent=2), encoding="utf-8")
    for cat, sounds in bank.items():
        d = folder / cat
        d.mkdir(exist_ok=True)
        for i, s in enumerate(sounds["down"], 1):
            write_wav(d / f"down{i}.wav", s, sr)
        for i, s in enumerate(sounds["up"], 1):
            write_wav(d / f"up{i}.wav", s, sr)
