"""Load, import and export sound packs made of real recordings.

Two kinds of pack are understood.

1. Clacky packs (every part optional except at least one audio file):

    my-pack/
      pack.json          {"name": "My Pack"}          (optional)
      key/               normal keys
        down1.wav        any file NOT starting with "up" = key press
        up1.wav          files starting with "up" = key release
      space/  enter/  backspace/  mod/       (each falls back to key/)

   A flat folder of audio files (no sub-folders) also works.

2. Mechvibes packs: a folder (or .zip) with a config.json. These are made by
   the Mechvibes community from recordings of real keyboards, and many give
   every key its own sound. Both layouts are supported:

   * "single": one audio file, and "defines" maps key codes to
     [start_ms, duration_ms] slices of it.
   * "multi": "defines" maps key codes to file names. "<code>-up" entries are
     release sounds, and names like "click{1-5}.ogg" mean any of 5 files.

WAV is read with the standard library. OGG, MP3 and FLAC need the soundfile
package (pip install soundfile).
"""

from __future__ import annotations

import json
import re
import shutil
import wave
import zipfile
from pathlib import Path

import numpy as np

from .synth import CATEGORIES

AUDIO_EXT = {".wav", ".ogg", ".mp3", ".flac"}
MAX_ZIP_BYTES = 300 * 1024 * 1024

# Mechvibes key codes (PS/2 set-1 scan codes) -> Clacky's physical key names
_MV_CODES: dict[int, str] = {1: "esc", 14: "backspace", 15: "tab", 28: "enter", 29: "ctrl",
                             42: "shift", 54: "shift_r", 56: "alt", 57: "space",
                             58: "caps_lock", 87: "f11", 88: "f12", 3613: "ctrl_r",
                             3640: "alt_r", 3675: "cmd", 3676: "cmd_r", 3677: "menu"}
for _i, _c in enumerate("1234567890-="):
    _MV_CODES[2 + _i] = _c
for _start, _row in ((16, "qwertyuiop[]"), (30, "asdfghjkl;'`"), (44, "zxcvbnm,./")):
    for _i, _c in enumerate(_row):
        _MV_CODES[_start + _i] = _c
_MV_CODES[43] = "\\"
for _i in range(10):
    _MV_CODES[59 + _i] = f"f{_i + 1}"
for _codes, _name in (((3666, 61010), "insert"), ((3667, 61011), "delete"),
                      ((3655, 60999), "home"), ((3663, 61007), "end"),
                      ((3657, 61001), "page_up"), ((3665, 61009), "page_down"),
                      ((57416, 61000), "up"), ((57419, 61003), "left"),
                      ((57421, 61005), "right"), ((57424, 61008), "down")):
    for _c in _codes:
        _MV_CODES[_c] = _name

_MODS = {"shift", "shift_r", "ctrl", "ctrl_r", "alt", "alt_r", "cmd", "cmd_r",
         "caps_lock", "tab", "esc", "menu"}


# ---------------------------------------------------------------- audio files

def _resample(a: np.ndarray, sr: int, target_sr: int) -> np.ndarray:
    if sr != target_sr and len(a) > 1:
        new_len = max(1, int(len(a) * target_sr / sr))
        a = np.interp(np.linspace(0, len(a) - 1, new_len), np.arange(len(a)), a)
    return a.astype(np.float32)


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
    return _resample(a.reshape(-1, ch).mean(axis=1), sr, target_sr)


def read_audio(path: Path, target_sr: int) -> np.ndarray:
    """Read WAV, OGG, MP3 or FLAC to mono float32 at target_sr."""
    path = Path(path)
    if path.suffix.lower() == ".wav":
        try:
            return read_wav(path, target_sr)
        except Exception:
            pass  # e.g. float WAV: let soundfile have a go
    try:
        import soundfile as sf
    except ImportError as e:
        raise ValueError(f"{path.name}: install the 'soundfile' package to read "
                         f"{path.suffix} files") from e
    a, sr = sf.read(str(path), dtype="float32", always_2d=True)
    return _resample(a.mean(axis=1), sr, target_sr)


