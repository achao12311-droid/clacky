"""Settings window, built with CustomTkinter for smooth, rounded widgets."""

from __future__ import annotations

import os
import queue
import random
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from . import packs
from .config import APP_DIR, PACKS_DIR, Settings
from .core import TOGGLE_HINT, Clacky
from .synth import PRESETS, SwitchProfile
from .tray import Tray, make_icon

BG = "#16171b"
CARD = "#212228"
CARD_HI = "#2b2c34"
FG = "#ececf1"
MUTED = "#9093a3"
ACCENT = "#ffb347"
ACCENT_HI = "#ffc977"
ACCENT_DIM = "#3a3226"

# (field, label, min, max, format)
DESIGNER_FIELDS = [
    ("click", "Click", 0, 1, "{:.0%}"),
    ("click_freq", "Click pitch (Hz)", 1500, 7000, "{:.0f}"),
    ("bump", "Tactile bump", 0, 1, "{:.0%}"),
    ("body", "Thock amount", 0, 1, "{:.0%}"),
    ("body_freq", "Thock pitch (Hz), lower = deeper", 120, 900, "{:.0f}"),
    ("body_decay", "Thock length (s)", 0.01, 0.1, "{:.3f}"),
    ("brightness", "Brightness", 0, 1, "{:.0%}"),
    ("noise", "Plastic clack", 0, 1, "{:.0%}"),
    ("metallic", "Metal ring", 0, 1, "{:.0%}"),
    ("spring", "Spring ping", 0, 1, "{:.0%}"),
    ("rattle", "Stabilizer rattle", 0, 1, "{:.0%}"),
    ("upstroke", "Release volume", 0, 1, "{:.0%}"),
    ("room", "Room / desk echo", 0, 1, "{:.0%}"),
]


def open_folder(path: Path):
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def _mix(c1: str, c2: str, t: float) -> str:
    """Blend two #rrggbb colours (t=0 -> c1, t=1 -> c2)."""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def _font(size=13, weight="normal"):
    return ctk.CTkFont(family="Segoe UI", size=size, weight=weight)


