"""The Updates window: VODKA, larp and every mod, with their update logs.

Checking runs in the background; with "Install updates automatically" on
(the default) the launcher also checks when it opens (at most every few
hours) and installs what it finds, then shows what changed.
"""
import re
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import engineup
import getmods
import ui

CHECK_EVERY_S = 6 * 3600


def collect(app):
    """Everything that can be checked, newest information from GitHub.
    A list of {'key', 'name', 'have', 'newest', 'newer', 'notes', 'kind', 'info'}."""
    items = []
    bin_dir = app.vodka_bin()
    if bin_dir:
        have = engineup.installed(bin_dir)
        have_text = (have["version"] + (" (this package's build)" if have.get("build") == "patched" else "")
                     if have else "unknown")
        try:
            info = engineup.check(bin_dir)
            items.append({"key": "vodka", "name": "VODKA", "have": have_text,
                          "newest": info["version"] if info else "?", "newer": bool(info and info["newer"]),
                          "notes": info["notes"] if info else "No VODKA release with a Windows zip was found.",
                          "kind": "vodka", "info": info})
        except engineup.EngineError as e:
            items.append({"key": "vodka", "name": "VODKA", "have": have_text, "newest": "?", "newer": False,
                          "notes": f"Could not check: {e}", "kind": "vodka", "info": None})
    if app.has_larp():
        items.append({"key": "larp", "name": "larp", "have": "1.2.4", "newest": "–", "newer": False,
                      "notes": engineup.LARP_NOTE, "kind": "larp", "info": None})
    sources = app.state.get("sources", {})
    for name in app.mods():
        repo = getmods.repo_of(sources.get(name))
        recorded = app.state.get("mod_versions", {}).get(name) or {}
        if not repo:
            items.append({"key": "mod:" + name, "name": name, "have": "–", "newest": "–", "newer": False,
                          "notes": "This mod didn't come from a GitHub page, so it can't be checked.\n\n"
                                   "To update it by hand: right-click it in the mod list > "
                                   "Replace with a newer file…", "kind": "mod", "info": None})
            continue
        try:
            info = getmods.check_update(repo, recorded, app.downloads_dir() / repo.replace("/", "_"))
        except getmods.GitHubError as e:
            items.append({"key": "mod:" + name, "name": name, "have": recorded.get("tag", "?"), "newest": "?",
                          "newer": False, "notes": f"Could not check: {e}", "kind": "mod", "info": None})
            continue
        if not info:
            items.append({"key": "mod:" + name, "name": name, "have": recorded.get("tag", "?"), "newest": "–",
                          "newer": False, "notes": f"{repo} has no release to update from.", "kind": "mod",
                          "info": None})
            continue
        have = recorded.get("tag") or ("older" if info["newer"] else info["tag"])
        items.append({"key": "mod:" + name, "name": name, "have": have, "newest": info["tag"],
                      "newer": info["newer"], "notes": info["notes"] or "(no notes for this release)",
                      "kind": "mod", "info": dict(info, repo=repo)})
    return items


def install(app, items, say):
    """Installs the newer ones of `items`. Returns (done, errors): names and
    'name: reason' lines. Runs on a worker thread."""
    done, errors = [], []
    for it in items:
        if not it["newer"] or not it["info"]:
            continue
        try:
            if it["kind"] == "vodka":
                if app.game_running():
                    raise engineup.EngineError("the game is running; close it first")
                engineup.install(app.vodka_bin(), it["info"], say)
            elif it["kind"] == "mod":
                app.update_mod_now(it["name"], it["info"], say)
            done.append(it)
        except Exception as e:  # noqa: BLE001 - reported to the player
            errors.append(f"{it['name']}: {e}")
    return done, errors