def write_wav(path: Path, data: np.ndarray, sr: int) -> None:
    pcm = (np.clip(data, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def _tidy(a: np.ndarray, sr: int) -> np.ndarray:
    """Trim leading silence and fade the edges so slices never pop."""
    if len(a) == 0:
        return a
    thr = np.abs(a).max() * 0.02
    start = max(0, int(np.argmax(np.abs(a) > thr)) - int(sr * 0.001))
    a = a[start:].copy()
    f = min(len(a) // 4, int(sr * 0.004))
    if f > 0:
        a[-f:] *= np.linspace(1, 0, f, dtype=np.float32)
    return a


def derive_up(down: np.ndarray, sr: int) -> np.ndarray:
    """Make a release sound from a press when a pack has none: real key-ups are
    shorter, quieter and higher (the stem snaps back against the housing top)."""
    a = down[: int(sr * 0.07)].astype(np.float32)
    k = np.hanning(9)[1:-1]
    a = a - np.convolve(a, k / k.sum(), mode="same") * 0.6  # thinner
    pitch = 1.18
    a = np.interp(np.arange(int(len(a) / pitch)) * pitch, np.arange(len(a)), a)
    f = min(len(a) // 3, int(sr * 0.02))
    if f > 0:
        a[-f:] *= np.linspace(1, 0, f)
    return (a * 0.35).astype(np.float32)


# ---------------------------------------------------------------- pack folders

def _mv_config(folder: Path) -> dict | None:
    cfg = folder / "config.json"
    if not cfg.is_file():
        return None
    try:
        d = json.loads(cfg.read_text(encoding="utf-8-sig"))
    except Exception:
        return None
    return d if isinstance(d, dict) and "defines" in d else None


def pack_root(folder: Path) -> Path:
    """The folder that actually holds the pack (zips often add one extra level)."""
    folder = Path(folder)
    if _mv_config(folder) or any(f.suffix.lower() in AUDIO_EXT for f in folder.glob("*")) \
            or (folder / "key").is_dir():
        return folder
    subs = [p for p in folder.iterdir() if p.is_dir()] if folder.is_dir() else []
    if len(subs) == 1:
        return pack_root(subs[0])
    return folder


def pack_name(folder: Path) -> str:
    folder = pack_root(folder)
    for fn in ("pack.json", "config.json"):
        try:
            name = json.loads((folder / fn).read_text(encoding="utf-8-sig"))["name"]
            if name:
                return str(name)
        except Exception:
            pass
    return folder.name


def _load_dir(d: Path, sr: int) -> dict:
    res = {"down": [], "up": []}
    for f in sorted(d.iterdir()):
        if f.suffix.lower() not in AUDIO_EXT:
            continue
        try:
            snd = _tidy(read_audio(f, sr), sr)
        except Exception as e:  # skip unreadable files, keep going
            print(f"[clacky] skipping {f}: {e}")
            continue
        res["up" if f.stem.lower().startswith("up") else "down"].append(snd)
    return res


def _normalise(bank: dict) -> dict:
    """Bring recordings to the same loudness as the built-in sounds."""
    arrays = [a for c in CATEGORIES for d in ("down", "up") for a in bank[c][d]]
    arrays += [a for k in bank.get("keys", {}).values() for d in ("down", "up") for a in k[d]]
    arrays = list({id(a): a for a in arrays}.values())  # shared samples: scale once
    peak = max((float(np.abs(a).max()) for a in arrays if len(a)), default=0.0)
    if peak > 1e-6:
        g = np.float32(0.8 / peak)
        for a in arrays:
            a *= g
    return bank


def _fill_ups(bank: dict, sr: int) -> None:
    groups = [bank[c] for c in CATEGORIES] + list(bank.get("keys", {}).values())
    if any(g["up"] for g in groups):
        return
    cache: dict[int, np.ndarray] = {}
    for g in groups:
        for a in g["down"]:
            if id(a) not in cache:
                cache[id(a)] = derive_up(a, sr)
        g["up"] = [cache[id(a)] for a in g["down"]]


def _load_clacky(folder: Path, sr: int) -> dict:
    bank = {}
    base = _load_dir(folder / "key", sr) if (folder / "key").is_dir() else _load_dir(folder, sr)
    if not base["down"]:
        raise ValueError(f"No key-press sounds found in {folder}")
    for cat in CATEGORIES:
        sub = folder / cat
        b = _load_dir(sub, sr) if cat != "key" and sub.is_dir() else {"down": [], "up": []}
        bank[cat] = {"down": b["down"] or base["down"], "up": b["up"] or base["up"]}
    return bank


def _expand(name: str) -> list[str]:
    """'click{1-3}.ogg' -> ['click1.ogg', 'click2.ogg', 'click3.ogg']."""
    m = re.search(r"\{(\d+)-(\d+)\}", name)
    if not m:
        return [name]
    a, b = int(m.group(1)), int(m.group(2))
    return [name[:m.start()] + str(i) + name[m.end():] for i in range(a, min(b, a + 200) + 1)]


def _load_mechvibes(folder: Path, cfg: dict, sr: int) -> dict:
    defines = cfg.get("defines") or {}
    kind = str(cfg.get("key_define_type", "single")).lower()
    keys: dict[str, dict] = {}
    files: dict[str, np.ndarray] = {}

    def audio(fname: str) -> np.ndarray | None:
        if fname not in files:
            p = folder / fname
            try:
                files[fname] = _tidy(read_audio(p, sr), sr) if p.is_file() else None
            except Exception as e:
                print(f"[clacky] skipping {p}: {e}")
                files[fname] = None
        return files[fname]

    def add(code_str: str, sounds: list):
        up = code_str.endswith("-up")
        try:
            code = int(code_str[:-3] if up else code_str)
        except ValueError:
            return
        name = _MV_CODES.get(code)
        if name and sounds:
            keys.setdefault(name, {"down": [], "up": []})["up" if up else "down"] += sounds

    if kind == "single":
        p = folder / str(cfg.get("sound", ""))
        whole = read_audio(p, sr) if p.is_file() else None
        if whole is None:
            raise ValueError(f"{folder}: sound file '{cfg.get('sound')}' not found")
        slices: dict[tuple, np.ndarray] = {}
        for code, span in defines.items():
            if not (isinstance(span, (list, tuple)) and len(span) >= 2):
                continue
            start, dur = int(span[0] * sr / 1000), int(span[1] * sr / 1000)
            if dur <= 0:
                continue
            key = (start, dur)
            if key not in slices:
                slices[key] = _tidy(whole[start:start + dur].copy(), sr)
            if len(slices[key]):
                add(str(code), [slices[key]])
    else:
        for code, fname in defines.items():
            if isinstance(fname, str) and fname:
                add(str(code), [a for f in _expand(fname) if (a := audio(f)) is not None])
        # v2 packs: "sound" / "soundup" are the default for keys with no entry
        for field, suffix in (("sound", ""), ("soundup", "-up")):
            fname = cfg.get(field)
            if isinstance(fname, str) and fname:
                sounds = [a for f in _expand(fname) if (a := audio(f)) is not None]
                for code, name in _MV_CODES.items():
                    if name not in keys or not keys[name]["up" if suffix else "down"]:
                        add(f"{code}{suffix}", sounds)

    keys = {k: v for k, v in keys.items() if v["down"]}
    if not keys:
        raise ValueError(f"{folder}: no usable key sounds in config.json")

    def pool(names) -> dict:
        res = {"down": [], "up": []}
        seen: set[int] = set()
        for nm in names:
            for d in ("down", "up"):
                for a in keys.get(nm, {}).get(d, []):
                    if id(a) not in seen:
                        seen.add(id(a))
                        res[d].append(a)
        return res

    normal = pool([k for k in keys if k not in _MODS and k not in
                   ("space", "enter", "backspace", "delete")])
    if not normal["down"]:
        normal = pool(keys)
    bank = {"keys": keys}
    for cat, names in (("key", None), ("space", ["space"]), ("enter", ["enter"]),
                       ("backspace", ["backspace", "delete"]), ("mod", _MODS)):
        p = normal if names is None else pool(names)
        bank[cat] = {"down": p["down"] or normal["down"], "up": p["up"] or normal["up"]}
    return bank


def load_pack(folder: Path, sr: int) -> dict:
    folder = pack_root(Path(folder))
    cfg = _mv_config(folder)
    bank = _load_mechvibes(folder, cfg, sr) if cfg else _load_clacky(folder, sr)
    _fill_ups(bank, sr)
    return _normalise(bank)


# ---------------------------------------------------------------- import/export

def import_zip(zip_path: Path, packs_dir: Path) -> Path:
    """Unpack a downloaded pack .zip into the packs folder and return its folder."""
    zip_path = Path(zip_path)
    with zipfile.ZipFile(zip_path) as z:
        members = [m for m in z.infolist() if not m.is_dir()]
        if sum(m.file_size for m in members) > MAX_ZIP_BYTES:
            raise ValueError("That zip is too big to be a sound pack.")
        dest = packs_dir / (re.sub(r"[^\w\- ]+", "_", zip_path.stem).strip() or "pack")
        n = 2
        base = dest
        while dest.exists():
            dest = base.with_name(f"{base.name} {n}")
            n += 1
        root = dest.resolve()
        for m in members:
            target = (dest / m.filename).resolve()
            if root not in target.parents:  # refuse "../" tricks
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(m) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
    return dest


def export_bank(bank: dict, folder: Path, sr: int, name: str) -> None:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pack.json").write_text(json.dumps({"name": name}, indent=2), encoding="utf-8")
    for cat in CATEGORIES:
        sounds = bank.get(cat)
        if not sounds:
            continue
        d = folder / cat
        d.mkdir(exist_ok=True)
        for i, s in enumerate(sounds["down"], 1):
            write_wav(d / f"down{i}.wav", s, sr)
        for i, s in enumerate(sounds["up"], 1):
            write_wav(d / f"up{i}.wav", s, sr)
