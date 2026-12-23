# ⌨️ Clacky

**Mechanical keyboard sounds for any keyboard.**
Can't afford a $200 custom board? Get the *thock* anyway. Clacky runs in the background and plays a satisfying switch sound every time you press a key, in any app.

![Clacky main window](docs/screenshot.png)

## Features

- **Works everywhere:** listens to your keyboard system-wide, so you get sounds in your browser, editor, Discord, games and so on.
- **9 built-in switch sounds:** Clicky Blue, Tactile Brown, Linear Red, Deep Thock, Creamy Lubed, Poppy Marble, Buckling Spring, Typewriter (with a carriage-return *ding*), and Silent.
- **Switch Designer:** build your own sound with sliders for click, tactile bump, thock depth, brightness, metal ring, spring ping, stabilizer rattle and more, then save it.
- **Real recordings:** import community **Mechvibes** sound packs (`.zip`), recorded from real keyboards, often with a different sound for every key. Or use your own WAV/OGG/MP3/FLAC recordings.
- **Feels real:**
  - spacebar, enter and backspace sound bigger, with stabilizer rattle
  - separate press and release sounds
  - stereo panning: keys on the left sound like they're on the left
  - no two clicks are the same: each press is rendered with its own random "performance" (how hard you hit, off-centre wobble where the keycap lands twice, stem scratch, case boom), 12 variations per key type
  - the same sample is never played twice in a row, and each click gets a random brightness on top
  - every key has its own fixed tone and brightness, like keys sitting in different spots on a real plate
  - typing dynamics: fast bursts are lighter, and the first key after a pause lands harder
  - holding a key doesn't machine-gun clicks (unless you turn that on)
- **Volume, pitch and randomness controls**
- **Smooth, modern UI:** rounded dark theme, a light that glows on every keystroke, and sounds load in the background so the window never freezes
- **Global mute hotkey:** `Ctrl + Alt + K`
- **Lives in the system tray:** minimize the window and Clacky keeps running as a tray icon. Click the icon to open it again, or right-click it to mute or quit. The icon turns grey while muted. You can turn this off on the Sound tab.
- **No audio files bundled:** every built-in sound is synthesized live with code, so the sounds are 100% original and free to use.

## Download (Windows)