def plain(notes):
    """Release notes (Markdown) made easier to read as plain text."""
    text = re.sub(r"\[([^\]]+)\]\((?:https?://)[^)]+\)", r"\1", notes)  # links -> their text
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"(?m)^#+\s*", "", text)
    text = re.sub(r"(?m)^\s*[-*]\s+", "•  ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


class UpdatesWindow:
    def __init__(self, app, items=None, updated=()):
        self.app = app
        self.items = items or []
        self.win = tk.Toplevel(app.root, bg=ui.BG)
        self.win.title("Updates")
        ui.fit_size(self.win, 860, 600)
        body = ttk.Frame(self.win, padding=18)
        body.pack(fill="both", expand=True)
        head = ttk.Frame(body)
        head.pack(fill="x")
        ttk.Label(head, text="Updates", style="Title.TLabel").pack(side="left")
        self.status = tk.StringVar()
        ttk.Label(head, textvariable=self.status, style="Muted.TLabel").pack(side="left", padx=14)

        bottom = ttk.Frame(body)
        bottom.pack(side="bottom", fill="x", pady=(12, 0))
        self.auto = tk.BooleanVar(value=app.state.get("auto_update", True))
        ttk.Checkbutton(bottom, text="Install updates automatically when the launcher opens", variable=self.auto,
                        command=self.save_auto).pack(side="left")
        ttk.Button(bottom, text="Close", command=self.win.destroy).pack(side="right")
        self.all_btn = ttk.Button(bottom, text="Update all", style="Accent.TButton", command=self.update_all)
        self.all_btn.pack(side="right", padx=8)
        self.one_btn = ttk.Button(bottom, text="Update this", command=self.update_selected)
        self.one_btn.pack(side="right")
        self.check_btn = ttk.Button(bottom, text="⟳ Check again", command=self.refresh)
        self.check_btn.pack(side="right", padx=8)
        self.back_btn = ttk.Button(head, text="Go back to the earlier VODKA", command=self.go_back)

        split = ttk.Frame(body)
        split.pack(fill="both", expand=True, pady=(12, 0))
        left, self.tree = ui.scrolled_tree(split, columns=("have", "newest"), show="tree headings",
                                           selectmode="browse", height=12)
        left.pack(side="left", fill="y")
        self.tree.heading("#0", text="Name")
        self.tree.heading("have", text="Installed")
        self.tree.heading("newest", text="Newest")
        self.tree.column("#0", width=170)
        self.tree.column("have", width=110)
        self.tree.column("newest", width=100)
        self.tree.tag_configure("newer", foreground=ui.GOOD)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.show())
        logbox = ttk.Frame(split, style="Panel.TFrame", padding=(10, 8))
        logbox.pack(side="left", fill="both", expand=True, padx=(12, 0))
        self.title = tk.StringVar()
        ttk.Label(logbox, textvariable=self.title, style="Heading.TLabel", background=ui.PANEL).pack(anchor="w")
        self.log = tk.Text(logbox, wrap="word", bg=ui.PANEL, fg=ui.TEXT, relief="flat", borderwidth=0,
                           highlightthickness=0, font=(ui.FAMILY or "TkDefaultFont", 10), padx=2, pady=6)
        sb = ttk.Scrollbar(logbox, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log.pack(fill="both", expand=True)

        self.updated = {it["key"] for it in updated}
        if self.items:
            self.paint()
            if updated:
                self.status.set("Updated: " + ", ".join(f"{it['name']} {it['newest']}" for it in updated))
        else:
            self.refresh()

    def save_auto(self):
        self.app.state["auto_update"] = self.auto.get()
        self.app.remember()

    def busy(self, text):
        self.status.set(text)
        for b in (self.all_btn, self.one_btn, self.check_btn):
            b.configure(state="disabled" if text else "normal")

    def refresh(self):
        self.busy("Checking…")

        def work():
            items = collect(self.app)
            self.app.root.after(0, lambda: done(items))

        def done(items):
            if not self.win.winfo_exists():
                return
            self.items = items
            self.app.state["updates_checked"] = time.time()
            self.app.note_updates(items)
            self.busy("")
            n = sum(it["newer"] for it in items)
            self.status.set(f"{n} update{'s' if n != 1 else ''} available" if n else "Everything is up to date.")
            self.paint()
        threading.Thread(target=work, daemon=True).start()

    def paint(self):
        sel = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for it in self.items:
            mark = "  ✓ updated" if it["key"] in self.updated else ("  ●" if it["newer"] else "")
            self.tree.insert("", "end", iid=it["key"], text=it["name"] + mark,
                             values=(it["have"], it["newest"]), tags=("newer",) if it["newer"] else ())
        first = (sel[0] if sel and self.tree.exists(sel[0]) else
                 next((it["key"] for it in self.items if it["key"] in self.updated or it["newer"]), None)
                 or (self.items[0]["key"] if self.items else None))
        if first:
            self.tree.selection_set(first)
        self.all_btn.configure(state="normal" if any(it["newer"] for it in self.items) else "disabled")
        bin_dir = self.app.vodka_bin()
        prev = engineup.previous(bin_dir) if bin_dir else None
        if prev:
            self.back_btn.configure(text=f"Go back to VODKA {prev['version']}")
            self.back_btn.pack(side="right")
        else:
            self.back_btn.pack_forget()
        self.show()

    def selected(self):
        sel = self.tree.selection()
        return next((it for it in self.items if sel and it["key"] == sel[0]), None)

    def show(self):
        it = self.selected()
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        if it:
            head = f"{it['name']}: installed {it['have']}, newest {it['newest']}"
            self.title.set(head + ("  (updated)" if it["key"] in self.updated else ""))
            self.log.insert("1.0", plain(it["notes"]) or "(no update log)")
            self.one_btn.configure(state="normal" if it["newer"] else "disabled")
        self.log.configure(state="disabled")

    def update_all(self):
        self.run([it for it in self.items if it["newer"]])

    def update_selected(self):
        it = self.selected()
        if it and it["newer"]:
            self.run([it])

    def run(self, items):
        self.busy("Updating…")

        def say(text):
            self.app.root.after(0, lambda: self.win.winfo_exists() and self.status.set(text))

        def work():
            done, errors = install(self.app, items, say)
            self.app.root.after(0, lambda: finished(done, errors))

        def finished(done, errors):
            self.app.after_updates(done)
            if not self.win.winfo_exists():
                return
            self.busy("")
            for it in done:
                self.updated.add(it["key"])
                it["newer"] = False
                it["have"] = it["newest"]
            self.paint()
            self.status.set(("Updated " + ", ".join(f"{it['name']} {it['newest']}" for it in done) + ". "
                             if done else "") + ("Some updates failed." if errors else ""))
            if errors:
                messagebox.showerror("Updates", "Not updated:\n\n" + "\n".join(errors), parent=self.win)
        threading.Thread(target=work, daemon=True).start()

    def go_back(self):
        bin_dir = self.app.vodka_bin()
        prev = engineup.previous(bin_dir)
        if not prev or not messagebox.askyesno(
                "VODKA", f"Go back to VODKA {prev['version']}? The version you have now is kept, "
                "so you can switch again.", parent=self.win):
            return
        if self.app.game_running():
            messagebox.showerror("VODKA", "Close the game first.", parent=self.win)
            return
        try:
            now = engineup.go_back(bin_dir)
        except (engineup.EngineError, OSError) as e:
            messagebox.showerror("VODKA", str(e), parent=self.win)
            return
        self.status.set(f"VODKA {now['version'] if now else '?'} is back.")
        self.refresh()
