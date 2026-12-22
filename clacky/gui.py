"""Tkinter settings window."""

from __future__ import annotations

import os
import queue
import random
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import packs
from .config import PACKS_DIR, Settings
from .core import TOGGLE_HINT, Clacky
from .synth import PRESETS, SwitchProfile

BG = "#1e1f24"
PANEL = "#272830"
FG = "#e8e8ec"
MUTED = "#9a9cab"
ACCENT = "#ffb347"
OFF = "#5a5c68"

# (field, label, min, max, format)
DESIGNER_FIELDS = [
    ("click", "Click", 0, 1, "{:.0%}"),
    ("click_freq", "Click pitch (Hz)", 1500, 7000, "{:.0f}"),
    ("bump", "Tactile bump", 0, 1, "{:.0%}"),
    ("body", "Thock amount", 0, 1, "{:.0%}"),
    ("body_freq", "Thock pitch (Hz) — lower = deeper", 120, 900, "{:.0f}"),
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


class App:
    def __init__(self):
        self.settings = Settings.load()
        if sys.platform == "win32":  # crisp text on high-DPI screens
            try:
                import ctypes
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except Exception:
                pass
        self.root = tk.Tk()
        self.root.title("Clacky — mechanical keyboard sounds")
        self.root.configure(bg=BG)
        self.root.minsize(520, 600)
        self._events: queue.Queue = queue.Queue()
        self._save_job = None
        self._style()

        try:
            self.clacky = Clacky(self.settings)
        except Exception as e:
            messagebox.showerror("Clacky", f"Could not open an audio device:\n{e}")
            raise SystemExit(1)
        self.clacky.on_toggle = lambda on: self._events.put(("toggle", on))
        self.clacky.start()

        self._build()
        self._refresh_profiles()
        self._update_toggle()
        if self.clacky.listener_error:
            self.status.set(f"Keyboard listener failed: {self.clacky.listener_error}")
        self.root.protocol("WM_DELETE_WINDOW", self._quit)
        self.root.after(100, self._poll)

    # ------------------------------------------------------------ styling

    def _style(self):
        s = ttk.Style(self.root)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=FG, fieldbackground=PANEL,
                    bordercolor=PANEL, lightcolor=PANEL, darkcolor=PANEL, font=("Segoe UI", 10))
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=(14, 6))
        s.map("TNotebook.Tab", background=[("selected", BG)], foreground=[("selected", ACCENT)])
        s.configure("TFrame", background=BG)
        s.configure("Panel.TFrame", background=PANEL)
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("Muted.TLabel", foreground=MUTED)
        s.configure("Title.TLabel", font=("Segoe UI", 20, "bold"), foreground=ACCENT)
        s.configure("TCheckbutton", background=BG, foreground=FG)
        s.map("TCheckbutton", background=[("active", BG)])
        s.configure("TButton", background=PANEL, foreground=FG, padding=(10, 5))
        s.map("TButton", background=[("active", "#34353f")])
        s.configure("Accent.TButton", background=ACCENT, foreground="#1e1f24")
        s.map("Accent.TButton", background=[("active", "#ffc56e")])
        s.configure("Horizontal.TScale", background=ACCENT, troughcolor=PANEL,
                    bordercolor=PANEL, lightcolor=ACCENT, darkcolor="#d98f2b")
        s.map("Horizontal.TScale", background=[("active", "#ffc56e")])
        s.configure("TCombobox", foreground=FG, arrowcolor=FG, padding=4)
        s.map("TCombobox",
              fieldbackground=[("readonly", PANEL)], background=[("readonly", PANEL)],
              foreground=[("readonly", FG)], selectbackground=[("readonly", PANEL)],
              selectforeground=[("readonly", FG)])
        s.configure("Vertical.TScrollbar", background=OFF, troughcolor=PANEL,
                    bordercolor=PANEL, arrowcolor=FG, lightcolor=OFF, darkcolor=OFF)
        s.configure("TEntry", foreground=FG, insertcolor=FG, padding=4)
        self.root.option_add("*TCombobox*Listbox.background", PANEL)
        self.root.option_add("*TCombobox*Listbox.foreground", FG)

    # ------------------------------------------------------------ layout

    def _build(self):
        head = ttk.Frame(self.root, padding=(16, 14, 16, 6))
        head.pack(fill="x")
        ttk.Label(head, text="Clacky", style="Title.TLabel").pack(side="left")
        self.toggle_btn = tk.Button(head, text="ON", width=6, relief="flat", bd=0,
                                    font=("Segoe UI", 12, "bold"), command=self._toggle,
                                    cursor="hand2")
        self.toggle_btn.pack(side="right")
        ttk.Label(head, text=f"{TOGGLE_HINT} toggles anywhere  ", style="Muted.TLabel").pack(side="right")

        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True, padx=12, pady=6)
        nb.add(self._sound_tab(nb), text="Sound")
        nb.add(self._designer_tab(nb), text="Switch Designer")
        nb.add(self._packs_tab(nb), text="Sound Packs")

        self.status = tk.StringVar(value="Listening to your keyboard. Type anywhere!")
        ttk.Label(self.root, textvariable=self.status, style="Muted.TLabel",
                  padding=(16, 4, 16, 10)).pack(fill="x")

    def _slider(self, parent, label, var, lo, hi, fmt, on_change=None, on_release=None):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=3)
        top = ttk.Frame(row)
        top.pack(fill="x")
        ttk.Label(top, text=label).pack(side="left")
        val = ttk.Label(top, style="Muted.TLabel")
        val.pack(side="right")

        def changed(*_):
            val.configure(text=fmt.format(var.get()))
            if on_change:
                on_change(var.get())
        sc = ttk.Scale(row, from_=lo, to=hi, variable=var, command=changed)
        sc.pack(fill="x")
        if on_release:
            sc.bind("<ButtonRelease-1>", lambda _e: on_release())
        changed()
        return sc

    def _sound_tab(self, nb):
        f = ttk.Frame(nb, padding=14)
        s = self.settings

        ttk.Label(f, text="Sound profile").pack(anchor="w")
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(2, 12))
        self.profile_var = tk.StringVar()
        self.profile_box = ttk.Combobox(row, textvariable=self.profile_var, state="readonly")
        self.profile_box.pack(side="left", fill="x", expand=True)
        self.profile_box.bind("<<ComboboxSelected>>", lambda _e: self._choose_profile())
        ttk.Button(row, text="▶ Preview", style="Accent.TButton",
                   command=lambda: self.clacky.preview()).pack(side="left", padx=(8, 0))

        self.vol = tk.DoubleVar(value=s.volume)
        self._slider(f, "Volume", self.vol, 0, 1, "{:.0%}",
                     lambda v: (self.clacky.set_volume(v), self._save_soon()))
        self.pitch = tk.DoubleVar(value=s.pitch)
        self._slider(f, "Pitch (semitones)", self.pitch, -12, 12, "{:+.1f}",
                     lambda v: (setattr(s, "pitch", v), self._save_soon()))
        self.pvar = tk.DoubleVar(value=s.pitch_variation)
        self._slider(f, "Pitch randomness", self.pvar, 0, 1, "{:.0%}",
                     lambda v: (setattr(s, "pitch_variation", v), self._save_soon()))
        self.vvar = tk.DoubleVar(value=s.volume_variation)
        self._slider(f, "Loudness randomness", self.vvar, 0, 1, "{:.0%}",
                     lambda v: (setattr(s, "volume_variation", v), self._save_soon()))

        opts = ttk.Frame(f)
        opts.pack(fill="x", pady=(12, 4))
        for attr, text in [("key_release", "Play key-release sounds"),
                           ("stereo", "Stereo: sound comes from where the key is"),
                           ("repeat", "Keep clicking while a key is held down")]:
            v = tk.BooleanVar(value=getattr(s, attr))
            ttk.Checkbutton(opts, text=text, variable=v,
                            command=lambda a=attr, v=v: (setattr(s, a, v.get()), self._save_soon())
                            ).pack(anchor="w", pady=1)

        ttk.Label(f, text="Try it out:", style="Muted.TLabel").pack(anchor="w", pady=(14, 2))
        t = tk.Text(f, height=4, bg=PANEL, fg=FG, insertbackground=ACCENT, relief="flat",
                    font=("Consolas", 11), padx=8, pady=6, wrap="word")
        t.pack(fill="both", expand=True)
        t.insert("1.0", "The quick brown fox jumps over the lazy dog. ")
        return f

    def _designer_tab(self, nb):
        f = ttk.Frame(nb, padding=14)
        ttk.Label(f, text="Build your own switch. Release a slider to hear it.",
                  style="Muted.TLabel").pack(anchor="w")

        row = ttk.Frame(f)
        row.pack(fill="x", pady=(6, 8))
        ttk.Label(row, text="Start from").pack(side="left")
        self.base_var = tk.StringVar(value=next(iter(PRESETS)))
        self.base_box = ttk.Combobox(row, textvariable=self.base_var, state="readonly", width=22)
        self.base_box.pack(side="left", padx=6)
        ttk.Button(row, text="Load", command=self._designer_load).pack(side="left")
        ttk.Button(row, text="🎲 Randomize", command=self._designer_random).pack(side="left", padx=6)

        bottom = ttk.Frame(f)
        bottom.pack(side="bottom", fill="x", pady=(10, 0))

        holder = ttk.Frame(f)
        holder.pack(fill="both", expand=True)
        canvas = tk.Canvas(holder, bg=BG, highlightthickness=0, height=300, width=400)
        sb = ttk.Scrollbar(holder, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas)
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True, padx=(0, 8))
        canvas.bind("<Enter>", lambda _e: canvas.bind_all(
            "<MouseWheel>", lambda e: canvas.yview_scroll(int(-e.delta / 120), "units")))
        canvas.bind("<Leave>", lambda _e: canvas.unbind_all("<MouseWheel>"))

        self.dvars: dict[str, tk.DoubleVar] = {}
        start = PRESETS[self.base_var.get()]
        for name, label, lo, hi, fmt in DESIGNER_FIELDS:
            v = tk.DoubleVar(value=getattr(start, name))
            self.dvars[name] = v
            self._slider(inner, label, v, lo, hi, fmt, on_release=self._designer_audition)

        ttk.Label(bottom, text="Name").pack(side="left")
        self.dname = tk.StringVar(value="My Switch")
        ttk.Entry(bottom, textvariable=self.dname, width=18).pack(side="left", padx=6)
        ttk.Button(bottom, text="Save & use", style="Accent.TButton",
                   command=self._designer_save).pack(side="left")
        ttk.Button(bottom, text="Delete", command=self._designer_delete).pack(side="left", padx=6)
        return f

    def _packs_tab(self, nb):
        f = ttk.Frame(nb, padding=14)
        info = ttk.Label(f, justify="left", wraplength=440, text=(
            "Use your own recordings! A sound pack is a folder of WAV files.\n"
            "Put press sounds in key/ (and optionally space/, enter/, backspace/, mod/). "
            "Files starting with \"up\" are key-release sounds. "
            "A flat folder of WAVs works too.\n\n"
            "Tip: export a built-in sound as a pack to get a ready-made template, "
            "then swap in your own files."))
        info.pack(fill="x", anchor="w")
        info.bind("<Configure>", lambda e: info.configure(wraplength=e.width - 4))

        self.pack_list = tk.Listbox(f, bg=PANEL, fg=FG, relief="flat", height=8,
                                    selectbackground=ACCENT, selectforeground=BG,
                                    highlightthickness=0, font=("Segoe UI", 10))
        self.pack_list.pack(fill="both", expand=True, pady=10)

        btns = ttk.Frame(f)
        btns.pack(fill="x")
        ttk.Button(btns, text="Use selected", style="Accent.TButton",
                   command=self._pack_use).pack(side="left")
        ttk.Button(btns, text="Add pack folder…", command=self._pack_add).pack(side="left", padx=6)
        ttk.Button(btns, text="Remove", command=self._pack_remove).pack(side="left")
        btns2 = ttk.Frame(f)
        btns2.pack(fill="x", pady=(6, 0))
        ttk.Button(btns2, text="Export current sound as pack…",
                   command=self._pack_export).pack(side="left")
        ttk.Button(btns2, text="Open packs folder",
                   command=lambda: open_folder(PACKS_DIR)).pack(side="left", padx=6)
        return f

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
        self._profile_keys: dict[str, str] = {}
        for name in PRESETS:
            self._profile_keys[name] = name
        for name in self.settings.custom_profiles:
            self._profile_keys[f"[Custom] {name}"] = f"custom:{name}"
        self._pack_paths = self._pack_folders()
        for p in self._pack_paths:
            self._profile_keys[f"[Pack] {packs.pack_name(p)}"] = f"pack:{p}"
        labels = list(self._profile_keys)
        self.profile_box["values"] = labels
        self.base_box["values"] = [l for l in labels if not l.startswith("[Pack]")]
        current = next((l for l, k in self._profile_keys.items() if k == self.settings.profile), None)
        self.profile_var.set(current or labels[0])

        self.pack_list.delete(0, "end")
        for p in self._pack_paths:
            self.pack_list.insert("end", f"{packs.pack_name(p)}   —   {p}")

    def _choose_profile(self, preview=True):
        key = self._profile_keys[self.profile_var.get()]
        try:
            self.clacky.load_profile(key)
        except Exception as e:
            messagebox.showerror("Clacky", f"Could not load that sound:\n{e}")
            return
        self.status.set(f"Using: {self.profile_var.get()}")
        self._save_soon()
        if preview:
            self.clacky.preview()

    # ------------------------------------------------------------ designer

    def _designer_profile(self) -> SwitchProfile:
        p = SwitchProfile(name=self.dname.get().strip() or "My Switch")
        for k, v in self.dvars.items():
            setattr(p, k, float(v.get()))
        return p

    def _designer_load(self):
        key = self._profile_keys.get(self.base_var.get(), self.base_var.get())
        p = self.clacky.profile_for(key)
        if not p:
            return
        for k, v in self.dvars.items():
            v.set(getattr(p, k))
        if key.startswith("custom:"):
            self.dname.set(key[7:])
        self._designer_audition()

    def _designer_random(self):
        for name, _label, lo, hi, _fmt in DESIGNER_FIELDS:
            val = random.uniform(lo, hi)
            if name in ("metallic", "spring"):
                val = val if random.random() < 0.25 else 0.0
            self.dvars[name].set(val)
        self._designer_audition()

    def _designer_audition(self):
        p = self._designer_profile()
        self.status.set("Auditioning your designer sound (type anywhere to hear it).")

        def work():  # rendering takes a moment; keep the window responsive
            self.clacky.use_profile_object(p)
            self.clacky.preview("clack")
        threading.Thread(target=work, daemon=True).start()

    def _designer_save(self):
        p = self._designer_profile()
        self.settings.custom_profiles[p.name] = p.to_dict()
        self.settings.profile = f"custom:{p.name}"
        self._refresh_profiles()
        self._choose_profile(preview=False)
        self.status.set(f"Saved and using custom switch “{p.name}”.")

    def _designer_delete(self):
        name = self.dname.get().strip()
        if name in self.settings.custom_profiles:
            del self.settings.custom_profiles[name]
            if self.settings.profile == f"custom:{name}":
                self.settings.profile = next(iter(PRESETS))
            self._refresh_profiles()
            self._choose_profile(preview=False)
            self.status.set(f"Deleted “{name}”.")

    # ------------------------------------------------------------ packs

    def _selected_pack(self) -> Path | None:
        sel = self.pack_list.curselection()
        return self._pack_paths[sel[0]] if sel else None

    def _pack_use(self):
        p = self._selected_pack()
        if p:
            self.profile_var.set(f"[Pack] {packs.pack_name(p)}")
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
        name = self.profile_var.get().replace("[Custom] ", "").replace("[Pack] ", "")
        default = PACKS_DIR / name.replace(" ", "-").lower()
        d = filedialog.askdirectory(title="Export to which folder? (Cancel = packs folder)",
                                    initialdir=str(PACKS_DIR.parent))
        target = Path(d) / name.replace(" ", "-").lower() if d else default
        packs.export_bank(self.clacky.bank, target, self.clacky.engine.samplerate, f"{name} (copy)")
        self._refresh_profiles()
        self.status.set(f"Exported to {target}")
        open_folder(target)

    # ------------------------------------------------------------ misc

    def _toggle(self):
        self.settings.enabled = not self.settings.enabled
        self._update_toggle()
        self._save_soon()

    def _update_toggle(self):
        on = self.settings.enabled
        self.toggle_btn.configure(text="ON" if on else "OFF", bg=ACCENT if on else OFF,
                                  fg=BG if on else FG, activebackground=ACCENT if on else OFF)
        self.status.set("Listening to your keyboard. Type anywhere!" if on else "Muted.")

    def _poll(self):
        try:
            while True:
                kind, val = self._events.get_nowait()
                if kind == "toggle":
                    self._update_toggle()
                    self._save_soon()
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    def _save_soon(self):
        if self._save_job:
            self.root.after_cancel(self._save_job)
        self._save_job = self.root.after(500, self.settings.save)

    def _quit(self):
        self.settings.save()
        self.clacky.stop()
        self.root.destroy()

    def run(self):
        self.root.mainloop()