Grab **`Clacky.exe`** from the [latest release](https://github.com/achao12311-droid/clacky/releases/latest) and double-click it. You don't need to install Python. Windows SmartScreen may warn about an unsigned app: click **More info → Run anyway**.

## Install from source

You need **Python 3.10+**.

```bash
git clone https://github.com/achao12311-droid/clacky.git
cd clacky
pip install -r requirements.txt
python -m clacky
```

On Windows you can also just double-click **`run.bat`**. It installs the requirements the first time and then starts the app.

Or install it as a command:

```bash
pip install .
clacky
```

### Platform notes

| OS | Notes |
|---|---|
| **Windows** | Works out of the box. To get sounds while typing in apps that run as Administrator, run Clacky as Administrator too. |
| **macOS** | Give your terminal (or Python) permission under **System Settings → Privacy & Security → Accessibility** *and* **Input Monitoring**, then restart it. |
| **Linux** | Needs an **X11** session (global key listening doesn't work on Wayland). You may also need PortAudio: `sudo apt install libportaudio2`. |

## Using it

1. Pick a sound from **Sound profile** and hit **▶ Preview**.
2. Type anywhere. That's it.
3. Tweak **Volume**, **Pitch** and the **randomness** sliders (pitch, loudness, tone) to taste.
4. Press **Ctrl + Alt + K** (or the ON/OFF button) to mute or unmute without opening the window.
5. Minimize the window to tuck Clacky into the system tray. It keeps clacking in the background.

### Design your own switch

Open the **Switch Designer** tab, choose a starting sound, and drag the sliders. Each time you let go of a slider you hear the result. Hit **🎲 Randomize** for happy accidents. Give it a name and click **Save & use**.

![Switch designer](docs/designer.png)

| Slider | What it does |
|---|---|
| Click | Sharp click jacket snap, like blue switches |
| Click pitch | How high the click sounds |
| Tactile bump | Soft tick before bottom-out, like brown switches |
| Thock amount / pitch / length | The deep "bottom-out" sound. Lower pitch and longer length give more thock |
| Brightness | Muffled (lubed, foam-filled) ↔ crisp (bare plastic) |
| Plastic clack | Keycap-on-plate contact noise |
| Metal ring | Metallic ring, like a typewriter |
| Spring ping | Spring "ping", like vintage buckling-spring boards |
| Stabilizer rattle | Rattle on space, enter, backspace and shift |
| Release volume | How loud keys are when they come back up |
| Room / desk echo | A small amount of desk/room reverb |

### Real recordings (sound packs)

Synthesized sounds are nice, but nothing beats a recording of a real board. Open the **Sound Packs** tab.

#### Mechvibes packs

[Mechvibes](https://github.com/hainguyents13/mechvibes) is a popular open-source app, and its community has recorded hundreds of real keyboards as sound packs. Clacky reads those packs directly. Download a pack `.zip` and click **Import .zip…**. Both pack styles work:

- **single**: one recording, with a slice of it for every key. Each key sounds like *that key* on the real board.
- **multi**: one file per key, including `-up` release sounds and `click{1-5}.ogg`-style random picks.

Packs without release sounds get one made automatically from the press: shorter, quieter and higher, like a real key-up.

#### Where to find real keyboard recordings

| Source | What it is | License |
|---|---|---|
| Mechvibes community packs (see the [Mechvibes repo](https://github.com/hainguyents13/mechvibes)) | Hundreds of recorded keyboards and switches, ready to import | Set by each pack's author |
| [OpenGameArt: single key press sounds](https://opengameart.org/content/single-key-press-sounds) | Individual key presses cut from real recordings | CC0 (public domain) |
| [OpenGameArt: Keyboard Typing](https://opengameart.org/content/keyboard-typing) | Separate key press files | CC-BY-SA 4.0 |
| [Freesound: "mechanical keyboard"](https://freesound.org/search/?q=mechanical+keyboard) | Lots of raw typing recordings to cut up | Varies per sound |

Using a pack yourself is fine. If you want to share or redistribute one, check its license first.

#### Make your own pack

A Clacky pack is just a folder of audio files: **WAV**, **OGG**, **MP3** or **FLAC**, any sample rate, mono or stereo:

```
my-pack/
├── pack.json        {"name": "My Pack"}   ← optional display name
├── key/             normal keys
│   ├── down1.wav    any file NOT starting with "up" = key press
│   ├── down2.wav    (add several; one is picked at random each time)
│   └── up1.wav      files starting with "up" = key release
├── space/           optional, falls back to key/
├── enter/           optional
├── backspace/       optional
└── mod/             optional (shift, ctrl, alt, tab, esc…)
```

A flat folder of audio files also works: every file is used as a key press.

Put packs in `~/.clacky/packs/` (the **Open packs folder** button takes you there) or add any folder with **Add folder…**.

**Tip:** pick a built-in sound and click **Export current sound as pack…** to get a ready-made folder with the right layout. Then replace the files with your own.

## Settings file

Settings and your custom switches are saved to `~/.clacky/config.json`.

## How the sounds are made

Each keystroke is synthesized from scratch with NumPy (see [`clacky/synth.py`](clacky/synth.py)):

- a band-passed noise burst and a short ping make the **click**
- a few decaying, slightly inharmonic sine modes make the bottom-out **thock** of the keycap and case
- filtered noise adds **plastic contact**
- optional metal modes, a spring ping and random rattle clicks add the extras
- a tiny convolution reverb adds the **desk**
- everything is soft-saturated with `tanh` for punch

Real typing is never perfectly repeatable, so every rendered stroke also rolls a random *performance*:

- **strike force:** harder presses are louder and brighter, with an earlier bottom-out
- **off-centre presses:** the keycap wobbles and its other side lands a few milliseconds later
- **stem scratch:** a faint rub while the key travels down
- **case boom:** a low resonance under the keycap. The "thock" lives below about 500 Hz and the "clack" above about 2 kHz.

Sounds are pre-rendered as 12 variations per key type when you pick a profile. At play time each one is pitch-shifted, given a random brightness tilt (turning the clack band up or down), panned and mixed in a low-latency audio callback (WASAPI on Windows).

## Project layout

```
clacky/
├── __main__.py   entry point (python -m clacky)
├── gui.py        CustomTkinter window
├── core.py       keyboard listener + playback logic
├── engine.py     low-latency polyphonic mixer (sounddevice)
├── synth.py      sound synthesis + built-in presets
├── keymap.py     key → category / stereo position
├── tray.py       system tray icon + menu (pystray)
├── packs.py      sound packs: Clacky + Mechvibes formats, zip import, export
└── config.py     settings persistence
```

## Contributing

PRs are welcome, especially new presets! A preset is one line in `PRESETS` in `clacky/synth.py`. Find a good sound in the Switch Designer, then copy its values over.

## Privacy

Clacky only uses your keystrokes to decide *which sound to play*. It never records, stores or sends what you type, and it makes no network connections.

## License

[MIT](LICENSE)
