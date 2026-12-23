"""Settings persisted as JSON in ~/.clacky/config.json."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

APP_DIR = Path.home() / ".clacky"
CONFIG_PATH = APP_DIR / "config.json"
PACKS_DIR = APP_DIR / "packs"


@dataclass
class Settings:
    enabled: bool = True
    profile: str = "Clicky Blue"  # preset name, "custom:<name>" or "pack:<path>"
    volume: float = 0.7  # 0..1
    pitch: float = 0.0  # semitones, -12..12
    pitch_variation: float = 0.35  # 0..1 random pitch spread per keystroke
    volume_variation: float = 0.25  # 0..1 random loudness spread per keystroke
    tone_variation: float = 0.5  # 0..1 random brightness spread per keystroke
    key_release: bool = True  # play a sound when keys come back up
    stereo: bool = True  # pan by key position (left keys left, right keys right)
    repeat: bool = False  # click again while a key is held (auto-repeat)
    minimize_to_tray: bool = True  # minimizing hides the window to the tray icon
    custom_profiles: dict = field(default_factory=dict)  # name -> SwitchProfile dict
    pack_paths: list = field(default_factory=list)  # extra sound-pack folders

    def save(self) -> None:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

    @classmethod
    def load(cls) -> "Settings":
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            names = {f.name for f in fields(cls)}
            return cls(**{k: v for k, v in data.items() if k in names})
        except Exception:
            return cls()
