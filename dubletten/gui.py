from __future__ import annotations

import io
import os
import queue
import sys
import threading
import tkinter as tk
from collections import OrderedDict
from tkinter import filedialog, messagebox, ttk

from .actions import execute_deletion
from .app import ScanOptions, ScanSession
from .model import CATEGORY_LABELS, format_size
from .rules import KEEP_LABELS, KeepRule
from . import update as updater

MARKED = "x  löschen"
KEEPER = "behalten"
KEEP_MANUAL = "behalten (manuell)"

UPDATE_CHECK = "Nach Updates suchen"


class DublettenApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Dubletten-Finder")
        screen_w = root.winfo_screenwidth()
        screen_h = root.winfo_screenheight()
        width = max(900, screen_w - 60)
        height = max(560, screen_h - 110)
        root.geometry(f"{width}x{height}")
        root.minsize(780, 480)
        self.log_queue: queue.Queue = queue.Queue()
        self.groups = []
        self.marked: dict[int, object] = {}
        self.rule = KeepRule()
        self.scanning = False
        self.updates_behind = 0
        self.manual = {}
        self.approved = set()
        self.thumb_cache = OrderedDict()
        self.strip_group = None
        self.strip_selected = None
        self.strip_cells = {}
        self.version = self._version_text()
        self.cancel_event = threading.Event()
        root.title(f"Dubletten-Finder · Version {self.version}")
        self._build_ui()
        self.progress.config(text=f"Bereit. Version {self.version}")
        if os.environ.pop("DUBLETTEN_AFTER_UPDATE", None):
            self.progress.config(
                text=f"Update abgeschlossen – Version {self.version} ist aktiv.")
            self._append_log(f"Neustart nach Update erfolgreich: "
                             f"Version {self.version} läuft.")
        root.after(100, self._poll_log)
        root.after(1500, self._startup_update_check)

    def _version_text(self) -> str:
        number = updater.version_number()
        if number:
            return str(number)
        return updater.current_commit() or "Entwicklung"

    def _build_ui(self):
        main = ttk.Frame(self.root, padding=8)
        main.pack(fill=tk.BOTH, expand=True)

        sources = ttk.LabelFrame(main, text="1. Suchorte (auch eingebundene "
                                 "Cloud-Ordner, z. B. pCloud Drive oder rclone mount)", padding=8)
        sources.pack(fill=tk.X)

        ttk.Label(sources, text="Ordner:").grid(row=0, column=0, sticky="nw")
        self.path_list = tk.Listbox(sources, height=3, selectmode=tk.SINGLE)
        self.path_list.grid(row=1, column=0, rowspan=3, sticky="nsew", padx=(0, 6))
        ttk.Button(sources, text="Ordner hinzufügen", command=self._add_path)\
            .grid(row=1, column=1, sticky="ew")
        ttk.Button(sources, text="Entfernen", command=self._remove_path)\
            .grid(row=2, column=1, sticky="ew")
        sources.columnconfigure(0, weight=1)

        options = ttk.LabelFrame(main, text="2. Einstellungen", padding=8)
        options.pack(fill=tk.X, pady=6)

        ttk.Label(options, text="Behalten:").grid(row=0, column=0, sticky="w")
        self.keep_combo = ttk.Combobox(options, state="readonly", width=28,
                                       values=list(KEEP_LABELS.values()))
        self.keep_combo.current(0)
        self.keep_combo.grid(row=0, column=1, sticky="w", padx=4)
        ttk.Label(options, text="Bevorzugter Ordner (optional):").grid(row=0, column=2, sticky="w")
        self.prefer_entry = ttk.Entry(options, width=32)
        self.prefer_entry.grid(row=0, column=3, sticky="w", padx=4)

        self.var_image = tk.BooleanVar(value=True)
        self.var_audio = tk.BooleanVar(value=True)
        self.var_doc = tk.BooleanVar(value=True)
        self.var_video = tk.BooleanVar(value=True)
        self.var_other = tk.BooleanVar(value=False)
        self.var_hidden = tk.BooleanVar(value=False)
        self.var_mode = tk.StringVar(value="both")
        self.var_permanent = tk.BooleanVar(value=False)
        self.check_image = ttk.Checkbutton(options, text="Bilder",
                                           variable=self.var_image)
        self.check_image.grid(row=1, column=0, sticky="w")
        ttk.Checkbutton(options, text="Musik", variable=self.var_audio)\
            .grid(row=1, column=1, sticky="w")
        ttk.Checkbutton(options, text="Dokumente", variable=self.var_doc)\
            .grid(row=1, column=2, sticky="w")
        self.check_video = ttk.Checkbutton(options, text="Videos",
                                           variable=self.var_video)
        self.check_video.grid(row=1, column=3, sticky="w")
        ttk.Checkbutton(options, text="Übrige Dateitypen einbeziehen",
                        variable=self.var_other)\
            .grid(row=2, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(options, text="Versteckte Ordner einbeziehen",
                        variable=self.var_hidden).grid(row=2, column=2, columnspan=2, sticky="w")
        self.radio_exact = ttk.Radiobutton(
            options, text="Exakt (byte-identisch)",
            variable=self.var_mode, value="exact")
        self.radio_exact.grid(row=3, column=0, columnspan=2, sticky="w")
        self.radio_visual = ttk.Radiobutton(
            options, text="Visuell (ähnliche Kopien, z. B. gedreht/verkleinert)",
            variable=self.var_mode, value="visual")
        self.radio_visual.grid(row=3, column=2, columnspan=2, sticky="w")
        self.radio_both = ttk.Radiobutton(
            options, text="Beide (exakt + visuell)",
            variable=self.var_mode, value="both")
        self.radio_both.grid(row=3, column=4, columnspan=2, sticky="w")
        ttk.Checkbutton(options, text="ENDGÜLTIG löschen (sonst Papierkorb)",
                        variable=self.var_permanent).grid(row=4, column=0, columnspan=2, sticky="w")

        actions = ttk.Frame(main)
        actions.pack(fill=tk.X)
        self.scan_button = ttk.Button(actions, text="3. Scan starten", command=self._start_scan)
        self.scan_button.pack(side=tk.LEFT)
        self.stop_button = ttk.Button(actions, text="Scan stoppen",
                                      command=self._stop_scan, state=tk.DISABLED)
        self.stop_button.pack(side=tk.LEFT, padx=6)
        self.apply_button = ttk.Button(actions, text="Regel automatisch anwenden",
                                       command=self._apply_rule, state=tk.DISABLED)
        self.apply_button.pack(side=tk.LEFT, padx=6)
        self.clear_button = ttk.Button(actions, text="Markierungen aufheben",
                                       command=self._clear_marks, state=tk.DISABLED)
        self.clear_button.pack(side=tk.LEFT)
        self.update_button = ttk.Button(actions, text=UPDATE_CHECK,
                                        command=self._on_update_button)
        self.update_button.pack(side=tk.RIGHT)
        self.delete_button = ttk.Button(actions, text="Markierte löschen",
                                        command=self._delete_marked, state=tk.DISABLED)
        self.delete_button.pack(side=tk.RIGHT, padx=(0, 6))
        self.review_button = ttk.Button(actions, text="Nur geprüfte löschen",
                                        command=self._delete_approved, state=tk.DISABLED)
        self.review_button.pack(side=tk.RIGHT)

        self.progress = ttk.Label(main, text="Bereit.")
        self.progress.pack(fill=tk.X)
        self.progressbar = ttk.Progressbar(main, mode="determinate", maximum=100)
        self.progressbar.pack(fill=tk.X, pady=(2, 0))

        self.paned = ttk.PanedWindow(main, orient=tk.VERTICAL)
        self.paned.pack(fill=tk.BOTH, expand=True, pady=6)

        tree_frame = ttk.Frame(self.paned)
        self.tree = ttk.Treeview(
            tree_frame,
            columns=("mark", "path", "size", "modified", "category"),
            show="tree headings",
        )
        self.tree.heading("#0", text="Duplikat-Gruppen")
        self.tree.heading("mark", text="Aktion")
        self.tree.heading("path", text="Pfad")
        self.tree.heading("size", text="Größe")
        self.tree.heading("modified", text="Geändert")
        self.tree.heading("category", text="Typ")
        self.tree.column("#0", width=420, minwidth=260, stretch=True)
        self.tree.column("mark", width=100, anchor=tk.CENTER, stretch=False)
        self.tree.column("path", width=500)
        self.tree.column("size", width=90, anchor=tk.E, stretch=False)
        self.tree.column("modified", width=140, anchor=tk.CENTER, stretch=False)
        self.tree.column("category", width=90, stretch=False)
        scroll = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.tag_configure("keeper", foreground="#1a7f37")
        self.tree.tag_configure("todelete", foreground="#c62828")
        self.tree.tag_configure("forced", foreground="#1565c0")
        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Button-3>", self._show_context_menu)
        self.paned.add(tree_frame, weight=2)

        bottom = ttk.Frame(self.paned)
        self.preview_left = self._build_preview_panel(
            bottom, "Auswahl · Klick = Originalgröße")
        self.preview_left["frame"].pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 6))
        self.preview_left["image"].bind(
            "<Button-1>",
            lambda _e: self._open_full_size(self.preview_left.get("entry")))
        self.preview_right_container = ttk.Frame(bottom)
        self.preview_right_container.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.compare_panel = self._build_preview_panel(
            self.preview_right_container,
            "Vergleich · Klick = übernehmen, Doppelklick = Originalgröße")
        self.compare_back_button = ttk.Button(
            self.compare_panel["frame"], text="◀ Zurück zur Bildauswahl",
            command=self._show_strip_view)
        self.compare_back_button.pack_forget()
        self.compare_panel["frame"].pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self.preview_right = self._build_thumb_strip(self.preview_right_container)
        self.preview_right["frame"].pack(side=tk.BOTTOM, fill=tk.X, pady=(6, 0))
        log_frame = ttk.LabelFrame(bottom, text="Verlauf", padding=4)
        self.log_text = tk.Text(log_frame, height=6, state=tk.DISABLED, wrap="word")
        log_scroll = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        log_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        log_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        self.paned.add(bottom, weight=3)

        self.last_preview_entry = None
        self.compare_entry = None
        self._full_windows = {}

    FULL_SIZE_MAX_PIXELS = 3500
    FULL_SIZE_MAX_WINDOWS = 2

    def _open_full_size(self, entry):
        if entry is None or not entry.is_image:
            return
        window = self._full_windows.get(entry.path)
        if window is not None and window.winfo_exists():
            window.lift()
            return
        while len(self._full_windows) >= self.FULL_SIZE_MAX_WINDOWS:
            oldest_path, oldest_window = next(iter(self._full_windows.items()))
            self._full_windows.pop(oldest_path, None)
            try:
                oldest_window.destroy()
            except Exception:
                pass
        self.progress.config(
            text=f"Lade Originalgröße: {os.path.basename(entry.path)} ...")

        def worker():
            try:
                from PIL import Image, ImageOps
                with Image.open(entry.ident) as img:
                    img.draft("RGB", (self.FULL_SIZE_MAX_PIXELS,
                                      self.FULL_SIZE_MAX_PIXELS))
                    img = ImageOps.exif_transpose(img)
                    original = img.size
                    reduced = max(img.size) > self.FULL_SIZE_MAX_PIXELS
                    if reduced:
                        img.thumbnail((self.FULL_SIZE_MAX_PIXELS,
                                       self.FULL_SIZE_MAX_PIXELS))
                    buffer = io.BytesIO()
                    img.convert("RGB").save(buffer, "JPEG", quality=90)
                    data = buffer.getvalue()
            except Exception as exc:
                self.log_queue.put(
                    f"Originalgröße fehlgeschlagen "
                    f"({os.path.basename(entry.path)}): {exc}")
                return
            self.log_queue.put(("__fullsize__", (entry, data, original, reduced)))

        threading.Thread(target=worker, daemon=True).start()

    def _handle_full_size(self, entry, data, original, reduced):
        from PIL import Image, ImageTk
        if str(self.progress["text"]).startswith("Lade Originalgröße"):
            self.progress.config(text="")
        window = tk.Toplevel(self.root)
        window.title(f"Originalgröße · {entry.path}")
        window.geometry("960x680")
        canvas = tk.Canvas(window, width=940, height=620,
                           highlightthickness=0, background="#2b2b2b")
        hbar = ttk.Scrollbar(window, orient=tk.HORIZONTAL, command=canvas.xview)
        vbar = ttk.Scrollbar(window, orient=tk.VERTICAL, command=canvas.yview)
        canvas.configure(xscrollcommand=hbar.set, yscrollcommand=vbar.set)
        try:
            photo = ImageTk.PhotoImage(Image.open(io.BytesIO(data)))
        except Exception as exc:
            window.destroy()
            self.log_queue.put(
                f"Originalgröße fehlgeschlagen "
                f"({os.path.basename(entry.path)}): {exc}")
            return
        canvas.create_image(0, 0, image=photo, anchor="nw")
        canvas.configure(scrollregion=(0, 0, photo.width(), photo.height()))
        canvas.image = photo
        canvas.grid(row=0, column=0, sticky="nsew")
        vbar.grid(row=0, column=1, sticky="ns")
        hbar.grid(row=1, column=0, sticky="ew")
        window.rowconfigure(0, weight=1)
        window.columnconfigure(0, weight=1)
        size_text = (f"{photo.width()} × {photo.height()} Pixel "
                     f"(Original: {original[0]} × {original[1]}, "
                     "für den Speicher verkleinert)"
                     if reduced else
                     f"{photo.width()} × {photo.height()} Pixel · Originalgröße")
        ttk.Label(window, text=f"{size_text} · "
                  "Mausrad scrollt, max. 2 Fenster (das älteste schließt "
                  "automatisch)").grid(
            row=2, column=0, columnspan=2, sticky="w", padx=6, pady=2)

        def on_wheel(event):
            delta = -1 if getattr(event, "num", None) == 4 or event.delta > 0 else 1
            canvas.yview_scroll(delta, "units")

        canvas.bind("<Button-4>", on_wheel)
        canvas.bind("<Button-5>", on_wheel)
        canvas.bind("<MouseWheel>", on_wheel)

        def on_close():
            self._full_windows.pop(entry.path, None)
            window.destroy()

        window.protocol("WM_DELETE_WINDOW", on_close)
        self._full_windows[entry.path] = window

    def _build_thumb_strip(self, parent):
        frame = ttk.LabelFrame(
            parent,
            text="Weitere Bilder der Gruppe · Klick = rechts vergleichen · "
                 "Doppelklick = behalten/löschen",
            padding=4)
        canvas = tk.Canvas(frame, width=430, height=160, highlightthickness=0)
        scrollbar = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=canvas.yview)
        inner = ttk.Frame(canvas)
        inner.bind("<Configure>",
                   lambda event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner, anchor="nw", tags="inner")
        canvas.configure(yscrollcommand=scrollbar.set)

        def on_wheel(event):
            delta = -1 if getattr(event, "num", None) == 4 or event.delta > 0 else 1
            canvas.yview_scroll(delta, "units")

        def bind_wheel(_event):
            canvas.bind_all("<Button-4>", on_wheel)
            canvas.bind_all("<Button-5>", on_wheel)
            canvas.bind_all("<MouseWheel>", on_wheel)

        def unbind_wheel(_event):
            canvas.unbind_all("<Button-4>")
            canvas.unbind_all("<Button-5>")
            canvas.unbind_all("<MouseWheel>")

        canvas.bind("<Enter>", bind_wheel)
        canvas.bind("<Leave>", unbind_wheel)
        canvas.pack(side=tk.LEFT, fill=tk.X, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        return {"frame": frame, "canvas": canvas, "inner": inner}

    def _show_group_strip(self, group, selected):
        inner = self.preview_right["inner"]
        others = [e for e in group.entries if e is not selected]
        self.strip_group = group
        self.strip_selected = selected
        self.strip_cells = {}
        self.compare_panel["frame"].pack_forget()
        self.preview_right["frame"].pack_forget()
        self.compare_back_button.pack_forget()
        if len(others) == 1:
            self.compare_panel["frame"].pack(side=tk.TOP, fill=tk.BOTH, expand=True)
            self._show_compare(others[0])
            return
        self.preview_right["frame"].pack(side=tk.BOTTOM, fill=tk.X, pady=(6, 0))
        for child in inner.winfo_children():
            child.destroy()
        columns = 3
        for index, entry in enumerate(group.entries):
            if entry is selected:
                continue
            state = self._effective_state(group, entry)
            if state == "delete":
                caption, color = "✗ löschen", "#c62828"
            elif self.manual.get(id(entry)) == "keep":
                caption, color = "✓ behalten (manuell)", "#1565c0"
            else:
                caption, color = "✓ behalten", "#1a7f37"
            cell = ttk.Frame(inner)
            cell.grid(row=index // columns, column=index % columns,
                      padx=3, pady=3)
            os_name = os.path.basename(entry.path)[:22]
            ttk.Label(cell, text=os_name, wraplength=120).pack()
            cached = self.thumb_cache.get(id(entry))
            if cached is not None:
                image_label = tk.Label(cell, image=cached,
                                       highlightthickness=2,
                                       highlightbackground=color)
            else:
                image_label = tk.Label(cell, text="…", width=17, height=8,
                                       highlightthickness=2,
                                       highlightbackground=color)
                self._load_strip_thumb(entry)
            image_label.pack()
            ttk.Label(cell, text=caption, foreground=color).pack()
            image_label.bind("<Button-1>",
                             lambda _e, en=entry: self._select_strip_entry(en))
            image_label.bind("<Double-Button-1>",
                             lambda _e, en=entry: self._on_double_click(None, entry=en))
            self.strip_cells[id(entry)] = image_label

    def _show_compare(self, entry):
        self.compare_entry = entry
        self.compare_panel["image"].bind(
            "<Button-1>", lambda _e, en=entry: self._promote_compare(en))
        self._load_preview_async(entry, "right")

    def _promote_compare(self, entry):
        if self.strip_group is None:
            return
        self.last_preview_entry = entry
        item = self._tree_item_for_entry(entry)
        if item is not None:
            self.tree.selection_set(item)
            self.tree.focus(item)
            self.tree.see(item)
        else:
            self._load_preview_async(entry, "left")
            self._show_group_strip(self.strip_group, entry)

    def _show_strip_view(self):
        self.compare_panel["frame"].pack_forget()
        self.compare_back_button.pack_forget()
        if self.strip_group is not None and len(self.strip_group.entries) > 2:
            self.preview_right["frame"].pack(side=tk.BOTTOM, fill=tk.X, pady=(6, 0))

    def _select_strip_entry(self, entry):
        if self.strip_group is None:
            return
        self.preview_right["frame"].pack_forget()
        self.compare_panel["frame"].pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self.compare_back_button.pack(side=tk.BOTTOM, fill=tk.X, pady=(4, 0))
        self._show_compare(entry)

    def _tree_item_for_entry(self, entry):
        for gid in self.tree.get_children():
            for child in self.tree.get_children(gid):
                values = self.tree.item(child, "values")
                if len(values) > 1 and values[1] == entry.path:
                    return child
        return None

    def _load_strip_thumb(self, entry):
        cached = self.thumb_cache.get(id(entry))
        if cached is not None:
            return

        def worker():
            try:
                from PIL import Image, ImageOps
                with Image.open(entry.ident) as img:
                    img.draft("RGB", (120, 120))
                    img = ImageOps.exif_transpose(img)
                    img.thumbnail((120, 120))
                    buffer = io.BytesIO()
                    img.convert("RGB").save(buffer, "JPEG", quality=85)
                    data = buffer.getvalue()
            except Exception:
                data = None
            self.log_queue.put(("__stripthumb__", (entry, data)))

        threading.Thread(target=worker, daemon=True).start()

    def _handle_strip_thumb(self, entry, data):
        if data is None:
            return
        from PIL import Image, ImageTk
        photo = ImageTk.PhotoImage(Image.open(io.BytesIO(data)))
        self.thumb_cache[id(entry)] = photo
        while len(self.thumb_cache) > 400:
            self.thumb_cache.popitem(last=False)
        label = self.strip_cells.get(id(entry))
        if label is not None and label.winfo_exists():
            label.config(image=photo, text="", width=120, height=120)

    def _build_preview_panel(self, parent, title):
        frame = ttk.LabelFrame(parent, text=title, padding=4)
        image_label = ttk.Label(frame, text="Keine Auswahl", anchor=tk.CENTER)
        image_label.pack(fill=tk.BOTH, expand=True)
        caption = ttk.Label(frame, text="", wraplength=340, justify=tk.LEFT)
        caption.pack(fill=tk.X)
        text = tk.Text(frame, height=4, wrap="word", state=tk.DISABLED)
        panel = {"frame": frame, "image": image_label, "caption": caption,
                 "text": text, "photo": None, "pil": None, "fit_job": None,
                 "entry": None}
        image_label.bind("<Configure>",
                         lambda _event, p=panel: self._schedule_fit(p))
        image_label.bind("<Double-Button-1>",
                         lambda _event, p=panel: self._open_full_size(p.get("entry")))
        return panel

    def _schedule_fit(self, panel):
        if panel.get("fit_job"):
            try:
                self.root.after_cancel(panel["fit_job"])
            except Exception:
                pass
        panel["fit_job"] = self.root.after(120, self._fit_image, panel)

    def _fit_image(self, panel):
        panel["fit_job"] = None
        pil_image = panel.get("pil")
        if pil_image is None:
            return
        label = panel["image"]
        width = label.winfo_width()
        height = label.winfo_height()
        if width < 40 or height < 40:
            return
        img = pil_image.copy()
        img.thumbnail((width - 8, height - 8))
        try:
            from PIL import ImageTk
            panel["photo"] = ImageTk.PhotoImage(img)
        except Exception:
            import base64
            buffer = io.BytesIO()
            img.save(buffer, "PNG")
            panel["photo"] = tk.PhotoImage(
                data=base64.b64encode(buffer.getvalue()).decode("ascii"))
        label.config(image=panel["photo"], text="")

    def _add_path(self):
        path = filedialog.askdirectory(title="Zu durchsuchenden Ordner wählen")
        if path:
            self.path_list.insert(tk.END, path)

    def _remove_path(self):
        selection = self.path_list.curselection()
        if selection:
            self.path_list.delete(selection[0])

    def _start_scan(self):
        roots = list(self.path_list.get(0, tk.END))
        if not roots:
            messagebox.showwarning(
                "Keine Suchorte",
                "Bitte mindestens einen Ordner hinzufügen – lokale Ordner oder "
                "eingebundene Cloud-Ordner (pCloud Drive, rclone mount).")
            return
        mode_text = self.keep_combo.get()
        for mode, label in KEEP_LABELS.items():
            if label == mode_text:
                self.rule.mode = mode
        self.rule.prefer_folder = self.prefer_entry.get()
        if self.var_other.get():
            include_categories = None
        else:
            categories = set()
            if self.var_image.get():
                categories.add("image")
            if self.var_audio.get():
                categories.add("audio")
            if self.var_doc.get():
                categories.add("doc")
            if self.var_video.get():
                categories.add("video")
            if not categories:
                messagebox.showwarning(
                    "Keine Dateitypen",
                    "Bitte mindestens einen Dateityp auswählen "
                    "(oder 'Übrige Dateitypen einbeziehen').")
                return
            include_categories = frozenset(categories)
        mode = self.var_mode.get()
        self.cancel_event.clear()
        options = ScanOptions(
            roots=roots,
            include_categories=include_categories,
            include_hidden=self.var_hidden.get(),
            visual_compare=mode != "exact",
            mode=mode,
        )
        if mode != "exact":
            self.progress.config(text="Hinweis: Visueller Bildvergleich kann bei "
                                 "vielen Bildern dauern. Für einen schnellen Scan "
                                 "'Schnellsuche' aktivieren.")
        self._set_scanning(True)
        self.progress.config(text="Scan läuft ...")
        threading.Thread(target=self._scan_worker, args=(options,), daemon=True).start()

    def _startup_update_check(self):
        if updater.is_updatable():
            threading.Thread(target=self._update_check_worker, daemon=True).start()

    def _on_update_button(self):
        if self.updates_behind > 0:
            if messagebox.askyesno(
                "Update installieren",
                f"{self.updates_behind} neue Änderung(en) verfügbar. "
                "Jetzt installieren? Die App sollte danach neu gestartet werden."):
                self._set_scanning(True)
                self.update_button.config(state=tk.DISABLED)
                self.progress.config(text="Update wird installiert ...")
                threading.Thread(target=self._update_install_worker, daemon=True).start()
        else:
            self.update_button.config(state=tk.DISABLED, text="Suche ...")
            self.progress.config(text="Prüfe auf Updates ...")
            threading.Thread(target=self._update_check_worker, daemon=True).start()

    def _update_check_worker(self):
        try:
            info = updater.check_for_updates()
        except Exception as exc:
            info = {"error": str(exc)}
        self.log_queue.put(("__update_check__", info))

    def _update_install_worker(self):
        try:
            result = updater.perform_update(
                log=lambda msg: self.log_queue.put(msg))
        except Exception as exc:
            result = {"updated": False, "error": str(exc)}
        self.log_queue.put(("__update_done__", result))

    def _handle_update_check(self, info):
        if info is None:
            self.update_button.config(state=tk.DISABLED, text=UPDATE_CHECK)
            return
        if "error" in info:
            self._append_log(f"Update-Prüfung fehlgeschlagen: {info['error']}")
            self.update_button.config(state=tk.NORMAL, text=UPDATE_CHECK)
            return
        self.updates_behind = info["behind"]
        if info["behind"] > 0:
            self.update_button.config(
                state=tk.NORMAL,
                text=f"⬇ Update verfügbar ({info['behind']}) – installieren")
            self.progress.config(
                text=f"Update verfügbar: Version {info['remote']} ist "
                     f"{info['behind']} Änderung(en) neuer als {info['current']}.")
        else:
            self.update_button.config(state=tk.NORMAL, text=UPDATE_CHECK)
            if not self.scanning:
                self.progress.config(
                    text=f"Update-Prüfung: alles aktuell (Version {self.version}).")
        self._set_scanning(self.scanning)

    def _handle_update_done(self, result):
        self._set_scanning(False)
        if result.get("updated"):
            self.updates_behind = 0
            self.version = self._version_text()
            self.root.title(f"Dubletten-Finder · Version {self.version}")
            self.update_button.config(state=tk.DISABLED, text=UPDATE_CHECK)
            self.progress.config(
                text=f"Aktualisiert auf Version {self.version}. "
                     "Die App wird neu gestartet.")
            messagebox.showinfo(
                "Update installiert",
                f"Auf Version {self.version} aktualisiert.\n\n"
                "Die App wird jetzt neu gestartet.")
            self._restart_app()
            return
        else:
            message = result.get("error") or result.get("info") or "Unbekanntes Ergebnis."
            self.progress.config(text=f"Update: {message}")
            if result.get("error"):
                messagebox.showwarning("Update fehlgeschlagen", message)
            self.update_button.config(state=tk.NORMAL, text=UPDATE_CHECK)

    def _restart_app(self):
        try:
            os.chdir(updater.REPO_DIR)
        except Exception:
            pass
        os.environ["DUBLETTEN_AFTER_UPDATE"] = "1"
        os.execv(sys.executable, [sys.executable, "-m", "dubletten"])

    def _stop_scan(self):
        if not self.scanning:
            return
        self.cancel_event.set()
        self.stop_button.config(state=tk.DISABLED, text="Wird abgebrochen ...")
        self.progress.config(text="Wird abgebrochen ...")

    def _scan_worker(self, options: ScanOptions):
        session = ScanSession(
            options,
            log=lambda msg: self.log_queue.put(msg),
            progress=lambda phase, cur, total:
                self.log_queue.put(("__progress__", (phase, cur, total))),
            should_stop=self.cancel_event.is_set,
        )
        try:
            groups = session.run()
            self.log_queue.put(("__groups__", (groups, session.cancelled)))
        except Exception as exc:
            self.log_queue.put(f"FEHLER: {exc}")
            self.log_queue.put(("__error__", None))

    def _poll_log(self):
        try:
            while True:
                message = self.log_queue.get_nowait()
                try:
                    self._handle_message(message)
                except Exception:
                    import traceback
                    self._append_log("Interner Fehler bei der Anzeige: "
                                     + traceback.format_exc(limit=2))
        except queue.Empty:
            pass
        self.root.after(100, self._poll_log)

    def _handle_message(self, message):
        if isinstance(message, tuple):
            tag, payload = message
            if tag == "__groups__":
                if isinstance(payload, tuple) and len(payload) == 2 \
                        and isinstance(payload[1], bool):
                    groups, cancelled = payload
                else:
                    groups, cancelled = payload, False
                self._show_results(groups)
                self._set_scanning(False)
                self._progress_reset()
                if cancelled:
                    self.progress.config(
                        text=f"Abgebrochen – {len(groups)} Duplikat-Gruppen "
                             "mit den bisher geprüften Dateien.")
                else:
                    self.progress.config(
                        text=f"Fertig: {len(groups)} Duplikat-Gruppen gefunden.")
            elif tag == "__error__":
                self._set_scanning(False)
                self._progress_reset()
                self.progress.config(text="Scan fehlgeschlagen, siehe Verlauf.")
            elif tag == "__preview__":
                side, entry, kind, data = payload
                if side == "left":
                    self._show_preview(self.preview_left, entry, kind, data)
                elif side == "right":
                    self._show_preview(self.compare_panel, entry, kind, data)
            elif tag == "__stripthumb__":
                entry, data = payload
                self._handle_strip_thumb(entry, data)
            elif tag == "__fullsize__":
                entry, data, original, reduced = payload
                self._handle_full_size(entry, data, original, reduced)
            elif tag == "__progress__":
                self._progress_update(*payload)
            elif tag == "__update_check__":
                self._handle_update_check(payload)
            elif tag == "__update_done__":
                self._handle_update_done(payload)
        else:
            self._append_log(message)

    def _append_log(self, message: str):
        self.log_text.config(state=tk.NORMAL)
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END)
        self.log_text.config(state=tk.DISABLED)

    def _set_scanning(self, scanning: bool):
        self.scanning = scanning
        self.scan_button.config(state=tk.DISABLED if scanning else tk.NORMAL)
        self.stop_button.config(state=tk.NORMAL if scanning else tk.DISABLED)
        if not scanning:
            self.stop_button.config(text="Scan stoppen")
        has_groups = bool(self.groups)
        state = tk.NORMAL if has_groups and not scanning else tk.DISABLED
        self.apply_button.config(state=state)
        self.clear_button.config(state=state)
        self.delete_button.config(state=state)
        self.review_button.config(state=state)
        self.update_button.config(state=tk.DISABLED if scanning else tk.NORMAL)

    def _show_results(self, groups):
        self.groups = groups
        scroll = self.tree.yview()
        open_state = {i: self.tree.item(gid, "open")
                      for i, gid in enumerate(self.tree.get_children())}
        self.tree.delete(*self.tree.get_children())
        self.marked = {}
        for number, group in enumerate(groups, 1):
            manual_count = sum(1 for e in group.entries if self.manual.get(id(e)))
            digests = {e.digest for e in group.entries if e.digest}
            exact_group = len(digests) == 1 and all(e.digest for e in group.entries)
            label = (f"Gruppe {number} · {len(group.entries)} Dateien · "
                     f"{format_size(group.wasted_size)} doppelt"
                     + ("" if exact_group else " · visuell erkannt")
                     + ("" if group.verified else " · (unverifiziert)")
                     + (f" · manuell korrigiert ({manual_count})" if manual_count else "")
                     + (" · ✓ geprüft" if id(group) in self.approved else ""))
            group_id = self.tree.insert("", tk.END, open=number <= 100,
                                        text=label)
            delete_ids = {id(e) for e in group.entries
                          if self._effective_state(group, e) == "delete"}
            for entry in group.entries:
                if id(entry) in delete_ids:
                    text, tag = MARKED, "todelete"
                    self.marked[id(entry)] = entry
                elif self.manual.get(id(entry)) == "keep":
                    text, tag = KEEP_MANUAL, "forced"
                else:
                    text, tag = KEEPER, "keeper"
                self.tree.insert(
                    group_id, tk.END,
                    values=(
                        text,
                        entry.path,
                        format_size(entry.size),
                        entry.modified.strftime("%Y-%m-%d %H:%M"),
                        CATEGORY_LABELS.get(entry.category, entry.category),
                    ),
                    tags=(tag,),
                )
        for i, gid in enumerate(self.tree.get_children()):
            if i < 100 and open_state.get(i):
                self.tree.item(gid, open=True)
        self.tree.yview_moveto(scroll[0])
        if self.strip_selected is not None:
            item = self._tree_item_for_entry(self.strip_selected)
            if item is not None:
                self.tree.selection_set(item)
                self.tree.focus(item)
                self.tree.see(item)
        self._set_scanning(False)

    def _effective_keeper(self, group):
        remaining = [e for e in group.entries if self.manual.get(id(e)) != "delete"]
        kept = [e for e in remaining if self.manual.get(id(e)) == "keep"]
        if kept:
            return kept[0]
        return self.rule.keeper(remaining or group.entries)

    def _effective_state(self, group, entry) -> str:
        state = self.manual.get(id(entry))
        if state in ("keep", "delete"):
            return state
        return "keep" if entry is self._effective_keeper(group) else "delete"

    def _set_manual(self, entry, state):
        if state is None:
            self.manual.pop(id(entry), None)
        else:
            self.manual[id(entry)] = state
        self._show_results(self.groups)

    def _set_group_manual(self, group, state):
        for entry in group.entries:
            if state is None:
                self.manual.pop(id(entry), None)
            else:
                self.manual[id(entry)] = state
        if state == "keep":
            self.approved.discard(id(group))
        self._show_results(self.groups)

    def _toggle_approved(self, group):
        if id(group) in self.approved:
            self.approved.discard(id(group))
        else:
            self.approved.add(id(group))
        self._show_results(self.groups)

    def _show_context_menu(self, event):
        item = self.tree.identify_row(event.y)
        if not item:
            return
        self.tree.selection_set(item)
        self.tree.focus(item)
        parent = self.tree.parent(item)
        menu = tk.Menu(self.root, tearoff=0)
        if parent:
            group = self._group_by_tree_id(parent)
            entry = self._entry_for_tree_item(group, item) if group else None
            if entry is None:
                return
            menu.add_command(label="Manuell behalten (kein Duplikat)",
                             command=lambda: self._set_manual(entry, "keep"))
            menu.add_command(label="Manuell löschen",
                             command=lambda: self._set_manual(entry, "delete"))
            menu.add_command(label="Automatik (Regel)",
                             command=lambda: self._set_manual(entry, None))
        else:
            group = self._group_by_tree_id(item)
            if group is None:
                return
            menu.add_command(label="Ganze Gruppe behalten (auflösen)",
                             command=lambda: self._set_group_manual(group, "keep"))
            menu.add_command(label="Ganze Gruppe löschen (alle Dateien)",
                             command=lambda: self._set_group_manual(group, "delete"))
            menu.add_separator()
            if id(group) in self.approved:
                menu.add_command(label="✓ geprüft – Freigabe zurücknehmen",
                                 command=lambda: self._toggle_approved(group))
            else:
                menu.add_command(label="Als geprüft freigeben",
                                 command=lambda: self._toggle_approved(group))
            menu.add_command(label="Gruppe: Automatik zurücksetzen",
                             command=lambda: self._set_group_manual(group, None))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _apply_rule(self):
        for label, mode in KEEP_LABELS.items():
            if label == self.keep_combo.get():
                self.rule.mode = mode
        self.rule.prefer_folder = self.prefer_entry.get()
        self._show_results(self.groups)

    def _clear_marks(self):
        self.manual = {}
        self.approved = set()
        self.marked = {}
        self._show_results(self.groups)

    def _on_double_click(self, event, entry=None):
        item = self.tree.focus()
        parent = self.tree.parent(item)
        if not parent:
            group = self._group_by_tree_id(item)
            if group is None:
                return
            if id(group) in self.approved:
                self.approved.discard(id(group))
            else:
                self.approved.add(id(group))
            self._show_results(self.groups)
            return
        group = self._group_by_tree_id(parent)
        if group is None:
            return
        if entry is None:
            entry = self._entry_for_tree_item(group, item)
        if entry is None:
            return
        current = self._effective_state(group, entry)
        self._set_manual(entry, "keep" if current == "delete" else "delete")
        if self.strip_group is group:
            self._show_group_strip(group, self.strip_selected)

    def _group_by_tree_id(self, group_id):
        index = self.tree.index(group_id)
        if 0 <= index < len(self.groups):
            return self.groups[index]
        return None

    def _entry_for_tree_item(self, group, item):
        values = self.tree.item(item, "values")
        if len(values) < 2:
            return None
        path = values[1]
        for entry in group.entries:
            if entry.path == path:
                return entry
        return None

    def _on_select(self, _event):
        item = self.tree.focus()
        parent = self.tree.parent(item)
        group = self._group_by_tree_id(parent) if parent else \
            self._group_by_tree_id(item)
        if group is None:
            return
        entry = self._entry_for_tree_item(group, item)
        if entry is None:
            return
        self.last_preview_entry = entry
        self._load_preview_async(entry, "left")
        self._show_group_strip(group, entry)

    def _load_preview_async(self, entry, side):
        threading.Thread(target=self._load_preview,
                         args=(entry, side), daemon=True).start()

    def _load_preview(self, entry, side="left"):
        kind, payload = "none", None
        if entry.is_image:
            try:
                from PIL import Image, ImageOps
                with Image.open(entry.ident) as img:
                    img.draft("RGB", (800, 800))
                    img = ImageOps.exif_transpose(img)
                    img.thumbnail((1000, 1000))
                    buffer = io.BytesIO()
                    img.convert("RGB").save(buffer, "JPEG", quality=85)
                    kind, payload = "image", buffer.getvalue()
            except Exception as exc:
                kind, payload = "none", None
                self.log_queue.put(f"Vorschau fehlgeschlagen "
                                   f"({os.path.basename(entry.path)}): {exc}")
        else:
            try:
                with open(entry.ident, "rb") as fh:
                    data = fh.read(64 * 1024)
                if self._text_excerpt(entry, data) is not None:
                    kind, payload = "text", data
            except Exception:
                kind, payload = "none", None
        self.log_queue.put(("__preview__", (side, entry, kind, payload)))

    def _show_preview(self, panel, entry, kind, data):
        panel["entry"] = entry
        caption = (f"{os.path.basename(entry.path)} · {format_size(entry.size)} · "
                   f"{entry.modified:%Y-%m-%d %H:%M}")
        panel["caption"].config(text=caption)
        self._clear_text(panel)
        panel["pil"] = None
        panel["photo"] = None
        panel["image"].config(image="", text="")
        if kind == "image" and data:
            try:
                from PIL import Image
                panel["pil"] = Image.open(io.BytesIO(data))
                self._schedule_fit(panel)
                return
            except Exception:
                pass
            try:
                import base64
                panel["photo"] = tk.PhotoImage(data=base64.b64encode(data).decode("ascii"))
                panel["image"].config(image=panel["photo"], text="")
                return
            except Exception:
                pass
        text_content = self._text_excerpt(entry, data) if kind == "text" else None
        if text_content is not None:
            panel["image"].config(image="", text="Textvorschau:")
            panel["text"].pack(fill=tk.BOTH, expand=True)
            panel["text"].config(state=tk.NORMAL)
            panel["text"].delete("1.0", tk.END)
            panel["text"].insert(tk.END, text_content)
            panel["text"].config(state=tk.DISABLED)
            return
        panel["image"].config(image="", text="Keine Bild-/Textvorschau möglich")
        panel["text"].pack_forget()

    @staticmethod
    def _text_excerpt(entry, data):
        text_exts = {".txt", ".md", ".csv", ".log", ".ini", ".cfg", ".conf",
                     ".json", ".xml", ".yaml", ".yml", ".html", ".css", ".js",
                     ".py", ".sh", ".srt"}
        ext = "." + entry.path.rsplit(".", 1)[-1].lower() if "." in entry.path else ""
        if ext not in text_exts or not data:
            return None
        try:
            content = data.decode("utf-8", errors="replace")
        except Exception:
            return None
        return content[:3000]

    @staticmethod
    def _clear_text(panel):
        panel["text"].config(state=tk.NORMAL)
        panel["text"].delete("1.0", tk.END)
        panel["text"].config(state=tk.DISABLED)

    def _progress_update(self, phase: str, current, total):
        if total:
            self.progressbar.stop()
            self.progressbar.config(mode="determinate", maximum=total, value=current)
            self.progress.config(text=f"{phase}: {current} von {total}")
        else:
            if str(self.progressbar["mode"]) != "indeterminate":
                self.progressbar.stop()
                self.progressbar.config(mode="indeterminate", maximum=100)
                self.progressbar.start(15)
            self.progress.config(text=f"{phase} ...")

    def _progress_reset(self):
        try:
            self.progressbar.stop()
        except Exception:
            pass
        self.progressbar.config(mode="determinate", maximum=100, value=0)

    def _delete_marked(self):
        planned = list(self.marked.values())
        if not planned:
            messagebox.showinfo("Nichts markiert", "Es sind keine Dateien zum Löschen markiert.")
            return
        self._confirm_and_delete(planned)

    def _delete_approved(self):
        if not self.approved:
            messagebox.showinfo(
                "Keine Gruppe geprüft",
                "Es ist keine Gruppe als ✓ geprüft markiert.\n\n"
                "Doppelklick auf einen Gruppenkopf oder Rechtsklick → "
                "„Als geprüft freigeben“.")
            return
        planned = [e for group in self.groups if id(group) in self.approved
                   for e in group.entries if id(e) in self.marked]
        if not planned:
            messagebox.showinfo(
                "Nichts zu löschen",
                "In den geprüften Gruppen ist keine Datei zum Löschen markiert.")
            return
        self._confirm_and_delete(planned)

    def _confirm_and_delete(self, planned):
        total = format_size(sum(e.size for e in planned))
        permanent = self.var_permanent.get()
        mode = "ENDGÜLTIG löschen" if permanent else "in den Papierkorb verschieben"
        if not messagebox.askyesno(
            "Löschen bestätigen",
            f"{len(planned)} Dateien ({total}) {mode}?\n\n"
            + "\n".join(f"• {e.path}" for e in planned[:15])
            + ("\n…" if len(planned) > 15 else ""),
        ):
            return
        self.cancel_event.clear()
        self._set_scanning(True)
        self.stop_button.config(text="Löschvorgang abbrechen")
        self.progress.config(text="Löschen läuft ...")
        threading.Thread(
            target=self._delete_worker,
            args=(planned, permanent),
            daemon=True,
        ).start()

    def _delete_worker(self, planned, permanent):
        ok, failed, deleted = execute_deletion(
            planned, permanent=permanent,
            log=lambda msg: self.log_queue.put(msg),
            progress=lambda phase, cur, total:
                self.log_queue.put(("__progress__", (phase, cur, total))),
            should_stop=self.cancel_event.is_set,
        )
        cancelled = self.cancel_event.is_set()
        if cancelled:
            self.log_queue.put(f"Löschvorgang abgebrochen – {ok} Dateien gelöscht, "
                               f"{failed} fehlgeschlagen.")
        else:
            self.log_queue.put(f"Gelöscht: {ok}, fehlgeschlagen: {failed}")
        try:
            groups = self._rescan_after_delete(deleted)
            self.log_queue.put(("__groups__", (groups, cancelled)))
        except Exception as exc:
            self.log_queue.put(f"FEHLER beim Neu-Einlesen: {exc}")
            self.log_queue.put(("__error__", None))

    def _rescan_after_delete(self, deleted):
        deleted_ids = {id(e) for e in deleted}
        self.manual = {}
        self.approved = set()
        remaining = []
        for group in self.groups:
            kept = [e for e in group.entries if id(e) not in deleted_ids]
            if len(kept) >= 2:
                remaining.append(type(group)(entries=kept, verified=group.verified))
        return remaining


def run_gui() -> int:
    root = tk.Tk()
    DublettenApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(run_gui())