class App:
    def __init__(self):
        self.settings = Settings.load()
        ctk.set_appearance_mode("dark")
        self.root = ctk.CTk(fg_color=BG)
        self.root.title("Clacky: mechanical keyboard sounds")
        self.root.geometry("580x760")
        self.root.minsize(520, 640)
        self.root.attributes("-alpha", 0.0)  # faded in once built
        self._events: queue.Queue = queue.Queue()
        self._save_job = None
        self._glow = 0.0
        self._glow_job = None
        self._loading = 0
        self._closing = False

        try:
            self.clacky = Clacky(self.settings)
        except Exception as e:
            messagebox.showerror("Clacky", f"Could not open an audio device:\n{e}")
            raise SystemExit(1)
        self.clacky.on_toggle = lambda on: self._events.put(("toggle", on))
        self.clacky.on_key = lambda: self._events.put(("key", None))
        self.clacky.start()

        self._set_window_icon()
        self.tray = self._start_tray()
        self._build()
        self._refresh_profiles()
        self._update_toggle()
        if self.clacky.listener_error:
            self._status(f"Keyboard listener failed: {self.clacky.listener_error}")
        self.root.protocol("WM_DELETE_WINDOW", self._quit)
        self.root.bind("<Unmap>", self._on_unmap, add="+")
        self.root.after(30, self._poll)
        self.root.after(60, self._fade_in)

    # ------------------------------------------------------------ building blocks

    def _card(self, parent, **kw):
        f = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=14)
        f.pack(fill="x", pady=(0, 10), **kw)
        return f

    def _button(self, parent, text, command, primary=False, **kw):
        return ctk.CTkButton(
            parent, text=text, command=command, corner_radius=10, height=34,
            font=_font(13, "bold" if primary else "normal"),
            fg_color=ACCENT if primary else CARD_HI,
            hover_color=ACCENT_HI if primary else "#363743",
            text_color=BG if primary else FG, **kw)

    def _slider(self, parent, label, value, lo, hi, fmt, on_change=None, on_release=None):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(6, 0))
        top = ctk.CTkFrame(row, fg_color="transparent")
        top.pack(fill="x")
        ctk.CTkLabel(top, text=label, font=_font(13), text_color=FG).pack(side="left")
        val = ctk.CTkLabel(top, text="", font=_font(12), text_color=MUTED)
        val.pack(side="right")
        var = tk.DoubleVar(value=value)
        # the label follows the variable, so it also updates when code sets it
        var.trace_add("write", lambda *_: val.configure(text=fmt.format(var.get())))

        def changed(v):
            if on_change:
                on_change(float(v))

        s = ctk.CTkSlider(row, from_=lo, to=hi, variable=var, command=changed, height=18,
                          progress_color=ACCENT, button_color=ACCENT,
                          button_hover_color=ACCENT_HI, fg_color=CARD_HI)
        s.pack(fill="x", pady=(4, 0))
        if on_release:
            s.bind("<ButtonRelease-1>", lambda _e: on_release())
        val.configure(text=fmt.format(value))
        return var

    def _switch(self, parent, text, value, command):
        var = tk.BooleanVar(value=value)
        sw = ctk.CTkSwitch(parent, text=text, variable=var, font=_font(13),
                           progress_color=ACCENT, button_color=FG,
                           button_hover_color="#ffffff", fg_color=CARD_HI,
                           command=lambda: command(var.get()))
        return sw, var

    # ------------------------------------------------------------ layout

    def _build(self):
        head = ctk.CTkFrame(self.root, fg_color="transparent")
        head.pack(fill="x", padx=20, pady=(18, 6))

        title = ctk.CTkFrame(head, fg_color="transparent")
        title.pack(side="left")
        row = ctk.CTkFrame(title, fg_color="transparent")
        row.pack(anchor="w")
        ctk.CTkLabel(row, text="Clacky", font=_font(28, "bold"),
                     text_color=ACCENT).pack(side="left")
        # a little light that glows on every keystroke
        self.dot = ctk.CTkFrame(row, width=12, height=12, corner_radius=6, fg_color=CARD_HI)
        self.dot.pack(side="left", padx=(10, 0), pady=(6, 0))
        ctk.CTkLabel(title, text="mechanical keyboard sounds for any keyboard",
                     font=_font(12), text_color=MUTED).pack(anchor="w")

        right = ctk.CTkFrame(head, fg_color="transparent")
        right.pack(side="right")
        self.on_var = tk.BooleanVar(value=self.settings.enabled)
        self.on_switch = ctk.CTkSwitch(
            right, text="Sound on", variable=self.on_var, command=self._toggle,
            font=_font(14, "bold"), switch_width=52, switch_height=26,
            progress_color=ACCENT, button_color=FG, button_hover_color="#ffffff",
            fg_color=CARD_HI)
        self.on_switch.pack(anchor="e")
        ctk.CTkLabel(right, text=f"{TOGGLE_HINT} toggles anywhere", font=_font(11),
                     text_color=MUTED).pack(anchor="e", pady=(2, 0))

        # packed before the tabs so it always keeps its place at the bottom
        self.status_var = tk.StringVar(value="Listening to your keyboard. Type anywhere!")
        ctk.CTkLabel(self.root, textvariable=self.status_var, font=_font(12),
                     text_color=MUTED, anchor="w").pack(side="bottom", fill="x", padx=22,
                                                        pady=(0, 12))

        tabs = ctk.CTkTabview(
            self.root, fg_color="transparent", corner_radius=14,
            segmented_button_fg_color=CARD, segmented_button_selected_color="#4a3a22",
            segmented_button_selected_hover_color="#584529",
            segmented_button_unselected_color=CARD,
            segmented_button_unselected_hover_color=CARD_HI,
            text_color=FG, anchor="w")
        tabs.pack(fill="both", expand=True, padx=14, pady=(0, 0))
        tabs._segmented_button.configure(font=_font(13, "bold"), height=34, corner_radius=10)
        self._sound_tab(tabs.add("Sound"))
        self._designer_tab(tabs.add("Switch Designer"))
        self._packs_tab(tabs.add("Sound Packs"))
        self.tabs = tabs


    def _sound_tab(self, tab):
        s = self.settings
        c = self._card(tab)
        ctk.CTkLabel(c, text="Sound profile", font=_font(13, "bold"),
                     text_color=FG).pack(anchor="w", padx=16, pady=(12, 6))
        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(0, 14))
        self.profile_var = tk.StringVar()
        self.profile_menu = ctk.CTkOptionMenu(
            row, variable=self.profile_var, values=["…"], command=lambda _v: self._choose_profile(),
            height=36, corner_radius=10, font=_font(13), dropdown_font=_font(13),
            fg_color=CARD_HI, button_color=CARD_HI, button_hover_color="#363743",
            dropdown_fg_color=CARD, dropdown_hover_color=CARD_HI, text_color=FG,
            dynamic_resizing=False)
        self.profile_menu.pack(side="left", fill="x", expand=True)
        self._button(row, "▶  Preview", lambda: self.clacky.preview(), primary=True,
                     width=110).pack(side="left", padx=(10, 0))

        c = self._card(tab)
        self._slider(c, "Volume", s.volume, 0, 1, "{:.0%}",
                     lambda v: (self.clacky.set_volume(v), self._save_soon()))
        self._slider(c, "Pitch (semitones)", s.pitch, -12, 12, "{:+.1f}",
                     lambda v: (setattr(s, "pitch", v), self._save_soon()))
        self._slider(c, "Pitch randomness", s.pitch_variation, 0, 1, "{:.0%}",
                     lambda v: (setattr(s, "pitch_variation", v), self._save_soon()))
        self._slider(c, "Loudness randomness", s.volume_variation, 0, 1, "{:.0%}",
                     lambda v: (setattr(s, "volume_variation", v), self._save_soon()))
        self._slider(c, "Tone randomness (each click a bit brighter or duller)",
                     s.tone_variation, 0, 1, "{:.0%}",
                     lambda v: (setattr(s, "tone_variation", v), self._save_soon()))
        c.winfo_children()[0].pack_configure(pady=(10, 0))
        c.winfo_children()[-1].pack_configure(pady=(6, 14))

        c = self._card(tab)
        for attr, text in [("key_release", "Play key-release sounds"),
                           ("stereo", "Stereo: sound comes from where the key is"),
                           ("repeat", "Keep clicking while a key is held down"),
                           ("minimize_to_tray", "Minimize to the system tray")]:
            sw, _ = self._switch(c, text, getattr(s, attr),
                                 lambda v, a=attr: (setattr(s, a, v), self._save_soon()))
            sw.pack(anchor="w", padx=16, pady=4)
        c.winfo_children()[0].pack_configure(pady=(12, 4))
        c.winfo_children()[-1].pack_configure(pady=(4, 12))


    def _designer_tab(self, tab):
        ctk.CTkLabel(tab, text="Build your own switch. Let go of a slider to hear it.",
                     font=_font(12), text_color=MUTED).pack(anchor="w", padx=4, pady=(0, 6))

        top = self._card(tab)
        row = ctk.CTkFrame(top, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=12)
        ctk.CTkLabel(row, text="Start from", font=_font(13)).pack(side="left", padx=(4, 8))
        self.base_var = tk.StringVar(value=next(iter(PRESETS)))
        self.base_menu = ctk.CTkOptionMenu(
            row, variable=self.base_var, values=list(PRESETS), width=170, height=34,
            corner_radius=10, font=_font(13), dropdown_font=_font(13), fg_color=CARD_HI,
            button_color=CARD_HI, button_hover_color="#363743", dropdown_fg_color=CARD,
            dropdown_hover_color=CARD_HI, text_color=FG, dynamic_resizing=False)
        self.base_menu.pack(side="left")
        self._button(row, "Load", self._designer_load, width=70).pack(side="left", padx=8)
        self._button(row, "🎲 Randomize", self._designer_random, width=110).pack(side="left")

        bottom = ctk.CTkFrame(tab, fg_color="transparent")
        bottom.pack(side="bottom", fill="x", pady=(10, 0))
        self.dname = tk.StringVar(value="My Switch")
        ctk.CTkEntry(bottom, textvariable=self.dname, height=34, corner_radius=10, width=180,
                     fg_color=CARD, border_color=CARD_HI, font=_font(13),
                     placeholder_text="Name your switch").pack(side="left")
        self._button(bottom, "Save & use", self._designer_save, primary=True,
                     width=110).pack(side="left", padx=8)
        self._button(bottom, "Delete", self._designer_delete, width=80).pack(side="left")

        scroll = ctk.CTkScrollableFrame(tab, fg_color=CARD, corner_radius=14,
                                        scrollbar_button_color=CARD_HI,
                                        scrollbar_button_hover_color="#3c3d48")
        scroll.pack(fill="both", expand=True)
        self.dvars: dict[str, tk.DoubleVar] = {}
        start = PRESETS[self.base_var.get()]
        for name, label, lo, hi, fmt in DESIGNER_FIELDS:
            self.dvars[name] = self._slider(scroll, label, getattr(start, name), lo, hi, fmt,
                                            on_release=self._designer_audition)
        scroll.winfo_children()[-1].pack_configure(pady=(8, 14))

    def _packs_tab(self, tab):
        c = self._card(tab)
        info = ctk.CTkLabel(c, justify="left", anchor="w", font=_font(12), text_color=MUTED,
                            wraplength=460, text=(
            "Use real recordings! Mechvibes sound packs (recorded by the community "
            "from real keyboards, often one sound per key) work as they are: "
            "import the downloaded .zip.\n\n"
            "Or make your own: a folder of WAV/OGG/MP3/FLAC files. Put press sounds "
            "in key/ (and optionally space/, enter/, backspace/, mod/). Files starting "
            "with \"up\" are key-release sounds. Export a built-in sound to get a template."))
        info.pack(fill="x", padx=16, pady=14)
        # CTk scales wraplength by the DPI factor, so undo that for the real pixel width
        c.bind("<Configure>", lambda e: info.configure(wraplength=max(
            200, (e.width - 40) / ctk.ScalingTracker.get_widget_scaling(c))))

        btns2 = ctk.CTkFrame(tab, fg_color="transparent")
        btns2.pack(side="bottom", fill="x", pady=(8, 0))
        self._button(btns2, "Export current sound as pack…", self._pack_export).pack(side="left")
        self._button(btns2, "Open packs folder",
                     lambda: open_folder(PACKS_DIR)).pack(side="left", padx=8)
        btns = ctk.CTkFrame(tab, fg_color="transparent")
        btns.pack(side="bottom", fill="x", pady=(10, 0))
        self._button(btns, "Use selected", self._pack_use, primary=True).pack(side="left")
        self._button(btns, "Import .zip…", self._pack_import).pack(side="left", padx=(8, 0))
        self._button(btns, "Add folder…", self._pack_add).pack(side="left", padx=8)
        self._button(btns, "Remove", self._pack_remove).pack(side="left")

        self.pack_frame = ctk.CTkScrollableFrame(tab, fg_color=CARD, corner_radius=14,
                                                 scrollbar_button_color=CARD_HI)
        self.pack_frame.pack(fill="both", expand=True)
        self._pack_sel: int | None = None
        self._pack_rows: list[ctk.CTkButton] = []

    # ------------------------------------------------------------ profiles

    def _pack_folders(self) -> list[Path]:
        found = []
        if PACKS_DIR.is_dir():
            found += sorted(p for p in PACKS_DIR.iterdir() if p.is_dir())
        for p in self.settings.pack_paths:
            p = Path(p)
            if p.is_dir() and p not in found:
                found.append(p)
        return found

    def _refresh_profiles(self):
        self._profile_keys: dict[str, str] = {name: name for name in PRESETS}
        for name in self.settings.custom_profiles:
            self._profile_keys[f"★ {name}"] = f"custom:{name}"
        self._pack_paths = self._pack_folders()
        for p in self._pack_paths:
            self._profile_keys[f"♪ {packs.pack_name(p)}"] = f"pack:{p}"
        labels = list(self._profile_keys)
        self.profile_menu.configure(values=labels)
        self.base_menu.configure(values=[l for l in labels if not l.startswith("♪")])
        current = next((l for l, k in self._profile_keys.items() if k == self.settings.profile), None)
        self.profile_var.set(current or labels[0])
        self._rebuild_pack_rows()

    def _rebuild_pack_rows(self):
        for w in self._pack_rows:
            w.destroy()
        self._pack_rows = []
        self._pack_sel = None
        if not self._pack_paths:
            lbl = ctk.CTkLabel(self.pack_frame, text="No sound packs yet.", font=_font(12),
                               text_color=MUTED)
            lbl.pack(pady=20)
            self._pack_rows.append(lbl)
            return
        for i, p in enumerate(self._pack_paths):
            b = ctk.CTkButton(self.pack_frame, text=f"♪  {packs.pack_name(p)}", anchor="w",
                              height=38, corner_radius=10, font=_font(13), fg_color="transparent",
                              hover_color=CARD_HI, text_color=FG,
                              command=lambda i=i: self._select_pack(i))
            b.pack(fill="x", padx=6, pady=2)
            b.bind("<Double-Button-1>", lambda _e, i=i: (self._select_pack(i), self._pack_use()))
            self._pack_rows.append(b)

    def _select_pack(self, i: int):
        self._pack_sel = i
        for j, b in enumerate(self._pack_rows):
            b.configure(fg_color=ACCENT_DIM if j == i else "transparent",
                        text_color=ACCENT if j == i else FG)
        self._status(str(self._pack_paths[i]))

    def _choose_profile(self, preview=True):
        label = self.profile_var.get()
        key = self._profile_keys[label]
        self._load_async(key, label, preview)

    def _load_async(self, key: str, label: str, preview: bool):
        """Render the sound bank in the background so the window never stutters."""
        self._loading += 1
        token = self._loading
        self._status(f"Loading {label}…")

        def work():
            try:
                self.clacky.load_profile(key)
                self._events.put(("loaded", (token, label, preview)))
            except Exception as e:
                self._events.put(("error", f"Could not load that sound:\n{e}"))
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ designer

    def _designer_profile(self) -> SwitchProfile:
        p = SwitchProfile(name=self.dname.get().strip() or "My Switch")
        for k, v in self.dvars.items():
            setattr(p, k, float(v.get()))
        return p

    def _set_designer(self, p: SwitchProfile):
        for name, *_ in DESIGNER_FIELDS:
            self.dvars[name].set(getattr(p, name))

    def _designer_load(self):
        key = self._profile_keys.get(self.base_var.get(), self.base_var.get())
        p = self.clacky.profile_for(key)
        if not p:
            return
        self._set_designer(p)
        if key.startswith("custom:"):
            self.dname.set(key[7:])
        self._designer_audition()

    def _designer_random(self):
        p = SwitchProfile()
        for name, _label, lo, hi, _fmt in DESIGNER_FIELDS:
            val = random.uniform(lo, hi)
            if name in ("metallic", "spring"):
                val = val if random.random() < 0.25 else 0.0
            setattr(p, name, val)
        self._set_designer(p)
        self._designer_audition()

    def _designer_audition(self):
        p = self._designer_profile()
        self._status("Auditioning your designer sound (type anywhere to hear it).")

        def work():  # rendering takes a moment; keep the window responsive
            self.clacky.use_profile_object(p)
            self.clacky.preview("clack")
        threading.Thread(target=work, daemon=True).start()

    def _designer_save(self):
        p = self._designer_profile()
        self.settings.custom_profiles[p.name] = p.to_dict()
        self.settings.profile = f"custom:{p.name}"
        self._refresh_profiles()
        self._load_async(self.settings.profile, f"★ {p.name}", preview=False)

    def _designer_delete(self):
        name = self.dname.get().strip()
        if name in self.settings.custom_profiles:
            del self.settings.custom_profiles[name]
            if self.settings.profile == f"custom:{name}":
                self.settings.profile = next(iter(PRESETS))
            self._refresh_profiles()
            self._choose_profile(preview=False)
            self._status(f"Deleted “{name}”.")

    # ------------------------------------------------------------ packs

    def _selected_pack(self) -> Path | None:
        return self._pack_paths[self._pack_sel] if self._pack_sel is not None else None

    def _pack_use(self):
        p = self._selected_pack()
        if p:
            self.profile_var.set(f"♪ {packs.pack_name(p)}")
            self._choose_profile()

    def _pack_add(self):
        d = filedialog.askdirectory(title="Choose a sound pack folder")
        if not d:
            return
        try:
            packs.load_pack(Path(d), self.clacky.engine.samplerate)
        except Exception as e:
            messagebox.showerror("Clacky", str(e))
            return
        if d not in self.settings.pack_paths:
            self.settings.pack_paths.append(d)
        self._refresh_profiles()
        self._save_soon()

    def _pack_import(self):
        z = filedialog.askopenfilename(title="Choose a downloaded sound pack",
                                       filetypes=[("Sound pack", "*.zip"), ("All files", "*.*")])
        if not z:
            return
        self._status("Importing…")

        def work():
            dest = None
            try:
                PACKS_DIR.mkdir(parents=True, exist_ok=True)
                dest = packs.import_zip(Path(z), PACKS_DIR)
                packs.load_pack(dest, self.clacky.engine.samplerate)  # make sure it plays
                self._events.put(("imported", dest))
            except Exception as e:
                if dest is not None:
                    shutil.rmtree(dest, ignore_errors=True)
                self._events.put(("error", f"Could not import that pack:\n{e}"))
        threading.Thread(target=work, daemon=True).start()

    def _pack_remove(self):
        p = self._selected_pack()
        if p is None:
            return
        if str(p) in self.settings.pack_paths:
            self.settings.pack_paths.remove(str(p))
            self._refresh_profiles()
            self._save_soon()
        else:
            messagebox.showinfo("Clacky", "This pack lives in the packs folder. "
                                          "Delete its folder there to remove it.")

    def _pack_export(self):
        name = self.profile_var.get().lstrip("★♪ ").strip()
        slug = name.replace(" ", "-").lower()
        d = filedialog.askdirectory(title="Export to which folder? (Cancel = packs folder)",
                                    initialdir=str(PACKS_DIR.parent))
        target = Path(d) / slug if d else PACKS_DIR / slug
        packs.export_bank(self.clacky.bank, target, self.clacky.engine.samplerate, f"{name} (copy)")
        self._refresh_profiles()
        self._status(f"Exported to {target}")
        open_folder(target)

    # ------------------------------------------------------------ tray

    def _set_window_icon(self):
        try:
            if sys.platform == "win32":
                # CTk replaces iconphoto with its own logo on Windows; an .ico it keeps
                APP_DIR.mkdir(parents=True, exist_ok=True)
                ico = APP_DIR / "clacky.ico"
                make_icon(256).save(ico, sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])
                self.root.iconbitmap(default=str(ico))
            else:
                from PIL import ImageTk
                self._icon_img = ImageTk.PhotoImage(make_icon(64))
                self.root.iconphoto(True, self._icon_img)
        except Exception:
            pass

    def _start_tray(self) -> Tray | None:
        """Tray callbacks arrive on the tray's thread, so they go through the queue."""
        def later(fn):
            return lambda: self._events.put(("call", fn))
        try:
            tray = Tray(lambda: self.settings.enabled, later(self._show_window),
                        later(self._tray_toggle), later(self._quit))
            tray.start()
            return tray
        except Exception as e:  # e.g. no tray support on this desktop
            print(f"[clacky] no system tray: {e}")
            return None

    def _on_unmap(self, event):
        if (event.widget is self.root and self.tray and self.settings.minimize_to_tray
                and self.root.state() == "iconic"):
            self.root.after(10, self._hide_to_tray)

    def _hide_to_tray(self):
        self.root.withdraw()
        if not self.tray.told_user:
            self.tray.told_user = True
            self.tray.notify("Still clacking down here. Click the tray icon to open "
                             "Clacky, or right-click it to mute or quit.")

    def _show_window(self):
        self.root.deiconify()
        self.root.state("normal")
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(200, lambda: self.root.attributes("-topmost", False))
        self.root.focus_force()

    def _tray_toggle(self):
        self.settings.enabled = not self.settings.enabled
        self._update_toggle()
        self._save_soon()

    # ------------------------------------------------------------ misc

    def _status(self, text: str):
        self.status_var.set(text)

    def _toggle(self):
        self.settings.enabled = bool(self.on_var.get())
        self._update_toggle()
        self._save_soon()

    def _update_toggle(self):
        on = self.settings.enabled
        self.on_var.set(on)
        self.on_switch.configure(text="Sound on" if on else "Muted",
                                 text_color=FG if on else MUTED)
        if getattr(self, "tray", None):
            self.tray.refresh()
        self._status("Listening to your keyboard. Type anywhere!" if on else "Muted.")

    def _pulse(self):
        """Light the header dot on a keystroke, then let it fade out smoothly."""
        self._glow = 1.0
        if self._glow_job is None:
            self._fade_glow()

    def _fade_glow(self):
        self.dot.configure(fg_color=_mix(CARD_HI, ACCENT, self._glow))
        if self._glow > 0.01:
            self._glow *= 0.82
            self._glow_job = self.root.after(16, self._fade_glow)
        else:
            self._glow = 0.0
            self.dot.configure(fg_color=CARD_HI)
            self._glow_job = None

    def _fade_in(self, a: float = 0.0):
        a = min(1.0, a + 0.12)
        self.root.attributes("-alpha", a)
        if a < 1.0:
            self.root.after(16, self._fade_in, a)

    def _poll(self):
        try:
            while True:
                kind, val = self._events.get_nowait()
                if kind == "toggle":
                    self._update_toggle()
                    self._save_soon()
                elif kind == "key":
                    self._pulse()
                elif kind == "loaded":
                    token, label, preview = val
                    if token == self._loading:  # ignore results from older clicks
                        self._status(f"Using: {label}")
                        self._save_soon()
                        if preview:
                            self.clacky.preview()
                elif kind == "imported":
                    self._refresh_profiles()
                    self.profile_var.set(f"♪ {packs.pack_name(val)}")
                    self._choose_profile()
                elif kind == "call":
                    val()
                    if self._closing:
                        return
                elif kind == "error":
                    messagebox.showerror("Clacky", val)
        except queue.Empty:
            pass
        self.root.after(30, self._poll)

    def _save_soon(self):
        if self._save_job:
            self.root.after_cancel(self._save_job)
        self._save_job = self.root.after(500, self.settings.save)

    def _quit(self):
        self._closing = True
        if self.tray:
            self.tray.stop()
        self.settings.save()
        self.clacky.stop()
        self.root.destroy()

    def run(self):
        self.root.mainloop()
