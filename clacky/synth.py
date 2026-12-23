"""Procedural mechanical-keyboard sound synthesis.

Every sound is generated from scratch with numpy, so the app ships with no
audio files and no licensing worries. A keystroke is modelled as a mix of:

* a click transient (the click jacket / leaf of clicky switches),
* a tactile bump tick,
* the bottom-out "thock": a few decaying resonant modes of the keycap + case,
* filtered noise (plastic-on-plastic contact),
* optional extras: metal ring (typewriter), spring ping (buckling spring),
  stabilizer rattle (big keys).

Real typing never sounds the same twice, so every rendered stroke also rolls a
random "performance": how hard the key was hit (harder = brighter and louder),
whether it was pressed off-centre (the keycap wobbles and lands twice), how
much the stem scratches on the way down, and how much the hollow case booms.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields, replace

import numpy as np

CATEGORIES = ("key", "space", "enter", "backspace", "mod")


@dataclass
class SwitchProfile:
    name: str = "Custom"
    click: float = 0.0  # 0..1  click transient strength
    click_freq: float = 4200.0  # Hz   pitch of the click
    bump: float = 0.0  # 0..1  tactile tick before bottom-out
    body: float = 1.0  # 0..1  amount of bottom-out thock
    body_freq: float = 380.0  # Hz   fundamental of the thock (lower = deeper)
    body_decay: float = 0.035  # s    how long the thock rings
    brightness: float = 0.5  # 0..1  how bright/sharp the contact noise is
    noise: float = 0.6  # 0..1  amount of contact noise
    metallic: float = 0.0  # 0..1  metal ring (typewriter)
    spring: float = 0.0  # 0..1  spring ping (buckling spring)
    rattle: float = 0.15  # 0..1  stabilizer rattle on big keys
    upstroke: float = 0.45  # 0..1  release sound volume relative to press
    room: float = 0.25  # 0..1  small desk/room reverb

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "SwitchProfile":
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in names})


# Built-in switch flavours. Names describe the sound, not any brand.
PRESETS: dict[str, SwitchProfile] = {
    p.name: p
    for p in [
        SwitchProfile("Clicky Blue", click=0.9, click_freq=4600, bump=0.3, body=0.7,
                      body_freq=430, body_decay=0.03, brightness=0.75, noise=0.55,
                      upstroke=0.55, room=0.2),
        SwitchProfile("Tactile Brown", click=0.0, bump=0.55, body=0.9, body_freq=360,
                      body_decay=0.035, brightness=0.5, noise=0.6, upstroke=0.4),
        SwitchProfile("Linear Red", click=0.0, bump=0.0, body=1.0, body_freq=400,
                      body_decay=0.03, brightness=0.55, noise=0.55, upstroke=0.45),
        SwitchProfile("Deep Thock", click=0.0, bump=0.1, body=1.0, body_freq=210,
                      body_decay=0.055, brightness=0.25, noise=0.45, rattle=0.1,
                      upstroke=0.3, room=0.35),
        SwitchProfile("Creamy Lubed", click=0.0, bump=0.0, body=0.9, body_freq=290,
                      body_decay=0.04, brightness=0.15, noise=0.3, rattle=0.0,
                      upstroke=0.25, room=0.3),
        SwitchProfile("Poppy Marble", click=0.15, click_freq=3200, bump=0.2, body=0.85,
                      body_freq=620, body_decay=0.022, brightness=0.85, noise=0.7,
                      upstroke=0.6, room=0.15),
        SwitchProfile("Buckling Spring", click=1.0, click_freq=2600, bump=0.4, body=0.8,
                      body_freq=330, body_decay=0.05, brightness=0.6, noise=0.7,
                      spring=0.8, upstroke=0.7, room=0.35),
        SwitchProfile("Typewriter", click=0.7, click_freq=3000, bump=0.0, body=0.9,
                      body_freq=260, body_decay=0.06, brightness=0.7, noise=0.8,
                      metallic=0.85, rattle=0.3, upstroke=0.35, room=0.45),
        SwitchProfile("Silent", click=0.0, bump=0.0, body=0.6, body_freq=330,
                      body_decay=0.02, brightness=0.05, noise=0.15, rattle=0.0,
                      upstroke=0.1, room=0.1),
    ]
}


# ---------------------------------------------------------------- helpers

def _bandpass(x: np.ndarray, sr: int, lo: float, hi: float) -> np.ndarray:
    """Zero-phase Butterworth-shaped band-pass done in the frequency domain."""
    n = len(x)
    m = 1 << max(0, (n - 1).bit_length())  # power-of-two FFTs are far faster
    spec = np.fft.rfft(x, m)
    f = np.fft.rfftfreq(m, 1.0 / sr)
    f[0] = 1e-6
    gain = 1.0 / np.sqrt(1.0 + (lo / f) ** 4) / np.sqrt(1.0 + (f / hi) ** 4)
    return np.fft.irfft(spec * gain, m)[:n]


def _env(t: np.ndarray, decay: float, attack: float = 0.0008) -> np.ndarray:
    a = np.clip(t / attack, 0.0, 1.0)
    return a * np.exp(-t / max(decay, 1e-4))


def _delayed(sig: np.ndarray, delay_samples: int, n: int) -> np.ndarray:
    out = np.zeros(n)
    if delay_samples < n:
        m = min(len(sig), n - delay_samples)
        out[delay_samples:delay_samples + m] = sig[:m]
    return out


def _modes(t, freqs, amps, decays, rng):
    out = np.zeros_like(t)
    for f, a, d in zip(freqs, amps, decays):
        f *= rng.uniform(0.97, 1.03)
        out += a * np.sin(2 * np.pi * f * t + rng.uniform(0, 2 * np.pi)) * _env(t, d)
    return out


# ---------------------------------------------------------------- synthesis

_CATEGORY_MOD = {
    #            freq  decay  rattle gain
    "key":       (1.00, 1.00, 0.0, 1.00),
    "space":     (0.68, 1.45, 0.6, 1.15),
    "enter":     (0.82, 1.25, 0.35, 1.10),
    "backspace": (0.88, 1.15, 0.3, 1.05),
    "mod":       (0.94, 1.05, 0.15, 0.92),
}


def synth_stroke(p: SwitchProfile, sr: int, category: str = "key",
                 up: bool = False, seed: int | None = None) -> np.ndarray:
    """Render one key press (or release) as a mono float32 array."""
    rng = np.random.default_rng(seed)
    fmul, dmul, rattle_add, gain = _CATEGORY_MOD.get(category, _CATEGORY_MOD["key"])

    # this stroke's "performance": nobody presses a key the same way twice
    strike = rng.uniform(0.72, 1.15)  # how hard the key bottoms out
    bright = float(np.clip(p.brightness * rng.uniform(0.8, 1.2) + (strike - 1) * 0.3, 0, 1))
    off_centre = rng.random() < 0.22  # keycap wobbles and lands twice
    scratch = rng.uniform(0.0, 0.35) * (0.3 + p.noise)  # stem rubbing the housing

    body_freq = p.body_freq * fmul * rng.uniform(0.96, 1.04) * (1 + 0.04 * (strike - 1))
    body_decay = p.body_decay * dmul * rng.uniform(0.85, 1.15)
    if up:
        body_freq *= 1.35
        body_decay *= 0.55

    length = 0.09 + body_decay * 4 + p.metallic * 0.12 + p.spring * 0.12
    if category == "enter" and p.metallic > 0.5 and not up:
        length += 0.6  # room for the carriage-return bell
    n = int(sr * length)
    t = np.arange(n) / sr
    out = np.zeros(n)

    # Clicky switches click *before* bottom-out; offset the impact a little.
    impact = int(sr * (0.004 + 0.008 * p.click + 0.004 * p.bump) * rng.uniform(0.7, 1.3)
                 / strike)
    if up:
        impact = int(sr * rng.uniform(0.001, 0.004))

    # 0. stem scratch while the key travels down (quiet, before bottom-out)
    if scratch > 0.02 and not up and impact > 8:
        travel = np.zeros(n)
        m = impact
        sw = rng.standard_normal(m) * np.sin(np.linspace(0, np.pi, m)) ** 2
        travel[:m] = _bandpass(sw, sr, 1500, 6000)
        out += scratch * 0.18 * travel

    # 1. click transient
    if p.click > 0:
        click_amt = p.click * (0.45 if up else 1.0)
        burst = rng.standard_normal(n) * _env(t, 0.0012, 0.0002)
        burst = _bandpass(burst, sr, p.click_freq * 0.6, p.click_freq * 1.8)
        ping = np.sin(2 * np.pi * p.click_freq * rng.uniform(0.95, 1.05) * t) * _env(t, 0.003, 0.0002)
        out += click_amt * (burst * 2.2 + ping * 0.6)

    # 2. tactile bump tick
    if p.bump > 0 and not up:
        tick = rng.standard_normal(n) * _env(t, 0.0015, 0.0003)
        tick = _bandpass(tick, sr, 900, 3500)
        out += p.bump * 0.5 * tick

    # 3. bottom-out thock (resonant modes)
    if p.body > 0:
        modes = _modes(
            t, [body_freq, body_freq * 2.31, body_freq * 3.89, body_freq * 5.7],
            [1.0, 0.55, 0.28, 0.12],
            [body_decay, body_decay * 0.6, body_decay * 0.35, body_decay * 0.2], rng)
        out += p.body * strike * _delayed(modes, impact, n)
        # the hollow case booms a little under the keycap ("thock" lives below ~500 Hz)
        boom = _modes(t, [body_freq * rng.uniform(0.38, 0.5)], [1.0],
                      [body_decay * rng.uniform(1.2, 1.8)], rng)
        out += p.body * rng.uniform(0.08, 0.22) * strike * _delayed(boom, impact, n)

    # 4. contact noise
    if p.noise > 0:
        lo = 300 + 600 * bright
        hi = 1400 + 9000 * bright ** 1.3
        nz = rng.standard_normal(n) * _env(t, 0.004 + 0.006 * (1 - bright), 0.0003)
        nz = _bandpass(nz, sr, lo, hi)
        out += p.noise * 1.6 * strike * _delayed(nz, impact, n)
        if off_centre and not up:
            # the other side of the keycap lands a few milliseconds later
            second = impact + int(sr * rng.uniform(0.0015, 0.006))
            out += p.noise * rng.uniform(0.35, 0.7) * _delayed(nz, second, n)

    # 5. metal ring (typebars, metal plates)
    if p.metallic > 0:
        ring = _modes(t, [2480, 3710, 5150, 6900], [1.0, 0.7, 0.45, 0.25],
                      [0.09, 0.07, 0.05, 0.035], rng)
        out += p.metallic * (0.25 if up else 0.5) * _delayed(ring, impact, n)
        if category == "enter" and not up and p.metallic > 0.5:
            bell = _modes(t, [2093, 5340, 8250], [1.0, 0.4, 0.15], [0.45, 0.25, 0.12], rng)
            out += 0.55 * _delayed(bell, int(sr * 0.11), n)

    # 6. spring ping
    if p.spring > 0:
        f = rng.uniform(1700, 2300)
        vib = 1 + 0.004 * np.sin(2 * np.pi * 7 * t)
        ping = np.sin(2 * np.pi * f * t * vib) * _env(t, 0.09, 0.001)
        out += p.spring * (0.18 if up else 0.28) * _delayed(ping, impact, n)

    # 7. stabilizer rattle on long keys
    rattle = min(1.0, p.rattle + rattle_add * p.rattle * 2) if category != "key" else 0
    if rattle > 0:
        for _ in range(rng.integers(2, 5)):
            d = impact + int(sr * rng.uniform(0.004, 0.028))
            r = rng.standard_normal(n) * _env(t, 0.0018, 0.0002)
            r = _bandpass(r, sr, 500, 2600)
            out += rattle * rng.uniform(0.15, 0.4) * _delayed(r, d, n)

    # 8. small desk/room reverb
    if p.room > 0:
        ir_n = int(sr * 0.045)
        ir_t = np.arange(ir_n) / sr
        ir = rng.standard_normal(ir_n) * np.exp(-ir_t / 0.012)
        ir = _bandpass(ir, sr, 200, 5000)
        ir /= np.abs(ir).sum() + 1e-9
        m = 1 << (n + ir_n - 1).bit_length()  # FFT convolution: much faster than direct
        wet = np.fft.irfft(np.fft.rfft(out, m) * np.fft.rfft(ir, m), m)[:n] * 6
        out = out + p.room * wet

    # finish: fade out tail, soft-saturate, normalise
    fade = min(n // 4, int(sr * 0.02))
    out[-fade:] *= np.linspace(1, 0, fade)
    peak = np.abs(out).max() + 1e-9
    out = np.tanh(out / peak * 1.4) / np.tanh(1.4)
    level = gain * (p.upstroke if up else 1.0) * (0.8 + 0.2 * strike)
    return (out * 0.8 * level).astype(np.float32)


def build_bank(p: SwitchProfile, sr: int, variants: int = 12, seed: int = 1234) -> dict:
    """Pre-render several variations of each key category.

    Returns {category: {"down": [arrays], "up": [arrays]}}.
    """
    bank: dict = {}
    s = seed
    for cat in CATEGORIES:
        bank[cat] = {"down": [], "up": []}
        for _ in range(variants):
            bank[cat]["down"].append(synth_stroke(p, sr, cat, up=False, seed=s))
            s += 1
            if p.upstroke > 0.01:
                bank[cat]["up"].append(synth_stroke(p, sr, cat, up=True, seed=s))
            s += 1
    return bank


def preset_copy(name: str) -> SwitchProfile:
    return replace(PRESETS[name])
