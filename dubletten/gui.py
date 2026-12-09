from __future__ import annotations

import io
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .actions import execute_deletion
from .app import ScanOptions, ScanSession
from .cloud_drive import GoogleDriveCloud
from .cloud_pcloud import PCloudCloud
from .model import CATEGORY_LABELS, format_size
from .rules import KEEP_LABELS, KeepRule

MARKED = "x  löschen"
KEEPER = "behalten"


class DublettenApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Dubletten-Finder")
        root.geometry("1100x760")
        self.log_queue: queue.Queue = queue.Queue()
        self.groups = []
        self.marked: dict[int, object] = {}
        self.rule = KeepRule()
        self.scanning = False
        self._build_ui()
        root.after(100, self._poll_log)

    def _build_ui(self):
        main = ttk.Frame(self.root, padding=8)
        main.pack(fill=tk.BOTH, expand=True)

        sources = ttk.LabelFrame(main, text="1. Suchorte", padding=8)
        sources.pack(fill=tk.X)

        ttk.Label(sources, text="Lokale Ordner:").grid(row=0, column=0, sticky="nw")
        self.path_list = tk.Listbox(sources, height=3, selectmode=tk.SINGLE)
        self.path_list.grid(row=1, column=0, rowspan=3, sticky="nsew", padx=(0, 6))
        ttk.Button(sources, text="Ordner hinzufügen", command=self._add_path)\
            .grid(row=1, column=1, sticky="ew")
        ttk.Button(sources, text="Entfernen", command=self._remove_path)\
            .grid(row=2, column=1, sticky="ew")

        self.drive = GoogleDriveCloud()
        self.pcloud = PCloudCloud()
        self.var_drive = tk.BooleanVar()
        self.var_pcloud = tk.BooleanVar()
        ttk.Checkbutton(sources, text="Google Drive einbeziehen",
                        variable=self.var_drive).grid(row=4, column=0, sticky="w")
        self.drive_status = ttk.Label(sources, text=self._cloud_status(self.drive))
        self.drive_status.grid(row=4, column=1, sticky="w")
        ttk.Checkbutton(sources, text="pCloud einbeziehen",
                        variable=self.var_pcloud).grid(row=5, column=0, sticky="w")
        self.pcloud_status = ttk.Label(sources, text=self._cloud_status(self.pcloud))
        self.pcloud_status.grid(row=5, column=1, sticky="w")
        ttk.Button(sources, text="Anmelden (Drive/pCloud)",
                   command=self._login_clouds).grid(row=6, column=0, columnspan=2, sticky="w")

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

        self.var_only_media = tk.BooleanVar(value=True)
        self.var_hidden = tk.BooleanVar(value=False)
        self.var_visual = tk.BooleanVar(value=True)
        self.var_permanent = tk.BooleanVar(value=False)
        ttk.Checkbutton(options, text="Nur Bilder, Musik, Dokumente",
                        variable=self.var_only_media).grid(row=1, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(options, text="Versteckte Ordner einbeziehen",
                        variable=self.var_hidden).grid(row=1, column=2, columnspan=2, sticky="w")
        ttk.Checkbutton(options, text="Gedrehte/verkleinerte Bilder erkennen (visueller Vergleich)",
                        variable=self.var_visual).grid(row=2, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(options, text="ENDGÜLTIG löschen (sonst Papierkorb/Trash)",
                        variable=self.var_permanent).grid(row=2, column=2, columnspan=2, sticky="w")

        actions = ttk.Frame(main)
        actions.pack(fill=tk.X)
        self.scan_button = ttk.Button(actions, text="3. Scan starten", command=self._start_scan)
        self.scan_button.pack(side=tk.LEFT)
        self.apply_button = ttk.Button(actions, text="Regel automatisch anwenden",
                                       command=self._apply_rule, state=tk.DISABLED)
        self.apply_button.pack(side=tk.LEFT, padx=6)
        self.clear_button = ttk.Button(actions, text="Markierungen aufheben",
                                       command=self._clear_marks, state=tk.DISABLED)
        self.clear_button.pack(side=tk.LEFT)
        self.delete_button = ttk.Button(actions, text="Markierte löschen",
                                        command=self._delete_marked, state=tk.DISABLED)
        self.delete_button.pack(side=tk.RIGHT)

        self.paned = ttk.PanedWindow(main, orient=tk.VERTICAL)
        self.paned.pack(fill=tk.BOTH, expand=True, pady=6)

        tree_frame = ttk.Frame(self.paned)
        self.tree = ttk.Treeview(
            tree_frame,
            columns=("mark", "source", "path", "size", "modified", "category"),
            show="tree headings",
        )
        self.tree.heading("#0", text="Duplikat-Gruppen")
        self.tree.heading("mark", text="Aktion")
        self.tree.heading("source", text="Ort")
        self.tree.heading("path", text="Pfad")
        self.tree.heading("size", text="Größe")
        self.tree.heading("modified", text="Geändert")
        self.tree.heading("category", text="Typ")
        self.tree.column("#0", width=90, stretch=False)
        self.tree.column("mark", width=100, anchor=tk.CENTER, stretch=False)
        self.tree.column("source", width=110, stretch=False)
        self.tree.column("path", width=440)
        self.tree.column("size", width=90, anchor=tk.E, stretch=False)
        self.tree.column("modified", width=140, anchor=tk.CENTER, stretch=False)
        self.tree.column("category", width=90, stretch=False)
        scroll = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.tag_configure("keeper", foreground="#1a7f37")
        self.tree.tag_configure("todelete", foreground="#c62828")
        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.paned.add(tree_frame, weight=3)

        bottom = ttk.Frame(self.paned)
        self.preview = ttk.Label(bottom, text="Vorschau", anchor=tk.CENTER)
        self.preview.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 6))
        log_frame = ttk.LabelFrame(bottom, text="Verlauf", padding=4)
        self.log_text = tk.Text(log_frame, height=8, state=tk.DISABLED, wrap="word")
        log_scroll = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        log_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        log_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        self.paned.add(bottom, weight=2)

        self.progress = ttk.Label(main, text="Bereit.")
        self.progress.pack(fill=tk.X)
        self._preview_image = None

    @staticmethod
    def _cloud_status(cloud) -> str:
        return "angemeldet" if cloud.connected else "nicht angemeldet"

    def _add_path(self):
        path = filedialog.askdirectory(title="Zu durchsuchenden Ordner wählen")
        if path:
            self.path_list.insert(tk.END, path)

    def _remove_path(self):
        selection = self.path_list.curselection()
        if selection:
            self.path_list.delete(selection[0])

    def _login_clouds(self):
        try:
            if self.var_drive.get() and not self.drive.connected:
                self.drive.login()
            if self.var_pcloud.get() and not self.pcloud.connected:
                self.pcloud.login()
        except Exception as exc:
            messagebox.showerror("Anmeldung fehlgeschlagen", str(exc))
        self.drive_status.config(text=self._cloud_status(self.drive))
        self.pcloud_status.config(text=self._cloud_status(self.pcloud))

    def _start_scan(self):
        roots = list(self.path_list.get(0, tk.END))
        if not roots and not self.var_drive.get() and not self.var_pcloud.get():
            messagebox.showwarning(
                "Keine Suchorte",
                "Bitte mindestens einen lokalen Ordner hinzufügen "
                "oder Google Drive/pCloud auswählen.")
            return
        mode_text = self.keep_combo.get()
        for mode, label in KEEP_LABELS.items():
            if label == mode_text:
                self.rule.mode = mode
        self.rule.prefer_folder = self.prefer_entry.get()
        options = ScanOptions(
            local_roots=roots,
            use_drive=self.var_drive.get(),
            use_pcloud=self.var_pcloud.get(),
            only_media=self.var_only_media.get(),
            include_hidden=self.var_hidden.get(),
            visual_compare=self.var_visual.get(),
        )
        if options.use_drive and not self.drive.connected:
            messagebox.showwarning(
                "Nicht angemeldet",
                "Bitte zuerst bei Google Drive anmelden (Button unten links).")
            return
        if options.use_pcloud and not self.pcloud.connected:
            messagebox.showwarning(
                "Nicht angemeldet",
                "Bitte zuerst bei pCloud anmelden (Button unten links).")
            return
        self._set_scanning(True)
        self.progress.config(text="Scan läuft ...")
        threading.Thread(target=self._scan_worker, args=(options,), daemon=True).start()

    def _scan_worker(self, options: ScanOptions):
        session = ScanSession(options, log=lambda msg: self.log_queue.put(msg))
        try:
            groups = session.run()
            self.log_queue.put(("__groups__", groups))
        except Exception as exc:
            self.log_queue.put(f"FEHLER: {exc}")
            self.log_queue.put(("__error__", None))

    def _poll_log(self):
        try:
            while True:
                message = self.log_queue.get_nowait()
                if isinstance(message, tuple):
                    tag, payload = message
                    if tag == "__groups__":
                        self._show_results(payload)
                        self._set_scanning(False)
                        self.progress.config(
                            text=f"Fertig: {len(payload)} Duplikat-Gruppen gefunden.")
                    elif tag == "__error__":
                        self._set_scanning(False)
                        self.progress.config(text="Scan fehlgeschlagen, siehe Verlauf.")
                    elif tag == "__preview__":
                        entry, data = payload
                        self._show_preview(entry, data)
                else:
                    self._append_log(message)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_log)

    def _append_log(self, message: str):
        self.log_text.config(state=tk.NORMAL)
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END)
        self.log_text.config(state=tk.DISABLED)

    def _set_scanning(self, scanning: bool):
        self.scanning = scanning
        self.scan_button.config(state=tk.DISABLED if scanning else tk.NORMAL)
        has_groups = bool(self.groups)
        state = tk.NORMAL if has_groups and not scanning else tk.DISABLED
        self.apply_button.config(state=state)
        self.clear_button.config(state=state)
        self.delete_button.config(state=state)

    def _show_results(self, groups):
        self.groups = groups
        self.tree.delete(*self.tree.get_children())
        self.marked = {}
        for number, group in enumerate(groups, 1):
            label = (f"Gruppe {number} · {len(group.entries)} Dateien · "
                     f"{format_size(group.wasted_size)} doppelt"
                     + ("" if group.verified else " · (unverifiziert)"))
            group_id = self.tree.insert("", tk.END, open=True, text=label)
            keeper = self.rule.keeper(group.entries)
            for entry in group.entries:
                is_keeper = entry is keeper
                self.tree.insert(
                    group_id, tk.END,
                    values=(
                        KEEPER if is_keeper else MARKED,
                        entry.source_label,
                        entry.path,
                        format_size(entry.size),
                        entry.modified.strftime("%Y-%m-%d %H:%M"),
                        CATEGORY_LABELS.get(entry.category, entry.category),
                    ),
                    tags=("keeper",) if is_keeper else ("todelete",),
                )
                if not is_keeper:
                    self.marked[id(entry)] = entry
        self._set_scanning(False)

    def _apply_rule(self):
        for label, mode in KEEP_LABELS.items():
            if label == self.keep_combo.get():
                self.rule.mode = mode
        self.rule.prefer_folder = self.prefer_entry.get()
        self._show_results(self.groups)

    def _clear_marks(self):
        self.marked = {}
        for group_id in self.tree.get_children():
            for child in self.tree.get_children(group_id):
                values = list(self.tree.item(child, "values"))
                values[0] = KEEPER
                self.tree.item(child, values=values, tags=("keeper",))
        self._set_scanning(self.scanning)

    def _on_double_click(self, event):
        item = self.tree.focus()
        parent = self.tree.parent(item)
        if not parent:
            return
        group_id = parent
        group = self._group_by_tree_id(group_id)
        if group is None:
            return
        values = list(self.tree.item(item, "values"))
        entry = self._entry_for_tree_item(group, item)
        if entry is None:
            return
        if values[0] == MARKED:
            values[0] = KEEPER
            self.tree.item(item, values=values, tags=("keeper",))
            self.marked.pop(id(entry), None)
            self._mark_keeper_entry(group, entry, to_delete=True)
        else:
            values[0] = MARKED
            self.tree.item(item, values=values, tags=("todelete",))
            self.marked[id(entry)] = entry
            self._mark_keeper_entry(group, entry, to_delete=False)

    def _group_by_tree_id(self, group_id):
        index = self.tree.index(group_id)
        if 0 <= index < len(self.groups):
            return self.groups[index]
        return None

    def _entry_for_tree_item(self, group, item):
        values = self.tree.item(item, "values")
        path = values[2]
        for entry in group.entries:
            if entry.path == path:
                return entry
        return None

    def _mark_keeper_entry(self, group, changed_entry, to_delete: bool):
        group_id = None
        for gid in self.tree.get_children():
            if self.tree.index(gid) == self.groups.index(group):
                group_id = gid
                break
        if group_id is None:
            return
        keeper = changed_entry if not to_delete else None
        if to_delete:
            remaining = [e for e in group.entries if e is not changed_entry]
            if remaining:
                keeper = min(remaining, key=lambda e: e.modified)
        if keeper is None:
            return
        for child in self.tree.get_children(group_id):
            values = list(self.tree.item(child, "values"))
            entry = self._entry_for_tree_item(group, child)
            if entry is keeper:
                values[0] = KEEPER
                self.tree.item(child, values=values, tags=("keeper",))
                self.marked.pop(id(entry), None)

    def _on_select(self, _event):
        item = self.tree.focus()
        parent = self.tree.parent(item)
        if not parent:
            self.preview.config(text="Vorschau", image="")
            self._preview_image = None
            return
        group = self._group_by_tree_id(parent)
        entry = self._entry_for_tree_item(group, item) if group else None
        if entry is None:
            return
        threading.Thread(target=self._load_preview, args=(entry,), daemon=True).start()

    def _load_preview(self, entry):
        data = None
        try:
            if entry.source == "local":
                with open(entry.ident, "rb") as fh:
                    data = fh.read(5 * 1024 * 1024)
            elif entry.cloud is not None:
                data = entry.cloud.fetch_thumbnail(entry)
        except Exception:
            data = None
        self.log_queue.put(("__preview__", (entry, data)))

    def _show_preview(self, entry, data):
        if not data or not entry.is_image:
            self.preview.config(text=f"Keine Vorschau verfügbar\n{entry.path}", image="")
            self._preview_image = None
            return
        try:
            from PIL import Image, ImageTk
            img = Image.open(io.BytesIO(data))
            img.thumbnail((320, 320))
            self._preview_image = ImageTk.PhotoImage(img)
            self.preview.config(image=self._preview_image, text="")
        except Exception:
            self.preview.config(text=f"Keine Vorschau verfügbar\n{entry.path}", image="")
            self._preview_image = None

    def _delete_marked(self):
        planned = list(self.marked.values())
        if not planned:
            messagebox.showinfo("Nichts markiert", "Es sind keine Dateien zum Löschen markiert.")
            return
        total = format_size(sum(e.size for e in planned))
        permanent = self.var_permanent.get()
        mode = "ENDGÜLTIG löschen" if permanent else "in den Papierkorb bzw. Cloud-Trash verschieben"
        if not messagebox.askyesno(
            "Löschen bestätigen",
            f"{len(planned)} Dateien ({total}) {mode}?\n\n"
            + "\n".join(f"• {e.path}" for e in planned[:15])
            + ("\n…" if len(planned) > 15 else ""),
        ):
            return
        self._set_scanning(True)
        self.progress.config(text="Löschen läuft ...")
        threading.Thread(
            target=self._delete_worker,
            args=(planned, permanent),
            daemon=True,
        ).start()

    def _delete_worker(self, planned, permanent):
        ok, failed = execute_deletion(planned, permanent=permanent,
                                      log=lambda msg: self.log_queue.put(msg))
        self.log_queue.put(f"Gelöscht: {ok}, fehlgeschlagen: {failed}")
        try:
            groups = self._rescan_after_delete()
            self.log_queue.put(("__groups__", groups))
        except Exception as exc:
            self.log_queue.put(f"FEHLER beim Neu-Einlesen: {exc}")
            self.log_queue.put(("__error__", None))

    def _rescan_after_delete(self):
        remaining = []
        for group in self.groups:
            kept = [e for e in group.entries if id(e) not in self.marked]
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
